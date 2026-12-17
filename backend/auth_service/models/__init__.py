"""ORM models (all on ``core.db.Base.metadata``). Importing this module registers every table."""

from auth_service.models.credentials import (
    LoginAttempt,
    MFALoginToken,
    OTPCode,
    OTPVerifyAttempt,
    Passkey,
    PasswordResetCode,
    PasswordSetupToken,
    RecoveryCode,
    SocialAccount,
    TOTPDevice,
)
from auth_service.models.session import RefreshTokenRecord, Session
from auth_service.models.user import AuthUserMixin, User

__all__ = [
    "AuthUserMixin",
    "LoginAttempt",
    "MFALoginToken",
    "OTPCode",
    "OTPVerifyAttempt",
    "Passkey",
    "PasswordResetCode",
    "PasswordSetupToken",
    "RecoveryCode",
    "RefreshTokenRecord",
    "Session",
    "SocialAccount",
    "TOTPDevice",
    "User",
]
