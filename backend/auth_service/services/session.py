"""SessionService - list/revoke + refresh-time bookkeeping + the single "revoke everything" primitive."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from core.errors import NotFoundError
from core.pagination import PageParams
from core.permissions import Actor, require_admin

from auth_service.context import ServiceContext
from auth_service.services.revocation import FamilyRevocation
from auth_service.services.token_family import TokenFamilyMap
from auth_service.tokens import hash_refresh_token
from auth_service.uow import AuthUoW

logger = logging.getLogger(__name__)


@dataclass
class RevokeResult:
    """DB part of a bulk revoke; call ``SessionService.finish_revoke`` AFTER the UoW commits."""

    revoked: int = 0
    family_ids: list[str] = field(default_factory=list)


class SessionService:
    def __init__(self, ctx: ServiceContext, revocation: FamilyRevocation, families: TokenFamilyMap) -> None:
        self.ctx = ctx
        self.revocation = revocation
        self.families = families

    # ---- self-service ----------------------------------------------------------------
    async def list_for_actor(self, actor: Actor, params: PageParams) -> tuple[list[Any], int, PageParams]:
        async with self.ctx.uow_factory() as uow:
            return await uow.sessions.page_active_for_user(actor.id, params, self.ctx.now())

    async def revoke_for_actor(self, *, actor: Actor, session_id: UUID) -> None:
        now = self.ctx.now()
        async with self.ctx.uow_factory() as uow:
            session = await uow.sessions.get_active_for_user(actor.id, session_id)
            if not session:
                raise NotFoundError("Session not found")
            await self._revoke_session_family(uow, session, now)
            await uow.commit()
        await self.revocation.revoke_families_access([str(session.session_family_id)])

    async def _revoke_session_family(self, uow: AuthUoW, session: Any, now: datetime) -> None:
        """Deactivate the session AND kill its refresh-token chain in the ledger.

        Hardening vs Django: there, revoking a session left the refresh token usable (it only set a
        short access-token deny marker), so the attacker's refresh token kept rotating and minted
        working access tokens once the marker lapsed. Here the ledger is revoked as well.
        """
        await uow.sessions.deactivate(session, now, reason="revoked")
        await uow.refresh_records.revoke_family(session.session_family_id, now)

    # ---- refresh-time bookkeeping ----------------------------------------------------------
    async def find_family_for_token(self, jti: str, raw_refresh: str | None = None) -> str | None:
        """Cache pointer -> DB hash match -> DB JTI match (the DB is the correctness boundary)."""
        family = await self.families.lookup(jti)
        if family is not None:
            return family
        async with self.ctx.uow_factory() as uow:
            if raw_refresh:
                family = await uow.refresh_records.family_for_refresh_hash(hash_refresh_token(raw_refresh))
                if family is not None:
                    return family
            return await uow.refresh_records.family_for_jti(jti)

    async def find_family_for_jti(self, jti: str) -> str | None:
        return await self.find_family_for_token(jti)

    async def is_absolute_expiry_exceeded(self, jti: str) -> bool:
        """Fall-open: ``False`` when the session is unknown or has no ``absolute_expiry`` (legacy)."""
        async with self.ctx.uow_factory() as uow:
            session = await uow.sessions.get_by_jti(jti)
        if session is None or session.absolute_expiry is None:
            return False
        return self.ctx.now() > session.absolute_expiry

    async def revoke_family_for_reuse(self, family_id: str, presented_jti: str) -> int:
        """Token-theft response: revoke every active session of the family + the whole ledger chain."""
        now = self.ctx.now()
        async with self.ctx.uow_factory() as uow:
            revoked = await uow.sessions.revoke_family(family_id, now, reason="reuse_detected")
            await uow.refresh_records.revoke_family(family_id, now)
            await uow.commit()
        await self.families.forget(presented_jti)
        await self.revocation.revoke_families_access([str(family_id)])
        logger.warning(
            "Token reuse detected; revoked session family",
            extra={"event": "auth.refresh.reuse_detected", "family_id": str(family_id), "revoked_count": revoked},
        )
        return revoked

    # ---- bulk revoke (password mutations) ---------------------------------------------------
    async def revoke_all_in_uow(
        self, uow: AuthUoW, user_id: UUID, *, reason: str, except_family_id: str | None = None
    ) -> RevokeResult:
        """The single "revoke everything" primitive every password-mutation flow calls INSIDE its
        own transaction (so the password write and the revocation are atomic): Session rows + the
        refresh-token ledger. ``except_family_id`` spares the caller's own session (self-service
        change); reset / admin reset / setup completion pass ``None``. Follow with
        ``finish_revoke`` after commit to set the access-token deny markers."""
        now = self.ctx.now()
        families = await uow.sessions.active_family_ids_for_user(user_id, except_family_id=except_family_id)
        revoked = await uow.sessions.revoke_all_for_user(user_id, now, reason=reason, except_family_id=except_family_id)
        await uow.refresh_records.revoke_all_for_user(user_id, now, except_family_id=except_family_id)
        return RevokeResult(revoked=revoked, family_ids=families)

    async def finish_revoke(self, result: RevokeResult) -> None:
        await self.revocation.revoke_families_access(result.family_ids)

    async def revoke_all_for_user(self, user_id: UUID, *, reason: str, except_family_id: str | None = None) -> int:
        async with self.ctx.uow_factory() as uow:
            result = await self.revoke_all_in_uow(uow, user_id, reason=reason, except_family_id=except_family_id)
            await uow.commit()
        await self.finish_revoke(result)
        return result.revoked

    # ---- admin ----------------------------------------------------------------------------
    async def list_all_for_user_id(self, *, actor: Actor, user_id: UUID) -> list[Any]:
        require_admin(actor)
        async with self.ctx.uow_factory() as uow:
            return await uow.sessions.list_all_for_user_id(user_id)

    async def revoke_any(self, *, actor: Actor, session_id: UUID) -> None:
        require_admin(actor)
        now = self.ctx.now()
        async with self.ctx.uow_factory() as uow:
            session = await uow.sessions.get_by_id(session_id)
            if not session:
                raise NotFoundError("Session not found")
            await self._revoke_session_family(uow, session, now)
            await uow.commit()
        await self.revocation.revoke_families_access([str(session.session_family_id)])
