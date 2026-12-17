"""AuthService - login / MFA step 2 / issue_tokens / logout / me / password change.

``issue_tokens`` is THE single token-minting path: every flow that mints a session (password,
phone, social, passkey, MFA step 2) goes through it. It generates the ``session_family_id``, bakes
it into the refresh token, creates the ``Session`` row, remembers the family in the cache and
writes the ``RefreshTokenRecord`` ledger row in ONE transaction. A second minting path produces
access tokens without the family claim, so the family deny-list silently skips them
(PROPAGATION: phone login did exactly this).
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from core.errors import NotFoundError, UnauthorizedError, ValidationError
from core.models import uuid7
from core.permissions import Actor

from auth_service import tokens as jwt_tokens
from auth_service.context import ServiceContext
from auth_service.errors import AuthErrorCode as C
from auth_service.events import NewDeviceLogin, SessionIssued
from auth_service.hashers import acheck_password, amake_password, make_password
from auth_service.models import Session
from auth_service.request_meta import RequestMeta
from auth_service.services.device_alert import is_new_device
from auth_service.services.lockout import Lockout
from auth_service.services.mfa_token import MFATokenService
from auth_service.services.password_policy import enforce_password_policy
from auth_service.services.revocation import FamilyRevocation
from auth_service.services.session import SessionService
from auth_service.services.token_family import TokenFamilyMap
from auth_service.services.totp import TOTPService

logger = logging.getLogger(__name__)


@lru_cache(maxsize=8)
def _dummy_hash(iterations: int) -> str:
    """Real PBKDF2 work for the unknown-email path so wrong-email and wrong-password take the same
    wall-clock time (no user-enumeration timing oracle)."""
    return make_password("anti-enumeration-placeholder", iterations=iterations)


@dataclass
class TokenPair:
    """Plain DTO returned by login (not a schema; routers project it onto the wire)."""

    access: str
    refresh: str | None
    access_expires_in: int
    refresh_expires_in: int | None
    user: Any
    session: Session | None
    mfa_setup_required: bool = False


@dataclass
class MFAChallenge:
    """Step-1 response when the account has TOTP enabled: no tokens, no session."""

    mfa_token: str
    user: Any
    mfa_required: bool = True


class AuthService:
    def __init__(
        self,
        ctx: ServiceContext,
        *,
        lockout: Lockout,
        sessions: SessionService,
        families: TokenFamilyMap,
        revocation: FamilyRevocation,
        totp: TOTPService,
        mfa_tokens: MFATokenService,
    ) -> None:
        self.ctx = ctx
        self.lockout = lockout
        self.sessions = sessions
        self.families = families
        self.revocation = revocation
        self.totp = totp
        self.mfa_tokens = mfa_tokens

    # ---- login -----------------------------------------------------------------------
    async def login(self, *, email: str, password: str, meta: RequestMeta) -> TokenPair | MFAChallenge:
        normalised = (email or "").strip().lower()

        # Lockout BEFORE any password work: a locked attacker cannot use the endpoint as a timing oracle.
        if await self.lockout.login.is_locked(normalised):
            await self._record_attempt(user_id=None, email=normalised, meta=meta, success=False, reason="account_locked")
            raise UnauthorizedError(
                "Account temporarily locked. Try again later.",
                code=C.ACCOUNT_LOCKED,
                details={"retry_after_seconds": await self.lockout.login.remaining_seconds(normalised)},
            )

        async with self.ctx.uow_factory() as uow:
            user = await uow.users.get_by_email(normalised)
        iterations = self.ctx.settings.password_hash_iterations
        password_ok = await acheck_password(password, user.password if user else _dummy_hash(iterations))
        if not user or not password_ok:
            await self.lockout.login.record_failure(normalised)
            await self._record_attempt(
                user_id=user.id if user else None, email=normalised, meta=meta, success=False, reason="invalid_credentials"
            )
            # AUDIT: host may record auth.login_failed here
            raise UnauthorizedError("Invalid email or password", code=C.INVALID_CREDENTIALS)

        if not user.is_active:
            await self._record_attempt(user_id=user.id, email=normalised, meta=meta, success=False, reason="account_disabled")
            raise UnauthorizedError("Account is disabled", code=C.ACCOUNT_DISABLED)

        await self.lockout.login.clear(normalised)

        # Two-step login: a TOTP user proves the password here; NO tokens and NO Session on this leg.
        if await self.totp.is_enabled(user):
            mfa_token = await self.mfa_tokens.issue(user)
            await self._record_attempt(user_id=user.id, email=normalised, meta=meta, success=True, reason="mfa_challenge_issued")
            # AUDIT: host may record auth.mfa_challenge_issued here
            return MFAChallenge(mfa_token=mfa_token, user=user)

        pair = await self.issue_tokens(user=user, meta=meta)
        await self._record_attempt(user_id=user.id, email=normalised, meta=meta, success=True, reason="")
        # AUDIT: host may record auth.login here
        return pair

    # ---- MFA login step 2 -------------------------------------------------------------
    async def login_verify_mfa(self, *, mfa_token: str, code: str, meta: RequestMeta) -> TokenPair:
        """Redeem ``mfa_token`` + a TOTP/recovery code. Rate-limited per token AND per user; every
        failure path raises the same generic ``invalid_mfa`` so the endpoint is no oracle. The token
        is claimed (atomic conditional UPDATE) only AFTER the code verified, so a merely wrong code
        never burns it (retry is bounded by the lockout) and two concurrent redemptions cannot both
        mint tokens."""
        token_key = f"token:{hashlib.sha256(mfa_token.encode()).hexdigest()}"
        mfa = self.lockout.mfa

        if await mfa.is_locked(token_key):
            raise self._invalid_mfa()

        async with self.ctx.uow_factory() as uow:
            row = await self.mfa_tokens.lookup(uow, mfa_token)
            if row is None:
                await mfa.record_failure(token_key)
                raise self._invalid_mfa()

            user_key = f"user:{row.user_id}"
            if await mfa.is_locked(user_key):
                raise self._invalid_mfa()

            if (
                self.mfa_tokens.is_expired(row)
                or row.consumed_at is not None
                or not await self.mfa_tokens.secret_matches(mfa_token, row)
            ):
                await mfa.record_failure(token_key)
                await mfa.record_failure(user_key)
                raise self._invalid_mfa()

            user = await uow.users.get_by_id(row.user_id)
            if user is None or not user.is_active or not await self.totp.verify_and_consume(uow, user, code):
                # A recovery-code/TOTP step claim made before failing must not be rolled back silently
                await uow.commit()
                await mfa.record_failure(token_key)
                await mfa.record_failure(user_key)
                raise self._invalid_mfa()

            if not await self.mfa_tokens.consume(uow, row):
                raise self._invalid_mfa()  # lost the single-use race: no tokens for the loser
            await uow.commit()

        await mfa.clear(token_key)
        await mfa.clear(user_key)

        pair = await self.issue_tokens(user=user, meta=meta)
        await self._record_attempt(user_id=user.id, email=user.email, meta=meta, success=True, reason="")
        # AUDIT: host may record auth.login (mfa=True) here
        return pair

    @staticmethod
    def _invalid_mfa() -> UnauthorizedError:
        return UnauthorizedError("Invalid or expired MFA challenge", code=C.INVALID_MFA)

    async def _record_attempt(self, *, user_id: Any, email: str, meta: RequestMeta, success: bool, reason: str) -> None:
        """Durable forensic login log (own short transaction; failures are swallowed)."""
        try:
            async with self.ctx.uow_factory() as uow:
                await uow.login_attempts.record(
                    user_id=user_id,
                    email=email,
                    ip_address=meta.ip_address,
                    user_agent=meta.user_agent,
                    success=success,
                    failure_reason=reason,
                )
                await uow.commit()
        except Exception:  # noqa: BLE001
            logger.exception("Failed to record login attempt", extra={"email": email, "success": success})

    # ---- the single minting path ----------------------------------------------------------
    async def issue_tokens(self, *, user: Any, meta: RequestMeta) -> TokenPair:
        settings = self.ctx.settings
        now = self.ctx.now()
        family_id = uuid7()
        # absolute_expiry is computed ONCE here, never on rotation: that is what makes it a cap. The
        # refresh JWT's own exp is capped at it too, so no token can outlive its session.
        absolute_expiry = now + settings.absolute_session_lifetime
        refresh_claims = jwt_tokens.new_refresh_claims(user.id, family_id, now, settings, absolute_expiry=absolute_expiry)
        raw_refresh = jwt_tokens.encode_refresh(refresh_claims, settings)
        raw_access, access_claims = jwt_tokens.access_for_refresh(refresh_claims, now, settings)
        jti = str(refresh_claims["jti"])
        refresh_exp = datetime.fromtimestamp(int(refresh_claims["exp"]), tz=UTC)

        async with self.ctx.uow_factory() as uow:
            session = await uow.sessions.create(
                user_id=user.id,
                refresh_token_jti=jti,
                expires_at=refresh_exp,
                device_type=meta.device_type,
                browser=meta.browser,
                browser_version=meta.browser_version,
                os=meta.os,
                os_version=meta.os_version,
                ip_address=meta.ip_address,
                session_family_id=family_id,
                absolute_expiry=absolute_expiry,
                last_activity=now,
            )
            await uow.refresh_records.create(
                user_id=user.id,
                jti=jti,
                session_family_id=family_id,
                expires_at=refresh_exp,  # == the JWT exp: cleanup only ever deletes rows of dead JWTs
                refresh_token_hash=jwt_tokens.hash_refresh_token(raw_refresh),
            )
            new_device = await is_new_device(uow, session)
            await uow.commit()
        await self.families.remember(jti, family_id)

        # New-device alert decision lives HERE (every login path funnels through) so a social login
        # - which needs no password - is not silent. Events are delivered after the request succeeded
        # and a failing subscriber can never fail the login.
        if new_device:
            self.ctx.events.publish(NewDeviceLogin(user_id=user.id, session_id=session.id))
        # Geo enrichment / impossible-travel: unconditionally, every login.
        self.ctx.events.publish(SessionIssued(session_id=session.id))

        return TokenPair(
            access=raw_access,
            refresh=raw_refresh,
            access_expires_in=max(int(access_claims["exp"]) - int(now.timestamp()), 0),
            refresh_expires_in=max(int(refresh_claims["exp"]) - int(now.timestamp()), 0),
            user=user,
            session=session,
            mfa_setup_required=await self.totp.mfa_setup_required_for(user),
        )

    # ---- logout ----------------------------------------------------------------------------
    async def logout(self, *, refresh_token: str | None) -> None:
        """RFC 7009: the presented refresh token authorises its own revocation (works after the
        access token expired). Idempotent, best-effort: absent / malformed / already-revoked is a no-op."""
        if not refresh_token:
            return
        try:
            decoded = jwt_tokens.decode(refresh_token, jwt_tokens.REFRESH, self.ctx.settings, now=self.ctx.now())
        except jwt_tokens.TokenError:
            return
        jti = decoded.jti
        now = self.ctx.now()
        async with self.ctx.uow_factory() as uow:
            record = await uow.refresh_records.get_by_jti(jti)
            if record is not None and record.status != "active":
                return  # already blacklisted
            session = await uow.sessions.get_by_jti(jti)
            await uow.sessions.deactivate_by_jti(jti, now)
            await uow.refresh_records.revoke_jti(jti, now)
            await uow.commit()
        if session:
            await self.revocation.revoke_families_access([str(session.session_family_id)])
            # AUDIT: host may record auth.logout here
        await self.families.forget(jti)

    # ---- me --------------------------------------------------------------------------------
    async def get_me(self, *, actor: Actor) -> Any:
        async with self.ctx.uow_factory() as uow:
            user = await uow.users.get_by_id(actor.id)
        if not user:
            raise NotFoundError("User not found")
        return user

    async def update_me(self, *, actor: Actor, version: int, data: dict[str, Any]) -> Any:
        """Optimistic-locked PATCH of the caller's own profile (email / roles are not editable here)."""
        data = dict(data)
        if "phone" in data and not data["phone"]:
            data["phone"] = None
        async with self.ctx.uow_factory() as uow:
            user = await uow.users.optimistic_update(actor.id, version, data)
            await uow.commit()
        return user

    # ---- password change ---------------------------------------------------------------------
    async def change_password(
        self, *, actor: Actor, old_password: str, new_password: str, current_family_id: str | None = None
    ) -> None:
        """Self-service change - current password required. Spares the caller's own session family
        (``current_family_id`` = the ``session_family_id`` claim of the access token used); every
        other session / refresh family is revoked. ``None`` revokes everything."""
        async with self.ctx.uow_factory() as uow:
            user = await uow.users.get_by_id(actor.id)
        if not user:
            raise NotFoundError("User not found")
        if not await acheck_password(old_password, user.password):
            raise ValidationError("Current password is incorrect", code=C.INVALID_CURRENT_PASSWORD)
        await enforce_password_policy(self.ctx, new_password, email=user.email, full_name=user.full_name)
        new_hash = await amake_password(new_password, iterations=self.ctx.settings.password_hash_iterations)
        async with self.ctx.uow_factory() as uow:
            db_user = await uow.users.get_by_id(actor.id)
            if not db_user:
                raise NotFoundError("User not found")
            await uow.users.set_password(db_user, new_hash, must_change_password=False)
            # A stolen session must not survive its victim changing the password.
            result = await self.sessions.revoke_all_in_uow(
                uow, actor.id, reason="password_changed", except_family_id=current_family_id
            )
            await uow.commit()
        await self.sessions.finish_revoke(result)
        # AUDIT: host may record auth.password_changed here
