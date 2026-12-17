"""TOTP two-factor authentication - enrolment, verification, recovery codes.

* Secret at rest: ``TOTPDevice.secret`` is ``EncryptedText(purpose="totp")`` (own key space).
* Confirm-before-enable AND acknowledge-before-enforce: ``enroll_start`` -> ``enroll_confirm``
  (proves a code, mints the recovery codes shown ONCE) -> ``enroll_activate`` (the user's "I saved
  my codes" click; only this turns TOTP on).
* Replay + drift: current step +-1 accepted, anything at or before ``last_accepted_step`` rejected.
* Changing the second factor (disable / regenerate) needs re-proof: password OR a valid code.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pyotp

from core.errors import ConflictError, NotFoundError, ValidationError
from core.permissions import Actor

from auth_service.constants import RECOVERY_CODE_ALPHABET, RECOVERY_CODE_COUNT, RECOVERY_CODE_GROUP_LENGTH
from auth_service.context import ServiceContext
from auth_service.errors import AuthErrorCode as C
from auth_service.hashers import acheck_password, amake_password
from auth_service.services.lockout import Lockout
from auth_service.uow import AuthUoW


def _generate_recovery_code() -> str:
    body = "".join(secrets.choice(RECOVERY_CODE_ALPHABET) for _ in range(RECOVERY_CODE_GROUP_LENGTH * 2))
    return f"{body[:RECOVERY_CODE_GROUP_LENGTH]}-{body[RECOVERY_CODE_GROUP_LENGTH:]}"


def _match_totp_step(secret: str, code: str, *, last_accepted_step: int | None, now: datetime | None = None) -> int | None:
    """Absolute time-step ``code`` matched, or None. Steps at or before ``last_accepted_step`` are skipped."""
    code = (code or "").strip()
    if not code.isdigit():
        return None
    totp = pyotp.TOTP(secret)
    now = now or datetime.now(UTC)
    current_step = totp.timecode(now)
    for offset in (0, -1, 1):
        step = current_step + offset
        if last_accepted_step is not None and step <= last_accepted_step:
            continue
        if secrets.compare_digest(code, totp.at(now, counter_offset=offset)):
            return step
    return None


@dataclass(frozen=True)
class TOTPEnrollment:
    secret: str
    otpauth_uri: str


class TOTPService:
    def __init__(self, ctx: ServiceContext, lockout: Lockout) -> None:
        self.ctx = ctx
        self.lockout = lockout

    # ---- status -----------------------------------------------------------------
    async def is_enabled(self, user: Any) -> bool:
        async with self.ctx.uow_factory() as uow:
            return await self.is_enabled_in(uow, user.id)

    async def is_enabled_in(self, uow: AuthUoW, user_id: Any) -> bool:
        device = await uow.totp_devices.get_for_user(user_id)
        return bool(device and device.enabled)

    async def status(self, *, actor: Actor) -> dict[str, Any]:
        async with self.ctx.uow_factory() as uow:
            await self._require_user(uow, actor)
            device = await uow.totp_devices.get_for_user(actor.id)
            enabled = bool(device and device.enabled)
            return {
                "enabled": enabled,
                "pending_activation": bool(device and device.confirmed_at is not None and not device.enabled),
                "recovery_codes_remaining": await uow.recovery_codes.count_unused_for(actor.id) if enabled else 0,
            }

    # ---- enrolment ----------------------------------------------------------------
    async def enroll_start(self, *, actor: Actor) -> TOTPEnrollment:
        """Fresh secret + provisioning URI; does NOT enable. Refused while enabled (a hijacked
        session must not silently swap the secret - disable first)."""
        async with self.ctx.uow_factory() as uow:
            user = await self._require_user(uow, actor)
            if await self.is_enabled_in(uow, user.id):
                raise ConflictError("TOTP is already enabled. Disable it before re-enrolling.", code=C.MFA_ALREADY_ENABLED)
            secret = pyotp.random_base32()
            await uow.totp_devices.start_enrolment(user_id=user.id, secret=secret)
            await uow.commit()
        uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name=self.ctx.settings.mfa_totp_issuer)
        return TOTPEnrollment(secret=secret, otpauth_uri=uri)

    async def enroll_confirm(self, *, actor: Actor, code: str) -> list[str]:
        """Prove possession and mint recovery codes. Does NOT enable TOTP (see ``enroll_activate``)."""
        identifier = f"enroll:{actor.id}"
        raw_codes = [_generate_recovery_code() for _ in range(RECOVERY_CODE_COUNT)]
        hashes = [await amake_password(c, iterations=self.ctx.settings.password_hash_iterations) for c in raw_codes]
        async with self.ctx.uow_factory() as uow:
            user = await self._require_user(uow, actor)
            device = await uow.totp_devices.get_for_user(user.id)
            if device is None or device.enabled:
                raise ValidationError("No pending TOTP enrolment", code=C.MFA_NOT_PENDING)
            if await self.lockout.mfa.is_locked(identifier):
                raise self._invalid_code()
            step = _match_totp_step(device.secret, code, last_accepted_step=device.last_accepted_step, now=self.ctx.now())
            if step is None:
                await self.lockout.mfa.record_failure(identifier)
                raise self._invalid_code()
            await self.lockout.mfa.clear(identifier)
            await uow.totp_devices.confirm(device, step=step, now=self.ctx.now())
            await uow.recovery_codes.replace_for_user(user_id=user.id, code_hashes=hashes)
            await uow.commit()
        # No audit event: nothing is enabled yet (host records auth.mfa_enabled on activation).
        return raw_codes

    async def enroll_activate(self, *, actor: Actor) -> dict[str, Any]:
        async with self.ctx.uow_factory() as uow:
            user = await self._require_user(uow, actor)
            device = await uow.totp_devices.get_for_user(user.id)
            if device is None or device.confirmed_at is None or device.enabled:
                raise ValidationError("No TOTP enrolment is awaiting activation", code=C.MFA_NOT_PENDING)
            await uow.totp_devices.activate(device)
            await uow.commit()
        # AUDIT: host may record auth.mfa_enabled here
        return await self.status(actor=actor)

    # ---- disable / recovery codes -----------------------------------------------------
    async def disable(self, *, actor: Actor, password: str | None, code: str | None) -> None:
        async with self.ctx.uow_factory() as uow:
            user = await self._require_user(uow, actor)
            if not await self.is_enabled_in(uow, user.id):
                raise ValidationError("TOTP is not enabled", code=C.MFA_NOT_ENABLED)
            await self._require_reproof(uow, user, password=password, code=code)
            await uow.totp_devices.delete_for_user(user.id)
            await uow.recovery_codes.replace_for_user(user_id=user.id, code_hashes=[])
            await uow.commit()
        # AUDIT: host may record auth.mfa_disabled here

    async def regenerate_recovery_codes(self, *, actor: Actor, password: str | None = None, code: str | None = None) -> list[str]:
        raw_codes = [_generate_recovery_code() for _ in range(RECOVERY_CODE_COUNT)]
        hashes = [await amake_password(c, iterations=self.ctx.settings.password_hash_iterations) for c in raw_codes]
        async with self.ctx.uow_factory() as uow:
            user = await self._require_user(uow, actor)
            if not await self.is_enabled_in(uow, user.id):
                raise ValidationError("TOTP is not enabled", code=C.MFA_NOT_ENABLED)
            try:
                await self._require_reproof(uow, user, password=password, code=code)
            except ValidationError:
                await uow.commit()  # keep a possibly consumed step/recovery-code claim
                raise
            await uow.recovery_codes.replace_for_user(user_id=user.id, code_hashes=hashes)
            await uow.commit()
        return raw_codes

    # ---- verification (login step 2 + re-proof) ------------------------------------------
    async def verify_and_consume(self, uow: AuthUoW, user: Any, code: str) -> bool:
        """TOTP first, then unused recovery codes; single-use either way. Writes happen on ``uow``
        (the caller commits)."""
        code = (code or "").strip()
        if not code:
            return False
        device = await uow.totp_devices.get_for_user(user.id)
        if device is not None and device.enabled:
            step = _match_totp_step(device.secret, code, last_accepted_step=device.last_accepted_step, now=self.ctx.now())
            if step is not None:
                await uow.totp_devices.update_last_accepted_step(device, step=step)
                return True
        for candidate in await uow.recovery_codes.list_unused_for(user.id):
            if await acheck_password(code, candidate.code_hash):
                return await uow.recovery_codes.consume(candidate, self.ctx.now())
        return False

    # ---- helpers -----------------------------------------------------------------------
    async def _require_user(self, uow: AuthUoW, actor: Actor) -> Any:
        user = await uow.users.get_by_id(actor.id)
        if not user:
            raise NotFoundError("User not found")
        return user

    async def _require_reproof(self, uow: AuthUoW, user: Any, *, password: str | None, code: str | None) -> None:
        """Current password OR a valid TOTP/recovery code: the session alone is never enough."""
        proven = bool(password) and await acheck_password(password, user.password)
        if not proven and code:
            proven = await self.verify_and_consume(uow, user, code)
        if not proven:
            raise ValidationError("Current password or a valid code is required", code=C.REAUTH_REQUIRED)

    @staticmethod
    def _invalid_code() -> ValidationError:
        return ValidationError("Invalid code", code=C.INVALID_CODE)

    async def mfa_setup_required_for(self, user: Any) -> bool:
        """Advisory flag (``AUTH_MFA_REQUIRED_ROLES``); never blocks login."""
        required = set(self.ctx.settings.mfa_required_roles or ())
        if not required:
            return False
        if await self.is_enabled(user):
            return False
        return bool(required & set(getattr(user, "roles", None) or []))
