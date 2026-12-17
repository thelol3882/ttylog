"""Unit of Work for the auth domain (one per service method)."""

from __future__ import annotations

from typing import Protocol, Self

from sqlalchemy.ext.asyncio import AsyncSession

from core.uow import SqlUnitOfWork

from auth_service.repositories import protocols as p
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


class AuthUoW(Protocol):
    users: p.UserRepository
    sessions: p.SessionRepository
    refresh_records: p.RefreshTokenRecordRepository
    password_resets: p.PasswordResetCodeRepository
    otps: p.OTPCodeRepository
    otp_attempts: p.OTPVerifyAttemptRepository
    login_attempts: p.LoginAttemptRepository
    setup_tokens: p.PasswordSetupTokenRepository
    social: p.SocialAccountRepository
    totp_devices: p.TOTPDeviceRepository
    recovery_codes: p.RecoveryCodeRepository
    mfa_tokens: p.MFALoginTokenRepository
    passkeys: p.PasskeyRepository

    async def __aenter__(self) -> Self: ...
    async def __aexit__(self, *exc: object) -> None: ...
    async def commit(self) -> None: ...


class SqlAuthUoW(SqlUnitOfWork):
    def _init_repositories(self, session: AsyncSession) -> None:
        self.users = SqlUserRepository(session)
        self.sessions = SqlSessionRepository(session)
        self.refresh_records = SqlRefreshTokenRecordRepository(session)
        self.password_resets = SqlPasswordResetCodeRepository(session)
        self.otps = SqlOTPCodeRepository(session)
        self.otp_attempts = SqlOTPVerifyAttemptRepository(session)
        self.login_attempts = SqlLoginAttemptRepository(session)
        self.setup_tokens = SqlPasswordSetupTokenRepository(session)
        self.social = SqlSocialAccountRepository(session)
        self.totp_devices = SqlTOTPDeviceRepository(session)
        self.recovery_codes = SqlRecoveryCodeRepository(session)
        self.mfa_tokens = SqlMFALoginTokenRepository(session)
        self.passkeys = SqlPasskeyRepository(session)
