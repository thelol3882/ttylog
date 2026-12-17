"""Cache JTI -> session-family map (an OPTIMISATION: the DB ledger is the authority).

Reuse detection needs "which family does this presented (already-consumed) JTI belong to"; the
cache makes it one round trip. On a miss/outage ``SessionService.find_family_for_token`` falls back
to the ``RefreshTokenRecord`` ledger, so a cache flush never silently disables theft detection.
"""

from __future__ import annotations

from uuid import UUID

from auth_service.cache_keys import jti_family_key
from auth_service.context import ServiceContext


class TokenFamilyMap:
    def __init__(self, ctx: ServiceContext) -> None:
        self.ctx = ctx

    async def remember(self, jti: str, family_id: UUID | str) -> None:
        ttl = int(self.ctx.settings.refresh_token_lifetime.total_seconds())
        await self.ctx.cache.set(jti_family_key(jti), str(family_id), timeout=ttl)

    async def lookup(self, jti: str) -> str | None:
        value = await self.ctx.cache.get(jti_family_key(jti))
        return None if value is None else str(value)

    async def forget(self, jti: str) -> None:
        await self.ctx.cache.delete(jti_family_key(jti))
