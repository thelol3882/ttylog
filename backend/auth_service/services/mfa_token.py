"""The pending-login token exchanged between the two TOTP login steps.

Raw value ``"<id>.<secret>"``: the row's own UUID is an indexed selector, the 256-bit secret is
stored hashed with the slow hasher. Single-use via a conditional UPDATE. It is a credential in its
own right: short-lived, bound to one user, rate limited (see ``AuthService.login_verify_mfa``).
"""

from __future__ import annotations

import secrets
import uuid
from datetime import timedelta
from typing import Any

from auth_service.constants import MFA_LOGIN_TOKEN_TTL_MINUTES
from auth_service.context import ServiceContext
from auth_service.hashers import acheck_password, amake_password
from auth_service.models import MFALoginToken
from auth_service.uow import AuthUoW

_SEPARATOR = "."


def _split(raw_token: str) -> tuple[str, str] | None:
    if not raw_token or _SEPARATOR not in raw_token:
        return None
    raw_id, secret = raw_token.split(_SEPARATOR, 1)
    if not raw_id or not secret:
        return None
    return raw_id, secret


class MFATokenService:
    def __init__(self, ctx: ServiceContext) -> None:
        self.ctx = ctx

    async def issue(self, user: Any) -> str:
        """Mint a fresh token for ``user`` (own transaction). Returns the raw ``"<id>.<secret>"``."""
        secret = secrets.token_urlsafe(32)
        token_hash = await amake_password(secret, iterations=self.ctx.settings.password_hash_iterations)
        async with self.ctx.uow_factory() as uow:
            token = await uow.mfa_tokens.create(
                user_id=user.id,
                token_hash=token_hash,
                expires_at=self.ctx.now() + timedelta(minutes=MFA_LOGIN_TOKEN_TTL_MINUTES),
            )
            await uow.commit()
        return f"{token.id}{_SEPARATOR}{secret}"

    async def lookup(self, uow: AuthUoW, raw_token: str) -> MFALoginToken | None:
        """Row for ``raw_token`` or None if malformed/unknown. Deliberately does NOT check expiry,
        consumption or the secret: callers need the row's ``user_id`` first (per-user lockout)."""
        parsed = _split(raw_token)
        if parsed is None:
            return None
        try:
            token_id = uuid.UUID(parsed[0])
        except ValueError:
            return None
        return await uow.mfa_tokens.get_by_id(token_id)

    async def secret_matches(self, raw_token: str, token: MFALoginToken) -> bool:
        parsed = _split(raw_token)
        if parsed is None:
            return False
        return await acheck_password(parsed[1], token.token_hash)

    def is_expired(self, token: MFALoginToken) -> bool:
        return self.ctx.now() >= token.expires_at

    async def consume(self, uow: AuthUoW, token: MFALoginToken) -> bool:
        """Atomically claim ``token``. ``False`` if already claimed (caller must NOT mint tokens)."""
        return await uow.mfa_tokens.consume(token, self.ctx.now())
