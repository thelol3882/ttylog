"""Auth-specific error codes (wire contract: copied from the Django side) and error types.

Codes already owned by core (``not_found``, ``conflict``, ``validation_error`` ...) are NOT
re-declared; services raise ``core.errors`` types and pass the Django ``code`` string.
"""

from __future__ import annotations

from enum import StrEnum

from core.errors import AppError


class AuthErrorCode(StrEnum):
    INVALID_CREDENTIALS = "invalid_credentials"
    ACCOUNT_LOCKED = "account_locked"
    ACCOUNT_DISABLED = "account_disabled"
    INVALID_MFA = "invalid_mfa"
    INVALID_CURRENT_PASSWORD = "invalid_current_password"
    PASSWORD_TOO_WEAK = "password_too_weak"
    TOKEN_NOT_VALID = "token_not_valid"
    AUTHENTICATION_FAILED = "authentication_failed"
    # OTP / phone
    INVALID_PHONE = "invalid_phone"
    INVALID_EMAIL = "invalid_email"
    INVALID_OTP = "invalid_otp"
    # password reset / setup
    INVALID_RESET_CODE = "invalid_reset_code"
    RESET_CODE_EXPIRED = "reset_code_expired"
    RESET_CODE_EXHAUSTED = "reset_code_exhausted"
    INVALID_SETUP_TOKEN = "invalid_setup_token"
    # TOTP
    MFA_ALREADY_ENABLED = "mfa_already_enabled"
    MFA_NOT_PENDING = "mfa_not_pending"
    MFA_NOT_ENABLED = "mfa_not_enabled"
    INVALID_CODE = "invalid_code"
    REAUTH_REQUIRED = "reauth_required"
    # passkeys
    PASSKEY_ALREADY_REGISTERED = "passkey_already_registered"
    PASSKEY_LAST_CREDENTIAL = "passkey_last_credential"
    PASSKEY_CLONE_DETECTED = "passkey_clone_detected"
    INVALID_PASSKEY = "invalid_passkey"
    INVALID_PASSKEY_REGISTRATION = "invalid_passkey_registration"
    # social
    UNKNOWN_PROVIDER = "unknown_provider"
    PROVIDER_NOT_CONFIGURED = "provider_not_configured"
    INVALID_SOCIAL_TOKEN = "invalid_social_token"
    # staff / users
    INVALID_ROLES = "invalid_roles"
    INVALID_ROLE = "invalid_role"
    EMAIL_TAKEN = "email_taken"
    SELF_ROLE_MODIFICATION_FORBIDDEN = "self_role_modification_forbidden"
    LAST_ADMIN_DEMOTION_FORBIDDEN = "last_admin_demotion_forbidden"
    SELF_DEACTIVATION_FORBIDDEN = "self_deactivation_forbidden"
    LAST_ADMIN_DEACTIVATION_FORBIDDEN = "last_admin_deactivation_forbidden"
    ALREADY_INACTIVE = "already_inactive"
    ALREADY_ACTIVE = "already_active"


C = AuthErrorCode


class AuthConfigError(RuntimeError):
    """Misconfiguration (e.g. no JWT signing key) - a 500, never a client error."""


class TokenInvalidError(AppError):
    """401 ``token_not_valid`` (simplejwt's InvalidToken)."""

    default_code = C.TOKEN_NOT_VALID
    default_message = "Token is invalid or expired"
    default_status = 401
