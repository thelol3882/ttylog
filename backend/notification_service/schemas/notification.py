"""Pydantic inputs/outputs. Field names, types and defaults are the Django serializers', literally."""

from __future__ import annotations

from datetime import datetime, time
from typing import Annotated, Any
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import available_timezones

from pydantic import StringConstraints, field_validator

from core.schemas import BaseOutput, BaseSchema, BaseUpdate

# DRF CharField: trims whitespace and rejects blank unless allow_blank.
_Str = Annotated[str, StringConstraints(strip_whitespace=True)]


def _bounded(max_length: int, *, blank: bool = False) -> Any:
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=0 if blank else 1, max_length=max_length)]


class NotificationOut(BaseOutput):
    type: str
    title: str
    body: str
    data: dict[str, Any]
    is_read: bool
    read_at: datetime | None
    target_type: str | None
    target_id: UUID | None
    # `group_key` deliberately stays OFF the wire (an internal composition detail). `group_count` is the one
    # grouping field the bell needs to render "3 new messages" instead of three rows.
    group_count: int


class MessageOut(BaseSchema):
    message: str


# -- preferences ----------------------------------------------------------------------


class ChannelColumnOut(BaseSchema):
    """One column of the settings matrix - a real Channel or the synthetic `in_app` entry."""

    name: str
    label: str
    user_configurable: bool
    quiet_hours_exempt: bool
    default_on_types: list[str]
    locked_for_types: list[str]
    matrix_column: bool
    master_switch: bool


class NotificationTypeRowOut(BaseSchema):
    """One row of the settings matrix - a type visible to the actor, with its registry `group`."""

    type: str
    label: str
    group: str


class PreferenceMetadataOut(BaseSchema):
    channels: list[ChannelColumnOut]
    types: list[NotificationTypeRowOut]


class EffectivePreferencesOut(BaseSchema):
    """Effective preferences (defaults merged with the user's overrides). Not a BaseOutput: the service
    returns a merged dict (no id/created_at), but it carries `version` so the FE can round-trip the
    optimistic lock on PATCH."""

    quiet_hours_enabled: bool
    quiet_hours_start: time | None
    quiet_hours_end: time | None
    timezone: str
    language: str
    version: int
    channels: dict[str, dict[str, bool]]
    channel_master: dict[str, bool]
    locked_channels: dict[str, list[str]]
    metadata: PreferenceMetadataOut


class NotificationPreferenceUpdate(BaseUpdate):
    """PATCH body - every field optional except `version`. Only *shape* is validated here: business rules
    are enforced exactly once, in `NotificationPreferenceService.update_for_actor`. Read it with
    `model_dump(exclude_unset=True)`; absent != null (only the two quiet-hours times accept null)."""

    channels: dict[str, dict[str, Any]] = {}
    channel_master: dict[str, Any] = {}
    quiet_hours_enabled: bool = False
    quiet_hours_start: time | None = None
    quiet_hours_end: time | None = None
    timezone: _bounded(64) = ""  # type: ignore[valid-type]
    language: _bounded(1000) = ""  # type: ignore[valid-type]

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, value: str) -> str:
        if value and value not in available_timezones():
            raise ValueError(f"Unknown timezone {value!r}.")
        return value


# -- web push -------------------------------------------------------------------------


class _WebPushKeysInput(BaseSchema):
    """Mirrors `PushSubscription.toJSON()['keys']` verbatim so the client posts it without reshaping."""

    p256dh: _bounded(128)  # type: ignore[valid-type]
    auth: _bounded(32)  # type: ignore[valid-type]


class WebPushSubscriptionRegister(BaseSchema):
    """`POST /push/subscriptions/` body. Shape validation only - the SSRF-hardened endpoint allowlist, the
    key decoding and the scope clamp live in `services.web_push_subscription`."""

    endpoint: _bounded(2048)  # type: ignore[valid-type]
    keys: _WebPushKeysInput
    application_server_key: _bounded(128, blank=True) = ""  # type: ignore[valid-type]
    scope: _bounded(32) = ""  # type: ignore[valid-type]
    user_agent: _bounded(256, blank=True) = ""  # type: ignore[valid-type]


class WebPushSubscriptionUnregister(BaseSchema):
    endpoint: _bounded(2048)  # type: ignore[valid-type]


class WebPushSubscriptionOut(BaseOutput):
    """The caller's own subscription row. MUST NOT expose `endpoint`, `p256dh` or `auth` - all three are
    bearer material (RFC 8030 §8.1/§8.5). `address_key` IS returned so the client can mark "this device"
    without hashing anything itself."""

    address_key: str
    endpoint_host: str
    scope: str
    user_agent: str
    last_seen_at: datetime

    @classmethod
    def of(cls, row: Any) -> WebPushSubscriptionOut:
        return cls(
            id=row.id,
            created_at=row.created_at,
            updated_at=row.updated_at,
            version=row.version,
            address_key=row.address_key,
            endpoint_host=urlsplit(row.endpoint).hostname or "",
            scope=row.scope,
            user_agent=row.user_agent,
            last_seen_at=row.last_seen_at,
        )


class VapidKeyOut(BaseSchema):
    """`GET /push/key/` - the current VAPID public key (empty when web push is not allowlisted/configured)
    plus whether the channel is currently usable at all."""

    public_key: str
    channel_enabled: bool
