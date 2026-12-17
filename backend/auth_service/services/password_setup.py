"""Admin-issued password-setup magic link (staff onboarding): generate / consume."""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from core.errors import NotFoundError, ValidationError
from core.permissions import Actor, require_admin

from auth_service.constants import PASSWORD_SETUP_TOKEN_BYTES, PASSWORD_SETUP_TOKEN_TTL_HOURS
from auth_service.context import ServiceContext
from auth_service.errors import AuthErrorCode as C
from auth_service.hashers import amake_password
from auth_service.services.password_policy import enforce_password_policy
from auth_service.services.session import SessionService

logger = logging.getLogger(__name__)


def hash_setup_token(raw: str) -> str:
    # SHA-256 is enough: the raw token has 256 bits of entropy and is single-use.
    return hashlib.sha256(raw.encode()).hexdigest()


class PasswordSetupService:
    def __init__(self, ctx: ServiceContext, sessions: SessionService) -> None:
        self.ctx = ctx
        self.sessions = sessions

    async def generate(self, *, actor: Actor, user_id: UUID) -> dict[str, Any]:
        """Admin-only. The raw token is returned ONCE."""
        require_admin(actor)
        now = self.ctx.now()
        raw = secrets.token_urlsafe(PASSWORD_SETUP_TOKEN_BYTES)
        expires_at: datetime = now + timedelta(hours=PASSWORD_SETUP_TOKEN_TTL_HOURS)
        async with self.ctx.uow_factory() as uow:
            if not await uow.users.get_by_id(user_id):
                raise NotFoundError("User not found")
            await uow.setup_tokens.invalidate_active_for_user(user_id, now)
            await uow.setup_tokens.create(user_id=user_id, token_hash=hash_setup_token(raw), expires_at=expires_at, issued_by=actor.id)
            await uow.commit()
        return {"token": raw, "expires_at": expires_at}

    async def consume(self, *, token_raw: str, new_password: str) -> Any:
        """Validate the token, set the password (policy enforced), revoke EVERY session of the user
        (an admin may re-mint a link for an active account as a forced reset)."""
        async with self.ctx.uow_factory() as uow:
            token = await uow.setup_tokens.get_by_hash(hash_setup_token(token_raw))
            now = self.ctx.now()
            if not token or token.used_at is not None or now >= token.expires_at:
                raise ValidationError("Invalid or expired token.", code=C.INVALID_SETUP_TOKEN)
            user = await uow.users.get_by_id(token.user_id)
            if not user:
                raise NotFoundError("User not found")
            await enforce_password_policy(self.ctx, new_password, email=user.email, full_name=user.full_name)
            new_hash = await amake_password(new_password, iterations=self.ctx.settings.password_hash_iterations)
            await uow.users.set_password(user, new_hash, must_change_password=False)
            await uow.setup_tokens.mark_used(token, now)
            result = await self.sessions.revoke_all_in_uow(uow, user.id, reason="password_setup_completed")
            await uow.commit()
        await self.sessions.finish_revoke(result)
        logger.info("admin.password_setup.consumed", extra={"user_id": str(user.id)})
        return user
