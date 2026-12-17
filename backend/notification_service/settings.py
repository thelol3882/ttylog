"""Settings for notification_service (`NOTIFICATIONS_*` env, plus the bare `VAPID_*` names).

Every Django `settings.NOTIFICATIONS_FOO` scalar keeps its name as an env var and becomes
`NotificationsSettings.foo`. Callable-shaped Django seams (`NOTIFICATIONS_PUBLISHER`,
`NOTIFICATIONS_ROLE_RESOLVER`, ...) cannot live in the environment: they are fields of
`runtime.NotificationHooks`, passed to `install(app, hooks=...)`.

`VAPID_PRIVATE_KEY` / `VAPID_PUBLIC_KEY` / `VAPID_SUBJECT` keep the bare Django setting names (the
`NOTIFICATIONS_`-prefixed spelling is accepted too and wins).
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from core.config import state_settings


def _csv(value: Any) -> Any:
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("["):
            import json

            return json.loads(text)
        return [p.strip() for p in text.split(",") if p.strip()]
    return value


def _vapid(name: str) -> AliasChoices:
    return AliasChoices(f"NOTIFICATIONS_{name}", name)


class NotificationsSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NOTIFICATIONS_",
        populate_by_name=True,
        extra="ignore",
        hide_input_in_errors=True,  # validation errors must not echo the VAPID private key
    )

    # The allowlist `ChannelRegistry.enabled_channels()` intersects against. Empty = nothing ENABLED
    # (the channels still ship, registered; they must be opted in by name: "email,web_push").
    channels: Annotated[tuple[str, ...], NoDecode] = ()
    # Quiet-hours fallback zone and a fresh preference row's `timezone` default.
    default_timezone: str = "UTC"
    # Fan-out chunk size (ids per enqueued job).
    fanout_chunk: int = 500
    # Transport-retry ceiling, read on every `next_delay_seconds` call.
    delivery_max_attempts: int = 5
    # Quiet-hours re-deferral cap (independent of the transport-retry attempt counter).
    deferral_max_hops: int = 3
    # TTL of the per-(channel, notification, address) idempotency guard.
    idempotency_ttl_seconds: int = 86400
    grouping_enabled: bool = True
    rate_limit_enabled: bool = True
    # Channel names the presence gate suppresses for an online recipient. Inert until a host sets this
    # AND `NotificationHooks.presence_reader`.
    presence_suppress_channels: Annotated[tuple[str, ...], NoDecode] = ()
    ledger_retention_days: int = 30
    ledger_deadletter_retention_days: int = 90
    ledger_prune_batch_size: int = 10000
    webpush_ttl_seconds: int = 43200
    webpush_timeout_seconds: int = 10
    # Extra push-service hosts accepted by the SSRF-hardened endpoint allowlist.
    webpush_extra_hosts: Annotated[tuple[str, ...], NoDecode] = ()
    # Label of the synthetic `in_app` settings-matrix column ({lang: text}; JSON in the env).
    in_app_label_i18n: dict[str, str] = Field(default_factory=lambda: {"en": "In-app"})
    # Queue name handed to the Enqueuer for every job this package enqueues ("" = the runner's default).
    # `NOTIFICATIONS_CELERY_QUEUE` is accepted as the Django-era alias.
    queue: str = Field("", validation_alias=AliasChoices("NOTIFICATIONS_QUEUE", "NOTIFICATIONS_CELERY_QUEUE"))
    # Valid web-push scope names. Element 0 MUST equal the web package's DEFAULT_PUSH_SCOPE ("default").
    web_push_scopes: Annotated[tuple[str, ...], NoDecode] = ("default",)
    # DRF DEFAULT_THROTTLE_RATES entries for the `notification_action` / `notification_subscribe` scopes.
    action_rate: str = Field("60/min", validation_alias=AliasChoices("NOTIFICATIONS_ACTION_RATE", "NOTIFICATIONS_THROTTLE_ACTION"))
    subscribe_rate: str = Field("10/min", validation_alias=AliasChoices("NOTIFICATIONS_SUBSCRIBE_RATE", "NOTIFICATIONS_THROTTLE_SUBSCRIBE"))

    # Default email-address source (Django: the user model's EMAIL_FIELD): a users table in the same
    # database. Empty = no default; supply `NotificationHooks.email_address_resolver` instead.
    user_table: str = ""
    user_pk_column: str = "id"
    user_email_column: str = "email"

    # VAPID (RFC 8292). Private key: unpadded base64url PKCS#8 DER; public key: unpadded base64url of the
    # 65-byte uncompressed point (`python -m notification_service.cli generate-vapid-keys`).
    vapid_private_key: SecretStr = Field(SecretStr(""), validation_alias=_vapid("VAPID_PRIVATE_KEY"))
    vapid_public_key: str = Field("", validation_alias=_vapid("VAPID_PUBLIC_KEY"))
    vapid_subject: str = Field("", validation_alias=_vapid("VAPID_SUBJECT"))

    @field_validator("channels", "presence_suppress_channels", "webpush_extra_hosts", "web_push_scopes", mode="before")
    @classmethod
    def _tuple(cls, v: Any) -> Any:
        v = _csv(v)
        return tuple(v) if isinstance(v, (list, set, frozenset)) else v

    @field_validator("default_timezone", mode="after")
    @classmethod
    def _tz(cls, v: str) -> str:
        return v or "UTC"

    @field_validator("queue", mode="before")
    @classmethod
    def _queue(cls, v: Any) -> Any:
        return v or ""

    @field_validator("web_push_scopes", mode="after")
    @classmethod
    def _scopes(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        return v or ("default",)


get_notifications_settings = state_settings(NotificationsSettings, "notifications_settings")
