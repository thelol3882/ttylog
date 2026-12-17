"""``AuthSettings`` - every Django setting of ``auth_service`` as a pydantic-settings field.

Env names keep the Django setting names where the Django side had them (``AUTH_LOCKOUT``,
``OTP_LOCKOUT``, ``MFA_LOCKOUT``, ``MFA_TOTP_ISSUER``, ``WEBAUTHN_*``, ``GOOGLE_OAUTH_CLIENT_IDS``,
``APPLE_OAUTH_CLIENT_IDS``, ``GEOIP_PATH``, ``WS_TICKET_TTL_SECONDS``, ``AUTH_ABSOLUTE_SESSION_LIFETIME``,
``AUTH_MFA_REQUIRED_ROLES``, ``AUTH_NEW_DEVICE_ALERT``); the SimpleJWT block became ``AUTH_JWT_*``.
Python-callable hooks (``AUTH_OTP_SENDER`` ...) are not settings any more: see ``AuthHooks``.
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Annotated, Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from core.config import state_settings

from auth_service.constants import DEFAULT_THROTTLE_RATES, RESERVED_ROLE_SUPERUSER, ROLES


def _csv_or_json(value: Any) -> Any:
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if text[0] in "[{":
            return json.loads(text)
        return [p.strip() for p in text.split(",") if p.strip()]
    return value


class LockoutConfig(BaseModel):
    """Same keys as Django's ``AUTH_LOCKOUT`` / ``OTP_LOCKOUT`` / ``MFA_LOCKOUT`` dicts."""

    model_config = ConfigDict(populate_by_name=True)

    max_failed_attempts: int = Field(5, alias="MAX_FAILED_ATTEMPTS")
    lockout_duration_minutes: int = Field(30, alias="LOCKOUT_DURATION_MINUTES")
    attempt_window_minutes: int = Field(30, alias="ATTEMPT_WINDOW_MINUTES")


