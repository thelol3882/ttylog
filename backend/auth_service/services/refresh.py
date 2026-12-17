"""Token refresh: rotation + idempotent single-flight + reuse detection + absolute session cap.

Port of Django's ``CustomTokenRefreshView`` (HTTP-protocol-level logic, kept in a service so it is
testable without FastAPI; the router only maps ``RefreshResult`` to a response).

* **Idempotent refresh** - concurrent requests with the same refresh JTI coalesce via a cache lock
  + a short-lived cached response, so a burst of near-simultaneous refreshes (several tabs) is not
  mistaken for token reuse. Cached bodies are bound to the presented user id and a client
  fingerprint (IP+UA hash): a mismatch is a 401 and NEVER revokes the family.
* **Reuse detection** - a presented refresh whose ledger record is consumed/revoked is theft:
  the family is resolved cache-first, then DB (hash, then JTI) and revoked. The DB ledger
  (``RefreshTokenRecord``) is the correctness boundary; the cache is only an optimisation. The
  rotation itself is ONE transaction with an atomic ``active -> consumed`` claim, so even with the
  cache down two racing rotations cannot both succeed.
* **Absolute cap** - rotation slides ``expires_at`` but never past ``Session.absolute_expiry``;
  past it, refresh is rejected outright.
* Hardening vs Django: a refresh for a revoked/inactive session, or for a disabled user, is rejected.

Every cache interaction is fall-open.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

from core.errors import ConflictError, UnauthorizedError

from auth_service import tokens as jwt_tokens
from auth_service.cache_keys import refresh_lock_key, refresh_result_key
from auth_service.constants import REFRESH_RECORD_STATUS_ACTIVE, REFRESH_RECORD_STATUS_CONSUMED
from auth_service.context import ServiceContext
from auth_service.errors import AuthErrorCode as C
from auth_service.errors import TokenInvalidError
from auth_service.services.session import SessionService
from auth_service.services.token_family import TokenFamilyMap

logger = logging.getLogger(__name__)

IDEMPOTENCY_CACHE_TTL = 60
LOCK_TTL = 10
LOCK_WAIT_TIMEOUT = 5.0
LOCK_POLL_INTERVAL = 0.05


@dataclass
class RefreshResult:
    """``status``/``body`` are written to the wire verbatim (DRF: ``Response({"detail": ...}, 401)``)."""

    status: int
    body: dict[str, Any]


def _jti_tag(jti: str | None) -> str:
    return f"{jti[:8]}…" if jti else "<none>"


def _is_result(cached: Any) -> bool:
    return isinstance(cached, dict) and "body" in cached


class RefreshService:
    def __init__(self, ctx: ServiceContext, sessions: SessionService, families: TokenFamilyMap) -> None:
        self.ctx = ctx
        self.sessions = sessions
        self.families = families

    # ---- entry point -------------------------------------------------------------------
    async def refresh(self, *, refresh: str, ip: str | None, user_agent: str) -> RefreshResult:
        presented = jwt_tokens.decode_unverified(refresh)
        old_jti = str(presented.payload["jti"]) if presented and presented.payload.get("jti") else None
        if not old_jti:
            raise TokenInvalidError("Token is invalid or expired")  # malformed: standard simplejwt error

        fingerprint = hashlib.sha256(f"{ip or ''}|{(user_agent or '')[:500]}".encode()).hexdigest()
        presented_user_id = str(presented.payload["user_id"]) if presented and presented.payload.get("user_id") else None
        cache = self.ctx.cache

        cached = await cache.get(refresh_result_key(old_jti))
        if _is_result(cached):
            return self._serve_cached(cached, fingerprint, presented_user_id, old_jti)

        if not await cache.add(refresh_lock_key(old_jti), LOCK_TTL):
            cached = await self._wait_for_result(old_jti)
            if cached:
                return self._serve_cached(cached, fingerprint, presented_user_id, old_jti)
            if not await cache.add(refresh_lock_key(old_jti), LOCK_TTL):
                cached = await cache.get(refresh_result_key(old_jti))
                if _is_result(cached):
                    return self._serve_cached(cached, fingerprint, presented_user_id, old_jti)
                logger.warning(
                    "Refresh lock contention timed out; serving 503",
                    extra={"event": "auth.refresh.lock_contention", "jti": _jti_tag(old_jti)},
                )
                return RefreshResult(503, {"detail": "Token refresh in progress, please retry"})
        try:
            return await self._do_refresh(refresh, old_jti, ip, fingerprint, presented_user_id)
        finally:
            await cache.delete(refresh_lock_key(old_jti))

    async def _wait_for_result(self, jti: str) -> Any:
        deadline = time.monotonic() + LOCK_WAIT_TIMEOUT
        while time.monotonic() < deadline:
            cached = await self.ctx.cache.get(refresh_result_key(jti))
            if _is_result(cached):
                return cached
            await asyncio.sleep(LOCK_POLL_INTERVAL)
        return None

    # ---- internals --------------------------------------------------------------------
    async def _do_refresh(
        self, refresh: str, old_jti: str, ip: str | None, fingerprint: str, presented_user_id: str | None
    ) -> RefreshResult:
        cache = self.ctx.cache
        if await self.sessions.is_absolute_expiry_exceeded(old_jti):
            logger.info(
                "Refresh rejected: session past absolute expiry",
                extra={"event": "auth.refresh.absolute_expiry_exceeded", "jti": _jti_tag(old_jti)},
            )
            return RefreshResult(401, {"detail": "Session expired"})

        # SETNX the in-flight marker so we never clobber a result a peer just wrote.
        if not await cache.add(refresh_result_key(old_jti), LOCK_TTL):
            cached = await cache.get(refresh_result_key(old_jti))
            if _is_result(cached):
                return self._serve_cached(cached, fingerprint, presented_user_id, old_jti)
            await cache.delete(refresh_result_key(old_jti))
            await cache.add(refresh_result_key(old_jti), LOCK_TTL)

        try:
            body, rotated_user_id = await self._rotate(refresh, old_jti, ip)
        except _Blacklisted as exc:
            await cache.delete(refresh_result_key(old_jti))
            await self._handle_reuse(old_jti, refresh)
            raise TokenInvalidError(str(exc)) from exc
        except BaseException:
            await cache.delete(refresh_result_key(old_jti))
            raise

        await cache.set(
            refresh_result_key(old_jti),
            {"fingerprint": fingerprint, "user_id": rotated_user_id, "body": body},
            timeout=IDEMPOTENCY_CACHE_TTL,
        )
        logger.info("Token refreshed", extra={"event": "auth.token.refreshed", "jti": _jti_tag(old_jti)})
        return RefreshResult(200, body)

    async def _rotate(self, refresh: str, old_jti: str, ip: str | None) -> tuple[dict[str, Any], str]:
        settings = self.ctx.settings
        now = self.ctx.now()
        try:
            decoded = jwt_tokens.decode(refresh, jwt_tokens.REFRESH, settings, now=now)
        except jwt_tokens.TokenError as exc:
            raise TokenInvalidError("Token is invalid or expired") from exc

        async with self.ctx.uow_factory() as uow:
            record = await uow.refresh_records.get_by_jti(old_jti)
            if record is None and not settings.legacy_refresh_accept:
                # No ledger row = not a token we issued (or its row is gone): never rotate it. A
                # rotation without a row would consume nothing and write nothing -> an unlimited,
                # unrevocable chain.
                raise TokenInvalidError("Token is invalid or expired")
            if record is not None and record.status != REFRESH_RECORD_STATUS_ACTIVE:
                raise _Blacklisted("Token is blacklisted")
            session = await uow.sessions.get_by_jti(old_jti)
            if session is not None and not session.is_active:
                raise _Blacklisted("Token is blacklisted")  # revoked session: its refresh token is dead
            user = await uow.users.get_by_id(uuid.UUID(decoded.user_id))
            if user is None or not user.is_active:
                raise UnauthorizedError(
                    "No active account found with the given credentials", code=C.AUTHENTICATION_FAILED
                )

            if record is None:
                # Django-migration window (AUTH_LEGACY_REFRESH_ACCEPT): the presented JTI becomes a
                # CONSUMED row in this same transaction, so a legacy token truly works once.
                family_claim = decoded.family_id
                if session is None and not family_claim:
                    raise TokenInvalidError("Token is invalid or expired")
                try:
                    await uow.refresh_records.create(
                        user_id=user.id,
                        jti=old_jti,
                        session_family_id=session.session_family_id if session is not None else family_claim,  # type: ignore[arg-type]
                        expires_at=decoded.expires_at,
                        refresh_token_hash=jwt_tokens.hash_refresh_token(refresh),
                        status=REFRESH_RECORD_STATUS_CONSUMED,
                    )
                except ConflictError as exc:  # concurrent presentation of the same legacy token: loser = 401
                    raise TokenInvalidError("Token is invalid or expired") from exc
            elif await uow.refresh_records.mark_consumed(old_jti, now) == 0:
                raise _Blacklisted("Token is blacklisted")  # lost the atomic claim: someone else rotated it

            # exp: sliding, but never past the session's absolute cap (the JWT cannot outlive it)
            new_exp = now + settings.refresh_token_lifetime
            if session is not None and session.absolute_expiry is not None:
                new_exp = min(new_exp, session.absolute_expiry)
            elif session is None:  # legacy chain without a Session row: cap from the token's own iat
                iat = datetime.fromtimestamp(int(decoded.payload.get("iat", now.timestamp())), tz=UTC)
                new_exp = min(new_exp, iat + settings.absolute_session_lifetime)
            new_claims = dict(decoded.payload)
            new_claims["jti"] = uuid.uuid4().hex
            new_claims["iat"] = int(now.timestamp())
            new_claims["exp"] = int(new_exp.timestamp())
            new_refresh = jwt_tokens.encode_refresh(new_claims, settings)
            # Use the NEW refresh jti in the access token's refresh_jti claim (simplejwt's rotation
            # minted the access token from the OLD refresh: the claim pointed at a consumed token).
            new_access, _ = jwt_tokens.access_for_refresh(new_claims, now, settings)
            new_jti = str(new_claims["jti"])
            ledger_exp = datetime.fromtimestamp(int(new_claims["exp"]), tz=UTC)  # == the JWT exp
            family = session.session_family_id if session is not None else None
            if session is not None:
                await uow.sessions.update_jti(old_jti, new_jti, now=now, ip_address=ip, expires_at=ledger_exp)
            await uow.refresh_records.create(
                user_id=user.id,
                jti=new_jti,
                session_family_id=family or decoded.family_id,  # type: ignore[arg-type]
                expires_at=ledger_exp,
                refresh_token_hash=jwt_tokens.hash_refresh_token(new_refresh),
            )
            await uow.commit()

        if family is not None:
            await self.families.remember(str(new_claims["jti"]), family)
        return {"access": new_access, "refresh": new_refresh}, decoded.user_id

    def _serve_cached(self, cached: dict[str, Any], fingerprint: str, presented_user_id: str | None, old_jti: str) -> RefreshResult:
        """Bound by user id (mismatch = a different user replaying a leaked JTI) and fingerprint
        (usually roaming): 401 + log only - NEVER family revocation, or any leaked JTI replayed from
        another IP would lock the victim out of every device."""
        cached_user_id = cached.get("user_id")
        if cached_user_id and presented_user_id and cached_user_id != presented_user_id:
            logger.warning(
                "Refresh idempotency cache user mismatch",
                extra={"event": "auth.refresh.user_mismatch", "jti": _jti_tag(old_jti)},
            )
            return RefreshResult(401, {"detail": "Token is invalid or expired"})
        if cached.get("fingerprint") != fingerprint:
            logger.warning(
                "Refresh idempotency cache fingerprint mismatch",
                extra={"event": "auth.refresh.fingerprint_mismatch", "jti": _jti_tag(old_jti)},
            )
            return RefreshResult(401, {"detail": "Token is invalid or expired"})
        logger.info("Refresh idempotency cache hit", extra={"event": "auth.refresh.idempotency.hit", "jti": _jti_tag(old_jti)})
        return RefreshResult(200, dict(cached["body"]))

    async def _handle_reuse(self, presented_jti: str, presented_refresh: str) -> None:
        family_id = await self.sessions.find_family_for_token(presented_jti, presented_refresh or None)
        if family_id is None:
            logger.info(
                "Blacklisted refresh token presented but family unknown",
                extra={"event": "auth.refresh.reuse_unknown_family", "jti": _jti_tag(presented_jti)},
            )
            return
        try:
            await self.sessions.revoke_family_for_reuse(family_id, presented_jti)
        except (SQLAlchemyError, OSError):
            logger.exception(
                "Failed to revoke family after reuse detection",
                extra={"event": "auth.refresh.reuse_revoke_failed", "jti": _jti_tag(presented_jti)},
            )


class _Blacklisted(Exception):
    """Internal: the presented refresh token is already consumed/revoked."""


__all__ = ["RefreshResult", "RefreshService"]
