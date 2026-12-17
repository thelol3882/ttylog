"""Per-family access-token deny-list (the stateless-JWT gap).

When a session family is revoked (reuse, logout, session revoke, password mutation) the refresh
token is dead in the DB but already-issued ACCESS tokens would live on until their TTL. A short
cache marker keyed by ``session_family_id`` (TTL = access-token lifetime) lets the resolver reject
them immediately. Fall-open on a cache outage: exposure is bounded by the access-token lifetime.
"""

from __future__ import annotations

from collections.abc import Iterable

from auth_service.cache_keys import family_revoked_key
from auth_service.context import ServiceContext


class FamilyRevocation:
    def __init__(self, ctx: ServiceContext) -> None:
        self.ctx = ctx

    async def revoke_family_access(self, family_id: str) -> None:
        ttl = int(self.ctx.settings.access_token_lifetime.total_seconds())
        await self.ctx.cache.set(family_revoked_key(str(family_id)), "1", timeout=ttl)

    async def revoke_families_access(self, family_ids: Iterable[str]) -> None:
        for family_id in family_ids:
            try:
                await self.revoke_family_access(family_id)
            except Exception:  # noqa: BLE001 - a cache problem must never break the calling flow
                pass

    async def is_family_revoked(self, family_id: str) -> bool:
        return await self.ctx.cache.get(family_revoked_key(str(family_id))) is not None
