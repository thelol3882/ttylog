"""Password reset (forgot-password): request / verify.

* ``request`` always succeeds publicly - never reveals whether the email exists.
* ``verify`` enforces the password policy and revokes EVERY session of the account (no trusted
  "current session" to spare in an unauthenticated flow). MUST PROPAGATE (both).
"""

from __future__ import annotations

from datetime import timedelta

from core.errors import ValidationError

from auth_service.constants import PASSWORD_RESET_CODE_TTL_MINUTES, PASSWORD_RESET_MAX_ATTEMPTS
from auth_service.context import ServiceContext
from auth_service.errors import AuthErrorCode as C
from auth_service.events import PasswordResetCodeIssued
from auth_service.hashers import acheck_password, amake_password, generate_reset_code
from auth_service.services.password_policy import enforce_password_policy
from auth_service.services.session import SessionService


class PasswordResetService:
    def __init__(self, ctx: ServiceContext, sessions: SessionService) -> None:
        self.ctx = ctx
        self.sessions = sessions

    async def request(self, *, email: str, lang: str = "en") -> None:
        normalised = (email or "").strip().lower()
        async with self.ctx.uow_factory() as uow:
            user = await uow.users.get_by_email(normalised)
        if not user or not user.is_active:
            return
        code = generate_reset_code()
        code_hash = await amake_password(code, iterations=self.ctx.settings.password_hash_iterations)
        now = self.ctx.now()
        async with self.ctx.uow_factory() as uow:
            await uow.password_resets.invalidate_active_for_user(user.id, now)
            await uow.password_resets.create(
                user_id=user.id, code_hash=code_hash, expires_at=now + timedelta(minutes=PASSWORD_RESET_CODE_TTL_MINUTES)
            )
            await uow.commit()
        self.ctx.events.publish(PasswordResetCodeIssued(email=user.email, code=code, lang=lang))

    async def verify(self, *, email: str, code: str, new_password: str) -> None:
        normalised = (email or "").strip().lower()
        invalid = ValidationError("Invalid email or code", code=C.INVALID_RESET_CODE)
        async with self.ctx.uow_factory() as uow:
            user = await uow.users.get_by_email(normalised)
            if not user or not user.is_active:
                raise invalid
            reset = await uow.password_resets.latest_unused_for_user(user.id)
            if reset is None:
                raise invalid
            now = self.ctx.now()
            if now >= reset.expires_at:
                raise ValidationError("Code has expired. Request a new one.", code=C.RESET_CODE_EXPIRED)
            if reset.attempts >= PASSWORD_RESET_MAX_ATTEMPTS:
                await uow.password_resets.mark_used(reset, now)
                await uow.commit()
                raise ValidationError("Too many attempts. Request a new code.", code=C.RESET_CODE_EXHAUSTED)

            await uow.password_resets.increment_attempts(reset)
            await uow.commit()  # the attempt counts even when the code is wrong

            if not await acheck_password(code, reset.code_hash):
                raise invalid

            # The policy must run HERE too: this anonymous flow is exactly how an account would be
            # downgraded to a trivial password.
            await enforce_password_policy(self.ctx, new_password, email=user.email, full_name=user.full_name)
            new_hash = await amake_password(new_password, iterations=self.ctx.settings.password_hash_iterations)

            await uow.users.set_password(user, new_hash, must_change_password=False)
            await uow.password_resets.mark_used(reset, now)
            result = await self.sessions.revoke_all_in_uow(uow, user.id, reason="password_reset")
            await uow.commit()
        await self.sessions.finish_revoke(result)
        # AUDIT: host may record auth.password_reset here
