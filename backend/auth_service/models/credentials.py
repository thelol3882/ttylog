"""Credential-ish tables: reset codes, OTP, setup tokens, social, TOTP, recovery codes, MFA login
tokens, passkeys; plus the two forensic logs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from core.crypto import EncryptedText
from core.db import JSONType
from core.models import BaseModel, UTCDateTime

from auth_service.models.types import IPAddress


class PasswordResetCode(BaseModel):
    """One-time 6-digit code for the password-reset flow (stored hashed)."""

    __tablename__ = "auth_password_reset_codes"
    __table_args__ = (Index("ix_auth_password_reset_codes_user_id_used_at", "user_id", "used_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("auth_users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(255))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0)


class LoginAttempt(BaseModel):
    """Forensic log of every login attempt - success and failure (brute-force defence lives in
    the cache, see ``services/lockout.py``)."""

    __tablename__ = "auth_login_attempts"
    __table_args__ = (
        Index("ix_auth_login_attempts_email_success", "email", "success"),
        Index("ix_auth_login_attempts_user_id_created_at", "user_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("auth_users.id", ondelete="SET NULL"), default=None)
    email: Mapped[str] = mapped_column(String(254), index=True)
    ip_address: Mapped[str | None] = mapped_column(IPAddress, default=None)
    user_agent: Mapped[str] = mapped_column(String(512), default="")
    success: Mapped[bool] = mapped_column(Boolean, index=True)
    failure_reason: Mapped[str] = mapped_column(String(64), default="")


class OTPCode(BaseModel):
    """One-time code for email/phone verification or phone login. Only the hash is stored."""

    __tablename__ = "auth_otp_codes"
    __table_args__ = (Index("ix_auth_otp_codes_destination_channel_verified_at", "destination", "channel", "verified_at"),)

    destination: Mapped[str] = mapped_column(String(128), index=True)
    channel: Mapped[str] = mapped_column(String(16))
    code_hash: Mapped[str] = mapped_column(String(255))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0)


class OTPVerifyAttempt(BaseModel):
    """Per-destination OTP verify log."""

    __tablename__ = "auth_otp_verify_attempts"
    __table_args__ = (Index("ix_auth_otp_verify_attempts_destination_created_at", "destination", "created_at"),)

    destination: Mapped[str] = mapped_column(String(128), index=True)
    ip_address: Mapped[str | None] = mapped_column(IPAddress, default=None)
    success: Mapped[bool] = mapped_column(Boolean, index=True)


class PasswordSetupToken(BaseModel):
    """One-time magic-link token for staff-initiated password setup (only the SHA-256 is stored)."""

    __tablename__ = "auth_password_setup_tokens"
    __table_args__ = (Index("ix_auth_password_setup_tokens_user_id_used_at", "user_id", "used_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("auth_users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    issued_by: Mapped[uuid.UUID | None] = mapped_column(default=None)


class SocialAccount(BaseModel):
    """Linked social account; one row per ``(provider, uid)``. ``extra_data`` is never exposed."""

    __tablename__ = "auth_social_accounts"
    __table_args__ = (
        UniqueConstraint("provider", "uid", name="auth_social_unique_provider_uid"),
        Index("ix_auth_social_accounts_provider_uid", "provider", "uid"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("auth_users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(64))
    uid: Mapped[str] = mapped_column(String(255))
    email: Mapped[str] = mapped_column(String(254), default="")
    extra_data: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)


class TOTPDevice(BaseModel):
    """A user's TOTP secret - one per user, confirm-before-enable. ``secret`` is a base32 string
    encrypted at rest (``EncryptedText(purpose="totp")``). ``last_accepted_step`` is the replay
    guard."""

    __tablename__ = "auth_totp_devices"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("auth_users.id", ondelete="CASCADE"), unique=True)
    secret: Mapped[str] = mapped_column(EncryptedText(purpose="totp"))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    last_accepted_step: Mapped[int | None] = mapped_column(BigInteger, default=None)


class RecoveryCode(BaseModel):
    """One-time TOTP recovery code (hashed, single-use)."""

    __tablename__ = "auth_recovery_codes"
    __table_args__ = (Index("ix_auth_recovery_codes_user_id_used_at", "user_id", "used_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("auth_users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(255))
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)


class MFALoginToken(BaseModel):
    """Pending-login token between the two TOTP login steps: raw value ``"<id>.<secret>"``; the
    secret half is stored hashed; single-use via a conditional UPDATE."""

    __tablename__ = "auth_mfa_login_tokens"
    __table_args__ = (Index("ix_auth_mfa_login_tokens_user_id_consumed_at", "user_id", "consumed_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("auth_users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(255))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    consumed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)


class Passkey(BaseModel):
    """A WebAuthn credential. ``public_key`` is NOT a secret (plain TEXT)."""

    __tablename__ = "auth_passkeys"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("auth_users.id", ondelete="CASCADE"), index=True)
    credential_id: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    public_key: Mapped[str] = mapped_column(Text)
    sign_count: Mapped[int] = mapped_column(BigInteger, default=0)
    transports: Mapped[list[str]] = mapped_column(JSONType, default=list)
    aaguid: Mapped[str] = mapped_column(String(64), default="")
    backup_eligible: Mapped[bool] = mapped_column(Boolean, default=False)
    backup_state: Mapped[bool] = mapped_column(Boolean, default=False)
    name: Mapped[str] = mapped_column(String(100), default="")
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
