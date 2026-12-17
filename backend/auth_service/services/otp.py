"""OTP issue/verify (email + phone). Delivery is an event (``OtpIssued``) handled by the host's
``AuthHooks.send_otp`` in a background subscriber - never on the request path."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from core.errors import ValidationError
from core.validators import validate_e164

from auth_service.constants import (
    OTP_CHANNEL_EMAIL,
    OTP_CHANNEL_PHONE,
    OTP_CODE_LENGTH,
    OTP_CODE_TTL_MINUTES,
    OTP_MAX_VERIFY_ATTEMPTS,
)
from auth_service.context import ServiceContext
from auth_service.errors import AuthErrorCode as C
from auth_service.events import OtpIssued
from auth_service.hashers import acheck_password, amake_password, generate_reset_code
from auth_service.models import OTPCode
from auth_service.services.lockout import Lockout
from auth_service.uow import AuthUoW

logger = logging.getLogger(__name__)


def normalise_phone(phone: str) -> str:
    """Validate + format to E.164 via ``core.validators.validate_e164`` (one implementation);
    re-raised as ``invalid_phone`` for the service layer."""
    try:
        return validate_e164(phone)
    except ValidationError as exc:
        raise ValidationError("Invalid phone number", code=C.INVALID_PHONE) from exc


class OTPService:
    def __init__(self, ctx: ServiceContext, lockout: Lockout) -> None:
        self.ctx = ctx
        self.lockout = lockout

    # ---- request ------------------------------------------------------------------------
    async def request_email(self, *, email: str, lang: str = "en") -> None:
        normalised = (email or "").strip().lower()
        if not normalised:
            raise ValidationError("Invalid email", code=C.INVALID_EMAIL)
        await self._issue(destination=normalised, channel=OTP_CHANNEL_EMAIL, lang=lang)

    async def request_phone(self, *, phone: str, lang: str = "en") -> None:
        await self._issue(destination=normalise_phone(phone), channel=OTP_CHANNEL_PHONE, lang=lang)

    async def _issue(self, *, destination: str, channel: str, lang: str) -> None:
        # Never branches on whether the destination has an account (anti-enumeration).
        code = generate_reset_code(OTP_CODE_LENGTH)
        code_hash = await amake_password(code, iterations=self.ctx.settings.password_hash_iterations)
        now = self.ctx.now()
        async with self.ctx.uow_factory() as uow:
            await uow.otps.invalidate_active_for(destination=destination, channel=channel, now=now)
            await uow.otps.create(
                destination=destination,
                channel=channel,
                code_hash=code_hash,
                expires_at=now + timedelta(minutes=OTP_CODE_TTL_MINUTES),
            )
            await uow.commit()
        self.ctx.events.publish(OtpIssued(channel=channel, recipient=destination, code=code, lang=lang))

    # ---- verify -------------------------------------------------------------------------
    async def verify_email(self, *, email: str, code: str) -> Any:
        normalised = (email or "").strip().lower()
        async with self.ctx.uow_factory() as uow:
            otp = await self._consume(uow, destination=normalised, channel=OTP_CHANNEL_EMAIL, code=code)
            user = await uow.users.get_by_email(normalised)
            if user is not None and not user.email_verified:
                await uow.users.touch(user, email_verified=True)
            await uow.otps.mark_verified(otp, self.ctx.now())
            await uow.commit()
        return user

    async def verify_phone(self, *, phone: str, code: str) -> Any:
        e164 = normalise_phone(phone)
        async with self.ctx.uow_factory() as uow:
            otp = await self._consume(uow, destination=e164, channel=OTP_CHANNEL_PHONE, code=code)
            user = await uow.users.get_by_phone(e164)
            if user is not None and not user.phone_verified:
                await uow.users.touch(user, phone_verified=True)
            await uow.otps.mark_verified(otp, self.ctx.now())
            await uow.commit()
        return user

    async def _consume(self, uow: AuthUoW, *, destination: str, channel: str, code: str) -> OTPCode:
        """Latest unverified OTP whose code matches. Failures are committed (attempt counters + the
        verify-attempt log must persist) before raising the generic ``invalid_otp``."""
        otp_lock = self.lockout.otp
        if await otp_lock.is_locked(destination):
            await self._fail(uow, destination, record_lockout=False)

        otp = await uow.otps.latest_unverified_for(destination=destination, channel=channel)
        if otp is None or self.ctx.now() >= otp.expires_at or (otp.attempts or 0) >= OTP_MAX_VERIFY_ATTEMPTS:
            await self._fail(uow, destination)
        assert otp is not None

        if not await acheck_password(code, otp.code_hash):
            await uow.otps.increment_attempts(otp)
            await self._fail(uow, destination)

        await otp_lock.clear(destination)
        await self._record_attempt(uow, destination, success=True)
        return otp

    async def _fail(self, uow: AuthUoW, destination: str, *, record_lockout: bool = True) -> None:
        if record_lockout:
            await self.lockout.otp.record_failure(destination)
        await self._record_attempt(uow, destination, success=False)
        await uow.commit()
        raise ValidationError("Invalid or expired OTP code", code=C.INVALID_OTP)

    async def _record_attempt(self, uow: AuthUoW, destination: str, *, success: bool) -> None:
        try:
            await uow.otp_attempts.record(destination=destination, ip_address=None, success=success)
        except Exception:  # noqa: BLE001 - forensic log must not affect the response
            logger.exception("Failed to record OTP verify attempt")
