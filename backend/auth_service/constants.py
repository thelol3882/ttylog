"""Auth constants - roles, OTP/MFA config, event/audit identifiers (import-light: no ORM, no FastAPI)."""

from __future__ import annotations

ROLE_CUSTOMER = "customer"
ROLE_MANAGER = "manager"
ROLE_ADMIN = "admin"

# Default role set; override with ``AUTH_ROLES`` (comma list / JSON) in AuthSettings.
ROLES: tuple[str, ...] = (ROLE_CUSTOMER, ROLE_MANAGER, ROLE_ADMIN)

#: Reserved role: rbac's superuser bypass is keyed on it. It is ONLY ever added to an Actor by the
#: resolver when ``user.is_superuser`` is true; it can never be granted through ``roles``.
RESERVED_ROLE_SUPERUSER = "superuser"

ROLE_HIERARCHY: dict[str, int] = {ROLE_CUSTOMER: 1, ROLE_MANAGER: 2, ROLE_ADMIN: 3}

PASSWORD_RESET_CODE_TTL_MINUTES = 15
PASSWORD_RESET_MAX_ATTEMPTS = 5
PASSWORD_RESET_CODE_LENGTH = 6

# --- security-alert reasons (hook payload ``reason``) -----------------------------------
SECURITY_ALERT_REASON_NEW_DEVICE = "new_device"
SECURITY_ALERT_REASON_IMPOSSIBLE_TRAVEL = "impossible_travel"

# --- OTP --------------------------------------------------------------------------------
OTP_CODE_LENGTH = 6
OTP_CODE_TTL_MINUTES = 10
OTP_MAX_VERIFY_ATTEMPTS = 5

OTP_CHANNEL_EMAIL = "email"
OTP_CHANNEL_PHONE = "phone"
OTP_CHANNELS: tuple[str, ...] = (OTP_CHANNEL_EMAIL, OTP_CHANNEL_PHONE)

# --- password setup magic link ----------------------------------------------------------
PASSWORD_SETUP_TOKEN_TTL_HOURS = 24
PASSWORD_SETUP_TOKEN_BYTES = 32

# --- TOTP -------------------------------------------------------------------------------
TOTP_CODE_LENGTH = 6
RECOVERY_CODE_COUNT = 10
RECOVERY_CODE_GROUP_LENGTH = 4  # two groups -> "XXXX-XXXX"
# No ambiguous glyphs (0/O, 1/I/L).
RECOVERY_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
MFA_LOGIN_TOKEN_TTL_MINUTES = 5

# --- audit action identifiers (hosts may record these; the package has no audit dependency) -
AUDIT_TARGET_STAFF_USER = "staff_user"
AUDIT_TARGET_AUTH_SESSION = "auth_session"
AUDIT_TARGET_USER = "user"

ACTION_STAFF_USER_CREATED = "staff.user_created"
ACTION_STAFF_ROLES_UPDATED = "staff.roles_updated"
ACTION_STAFF_USER_DEACTIVATED = "staff.user_deactivated"
ACTION_STAFF_USER_ACTIVATED = "staff.user_activated"

ACTION_AUTH_LOGIN = "auth.login"
ACTION_AUTH_LOGIN_FAILED = "auth.login_failed"
ACTION_AUTH_LOGOUT = "auth.logout"
ACTION_AUTH_PASSWORD_CHANGED = "auth.password_changed"
ACTION_AUTH_PASSWORD_RESET = "auth.password_reset"
ACTION_AUTH_MFA_ENABLED = "auth.mfa_enabled"
ACTION_AUTH_MFA_DISABLED = "auth.mfa_disabled"
ACTION_AUTH_MFA_RECOVERY_CODES_REGENERATED = "auth.mfa_recovery_codes_regenerated"
ACTION_AUTH_MFA_CHALLENGE_ISSUED = "auth.mfa_challenge_issued"
ACTION_AUTH_IMPOSSIBLE_TRAVEL_DETECTED = "auth.impossible_travel_detected"
ACTION_AUTH_PASSKEY_REGISTERED = "auth.passkey_registered"
ACTION_AUTH_PASSKEY_RENAMED = "auth.passkey_renamed"
ACTION_AUTH_PASSKEY_DELETED = "auth.passkey_deleted"

ACTION_USER_UPDATED = "user.updated"
ACTION_USER_PASSWORD_RESET_ADMIN = "user.password_reset_admin"

# --- refresh token ledger statuses -------------------------------------------------------
REFRESH_RECORD_STATUS_ACTIVE = "active"
REFRESH_RECORD_STATUS_CONSUMED = "consumed"
REFRESH_RECORD_STATUS_REVOKED = "revoked"
REFRESH_RECORD_STATUSES: tuple[str, ...] = (
    REFRESH_RECORD_STATUS_ACTIVE,
    REFRESH_RECORD_STATUS_CONSUMED,
    REFRESH_RECORD_STATUS_REVOKED,
)

# --- throttle scopes (DRF DEFAULT_THROTTLE_RATES keys) -------------------------------------
DEFAULT_THROTTLE_RATES: dict[str, str] = {
    "login": "10/min",
    "token_refresh": "30/min",
    "logout": "30/min",
    "otp_request": "5/min",
    "otp_verify": "10/min",
    "password_reset_request": "5/min",
    "password_setup": "20/min",
    "social_login": "10/min",
    "ws_ticket": "30/min",
    "mfa_verify": "10/min",
    "mfa_manage": "30/min",
    "passkey_auth": "10/min",
    "passkey_manage": "30/min",
}
