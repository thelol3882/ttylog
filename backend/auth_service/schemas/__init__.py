"""Pydantic inputs / outputs. Field names, nullability and validation messages mirror the DRF
serializers (``trim_whitespace=False`` on passwords, DRF wording via core's handler)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints, ValidationInfo, field_validator, model_validator

from core.schemas import BaseOutput, BaseSchema, BaseUpdate
from core.validators import validate_e164
from core.errors import ValidationError as CoreValidationError

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _check_email(value: str) -> str:
    if not _EMAIL_RE.match(value) or len(value) > 254:
        raise ValueError("Enter a valid email address.")
    return value


#: DRF ``EmailField`` (whitespace trimmed, format-checked; case is preserved - services lower-case)
Email = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1), AfterValidator(_check_email)]
#: DRF ``CharField`` default: trimmed, not blank
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
#: ``trim_whitespace=False`` (a leading/trailing space is part of the password)
Password = Annotated[str, StringConstraints(min_length=1)]
NewPassword = Annotated[str, StringConstraints(min_length=8)]


# ---- outputs -------------------------------------------------------------------------------
class UserOut(BaseOutput):
    email: str
    full_name: str
    phone: str | None
    roles: list[str]
    email_verified: bool
    is_active: bool
    must_change_password: bool


class SessionOut(BaseOutput):
    device_type: str
    browser: str
    browser_version: str
    os: str
    os_version: str
    ip_address: str | None
    last_activity: datetime
    expires_at: datetime
    is_active: bool


class TokenPairOut(BaseSchema):
    access: str
    refresh: str
    expires_in: int
    refresh_expires_in: int
    user: UserOut
    session: SessionOut
    mfa_setup_required: bool


class MFAChallengeOut(BaseModel):
    mfa_required: bool = True
    mfa_token: str


class MessageOut(BaseModel):
    message: str


class WsTicketOut(BaseModel):
    ticket: str
    ttl_seconds: int


class SocialProviderOut(BaseModel):
    id: str
    display_name: str


class PasskeyOut(BaseOutput):
    name: str
    transports: list[str]
    aaguid: str
    backup_eligible: bool
    backup_state: bool
    last_used_at: datetime | None


class RecoveryCodesOut(BaseModel):
    recovery_codes: list[str]


class TOTPEnrollStartOut(BaseModel):
    secret: str
    otpauth_uri: str


class PasswordSetupTokenOut(BaseModel):
    token: str
    expires_at: datetime


# ---- inputs ---------------------------------------------------------------------------------
class LoginIn(BaseSchema):
    email: Email
    password: Password


class LogoutIn(BaseSchema):
    refresh: str = ""


class RefreshIn(BaseSchema):
    refresh: Text


class PhoneLoginIn(BaseSchema):
    phone: Annotated[str, StringConstraints(min_length=8, max_length=32)]
    password: Password


class EmailOTPRequestIn(BaseSchema):
    email: Email


class PhoneOTPRequestIn(BaseSchema):
    phone: Annotated[str, StringConstraints(min_length=8, max_length=32)]


class EmailOTPVerifyIn(BaseSchema):
    email: Email
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=12)]


class PhoneOTPVerifyIn(BaseSchema):
    phone: Annotated[str, StringConstraints(min_length=8, max_length=32)]
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=12)]


class PasswordResetRequestIn(BaseSchema):
    email: Email


class PasswordResetVerifyIn(BaseSchema):
    email: Email
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=12)]
    new_password: NewPassword


class PasswordChangeIn(BaseSchema):
    old_password: Password
    new_password: NewPassword
    new_password_confirm: Password

    @field_validator("new_password")
    @classmethod
    def _differs(cls, v: str, info: ValidationInfo) -> str:
        if "old_password" in info.data and v == info.data["old_password"]:
            raise ValueError("New password must differ from the old one")
        return v

    @field_validator("new_password_confirm")
    @classmethod
    def _matches(cls, v: str, info: ValidationInfo) -> str:
        if "new_password" in info.data and v != info.data["new_password"]:
            raise ValueError("Passwords do not match")
        return v


class GeneratePasswordSetupTokenIn(BaseSchema):
    user_id: UUID


class CompletePasswordSetupIn(BaseSchema):
    token: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=128)]
    new_password: NewPassword
    new_password_confirm: Password

    @field_validator("new_password_confirm")
    @classmethod
    def _matches(cls, v: str, info: ValidationInfo) -> str:
        if "new_password" in info.data and v != info.data["new_password"]:
            raise ValueError("Passwords do not match")
        return v


class UserUpdateIn(BaseUpdate):
    """PATCH /me/ - only fields the caller may change; read with ``exclude_unset``."""

    full_name: Annotated[str, StringConstraints(max_length=255)] = ""
    phone: Annotated[str, StringConstraints(max_length=32)] = ""

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        try:
            return validate_e164(v, allow_blank=True)
        except CoreValidationError as exc:
            raise ValueError(exc.message) from None


class SocialLoginIn(BaseSchema):
    credential: Text


class MFALoginVerifyIn(BaseSchema):
    mfa_token: Text
    code: Text


class TOTPEnrollConfirmIn(BaseSchema):
    code: Text


class ReproofIn(BaseSchema):
    password: str = ""
    code: str = ""

    @model_validator(mode="after")
    def _either(self) -> "ReproofIn":
        if not self.password and not self.code:
            raise ValueError("Either the current password or a valid code is required")
        return self


class PasskeyRegistrationVerifyIn(BaseSchema):
    credential: dict[str, Any]
    name: Annotated[str, StringConstraints(max_length=100)] = ""


class PasskeyAuthenticationVerifyIn(BaseSchema):
    credential: dict[str, Any]


class PasskeyRenameIn(BaseUpdate):
    name: Annotated[str, StringConstraints(min_length=1, max_length=100)]


__all__ = [n for n in dir() if n[0].isupper() and n not in ("Annotated", "Any", "BaseModel", "BaseOutput", "BaseSchema", "BaseUpdate", "ConfigDict", "Field")]
