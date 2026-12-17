"""Short-lived single-use WebAuthn challenges (registration bound to the user, authentication unbound).

The challenge (base64url) is the cache key, so "exists" and "consume" are one round trip. FAILS
CLOSED, unlike this package's other cache helpers: a challenge that cannot be positively confirmed
(cache outage -> ``get`` returns ``None``) is rejected, never assumed fine.
"""

from __future__ import annotations

import base64

from auth_service.cache_keys import passkey_authentication_challenge_key, passkey_registration_challenge_key
from auth_service.context import ServiceContext


def _b64(challenge: bytes) -> str:
    return base64.urlsafe_b64encode(challenge).decode().rstrip("=")


class PasskeyChallengeService:
    def __init__(self, ctx: ServiceContext) -> None:
        self.ctx = ctx

    @property
    def _ttl(self) -> int:
        return int(self.ctx.settings.webauthn_challenge_ttl_seconds)

    async def issue_registration_challenge(self, challenge: bytes, *, user_id: str) -> None:
        await self.ctx.cache.set(passkey_registration_challenge_key(_b64(challenge)), str(user_id), timeout=self._ttl)

    async def consume_registration_challenge(self, challenge: bytes, *, user_id: str) -> bool:
        """True only if known, unexpired and issued to ``user_id``. Deletes unconditionally."""
        key = passkey_registration_challenge_key(_b64(challenge))
        raw = await self.ctx.cache.pop(key)  # atomic GETDEL
        return raw is not None and str(raw) == str(user_id)

    async def issue_authentication_challenge(self, challenge: bytes) -> None:
        await self.ctx.cache.set(passkey_authentication_challenge_key(_b64(challenge)), "1", timeout=self._ttl)

    async def consume_authentication_challenge(self, challenge: bytes) -> bool:
        key = passkey_authentication_challenge_key(_b64(challenge))
        raw = await self.ctx.cache.pop(key)
        return raw is not None