class NewDeviceAlertConfig(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    max_per_window: int = Field(3, alias="MAX_PER_WINDOW")
    window_minutes: int = Field(60, alias="WINDOW_MINUTES")


def _alias(name: str) -> AliasChoices:
    """Accept the bare Django name (``OTP_LOCKOUT``), the ``AUTH_``-prefixed one and the field name."""
    return AliasChoices(name, f"AUTH_{name}")


class AuthSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AUTH_",
        extra="ignore",
        populate_by_name=True,
        hide_input_in_errors=True,
    )

    # ---- JWT (SimpleJWT's SIMPLE_JWT block) -------------------------------------------
    # Signing key. Falls back to ``CORE_SECRET_KEY`` when unset; with neither, signing raises
    # ``AuthConfigError`` (never an insecure default).
    jwt_secret: SecretStr | None = None
    jwt_algorithm: str = "HS256"
    jwt_issuer: str | None = None
    jwt_audience: str | None = None
    access_token_lifetime: timedelta = timedelta(minutes=15)  # AUTH_ACCESS_TOKEN_LIFETIME=900 (seconds) or PT15M
    refresh_token_lifetime: timedelta = timedelta(days=7)
    # Hard cap on the whole rotation chain (Session.absolute_expiry), set once at login.
    absolute_session_lifetime: timedelta = timedelta(days=30)

    # Django-migration window: accept ONE rotation of a validly-signed refresh token that has no
    # ledger row (issued before the ledger existed); a consumed row is written in the same
    # transaction. Default OFF: a rowless token is otherwise rejected (it would be an unrevocable chain).
    legacy_refresh_accept: bool = False

    # ---- passwords --------------------------------------------------------------------
    # PBKDF2-SHA256 iterations for NEW hashes (Django 5.1 default). Existing hashes verify with
    # the iteration count embedded in them. Lower it ONLY in tests.
    password_hash_iterations: int = 1_000_000

    # ---- roles ------------------------------------------------------------------------
    roles: Annotated[tuple[str, ...], NoDecode] = ROLES

    # ---- lockouts ---------------------------------------------------------------------
    lockout: LockoutConfig = Field(default_factory=lambda: LockoutConfig())
    otp_lockout: LockoutConfig = Field(
        default_factory=lambda: LockoutConfig(
            MAX_FAILED_ATTEMPTS=5, LOCKOUT_DURATION_MINUTES=15, ATTEMPT_WINDOW_MINUTES=15
        ),
        validation_alias=_alias("OTP_LOCKOUT"),
    )
    mfa_lockout: LockoutConfig = Field(
        default_factory=lambda: LockoutConfig(
            MAX_FAILED_ATTEMPTS=5, LOCKOUT_DURATION_MINUTES=15, ATTEMPT_WINDOW_MINUTES=15
        ),
        validation_alias=_alias("MFA_LOCKOUT"),
    )

    # ---- throttling (DRF DEFAULT_THROTTLE_RATES) ----------------------------------------
    throttle_rates: dict[str, str] = Field(default_factory=lambda: dict(DEFAULT_THROTTLE_RATES))

    # ---- TOTP / MFA -------------------------------------------------------------------
    mfa_totp_issuer: str = Field("App", validation_alias=_alias("MFA_TOTP_ISSUER"))
    # Advisory only: ``mfa_setup_required`` in token responses. Never blocks login.
    mfa_required_roles: Annotated[tuple[str, ...], NoDecode] = ()

    # ---- WebAuthn ---------------------------------------------------------------------
    webauthn_rp_id: str = Field("localhost", validation_alias=_alias("WEBAUTHN_RP_ID"))
    webauthn_rp_name: str = Field("App", validation_alias=_alias("WEBAUTHN_RP_NAME"))
    webauthn_origins: Annotated[tuple[str, ...], NoDecode] = Field(
        ("http://localhost:3000",), validation_alias=_alias("WEBAUTHN_ORIGINS")
    )
    webauthn_challenge_ttl_seconds: int = Field(300, validation_alias=_alias("WEBAUTHN_CHALLENGE_TTL_SECONDS"))

    # ---- social -----------------------------------------------------------------------
    google_oauth_client_ids: Annotated[tuple[str, ...], NoDecode] = Field(
        (), validation_alias=_alias("GOOGLE_OAUTH_CLIENT_IDS")
    )
    apple_oauth_client_ids: Annotated[tuple[str, ...], NoDecode] = Field(
        (), validation_alias=_alias("APPLE_OAUTH_CLIENT_IDS")
    )

    # ---- new-device alert / impossible travel ---------------------------------------------
    new_device_alert: NewDeviceAlertConfig = Field(default_factory=lambda: NewDeviceAlertConfig())
    geoip_path: str = Field("", validation_alias=_alias("GEOIP_PATH"))

    # ---- WebSocket tickets --------------------------------------------------------------
    ws_ticket_ttl_seconds: int = Field(15, validation_alias=_alias("WS_TICKET_TTL_SECONDS"))
    # Also accept a short-lived ACCESS token in ``?token=`` on WebSocket routes. Off by default
    # (tokens in URLs get logged); prefer ``?ticket=``.
    ws_allow_query_token: bool = False

    @field_validator(
        "roles",
        "mfa_required_roles",
        "webauthn_origins",
        "google_oauth_client_ids",
        "apple_oauth_client_ids",
        mode="before",
    )
    @classmethod
    def _tuples(cls, v: Any) -> Any:
        v = _csv_or_json(v)
        return tuple(v) if isinstance(v, (list, set, frozenset)) else v

    @field_validator("roles", "mfa_required_roles", mode="after")
    @classmethod
    def _no_reserved(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        if RESERVED_ROLE_SUPERUSER in v:
            raise ValueError(f"'{RESERVED_ROLE_SUPERUSER}' is a reserved role (set via is_superuser only)")
        return v

    @field_validator("jwt_algorithm")
    @classmethod
    def _hmac_only(cls, v: str) -> str:
        if v not in ("HS256", "HS384", "HS512"):
            raise ValueError("AUTH_JWT_ALGORITHM must be one of HS256, HS384, HS512")
        return v

    @field_validator("access_token_lifetime", "refresh_token_lifetime", "absolute_session_lifetime", mode="before")
    @classmethod
    def _seconds(cls, v: Any) -> Any:
        """Env gives strings: ``"900"`` means seconds (ISO 8601 ``PT15M`` also works)."""
        if isinstance(v, str) and v.strip().replace(".", "", 1).isdigit():
            return timedelta(seconds=float(v))
        return v

    @field_validator("throttle_rates", mode="before")
    @classmethod
    def _rates(cls, v: Any) -> Any:
        """Env gives a partial JSON dict; unspecified scopes keep their default."""
        if isinstance(v, str):
            v = json.loads(v) if v.strip() else {}
        if isinstance(v, dict):
            return {**DEFAULT_THROTTLE_RATES, **v}
        return v

    @field_validator("lockout", "otp_lockout", "mfa_lockout", "new_device_alert", mode="before")
    @classmethod
    def _json_dicts(cls, v: Any) -> Any:
        return json.loads(v) if isinstance(v, str) and v.strip() else v


get_auth_settings = state_settings(AuthSettings, "auth_settings")
