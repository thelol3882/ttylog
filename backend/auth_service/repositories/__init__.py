"""Repositories: Protocols (``protocols``) + SQLAlchemy adapters (``sql``)."""

from auth_service.repositories import protocols
from auth_service.repositories.sql import (
    SqlLoginAttemptRepository,
    SqlMFALoginTokenRepository,
    SqlOTPCodeRepository,
    SqlOTPVerifyAttemptRepository,
    SqlPasskeyRepository,
    SqlPasswordResetCodeRepository,
    SqlPasswordSetupTokenRepository,
    SqlRecoveryCodeRepository,
    SqlRefreshTokenRecordRepository,
    SqlSessionRepository,
    SqlSocialAccountRepository,
    SqlTOTPDeviceRepository,
    SqlUserRepository,
)

__all__ = [
    "SqlLoginAttemptRepository",
    "SqlMFALoginTokenRepository",
    "SqlOTPCodeRepository",
    "SqlOTPVerifyAttemptRepository",
    "SqlPasskeyRepository",
    "SqlPasswordResetCodeRepository",
    "SqlPasswordSetupTokenRepository",
    "SqlRecoveryCodeRepository",
    "SqlRefreshTokenRecordRepository",
    "SqlSessionRepository",
    "SqlSocialAccountRepository",
    "SqlTOTPDeviceRepository",
    "SqlUserRepository",
    "protocols",
]
