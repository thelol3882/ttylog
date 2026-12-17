"""The PURE half of preference resolution - no model, repository or settings-global import.

`PreferenceResolver` (which fetches rows) and `NotificationPreferenceService` (the actor-scoped settings
endpoint service) live in `services/preference_service.py`: the split cuts on the DATA boundary, so this
module is importable and testable standalone. The six-step algorithm has no channel-name literal and no
host-specific concept baked in.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, time, timedelta, tzinfo
from typing import Protocol, runtime_checkable
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from notification_service.channels.base import IN_APP_CHANNEL, ChannelSpec
from notification_service.registry import NotificationTypeSpec

logger = logging.getLogger(__name__)


@runtime_checkable
class PreferenceRowLike(Protocol):
    """The ONLY shape this module knows about "a preference row": a real model instance, a
    `SimpleNamespace` or a test fake all satisfy it."""

    channels: Mapping[str, Mapping[str, bool]]
    channel_master: Mapping[str, bool]
    quiet_hours_enabled: bool
    quiet_hours_start: time | None
    quiet_hours_end: time | None
    timezone: str
    language: str


@dataclass(frozen=True, slots=True)
class ChannelDecision:
    """Per (recipient, channel). `send=False` with `defer_until=None` is a mute - a drop. `send=True` with
    a `defer_until` is a deferral. The two are never collapsed: from the user's side a suppressed send is
    indistinguishable from a broken one."""

    channel: str
    send: bool
    defer_until: datetime | None = None


@dataclass(frozen=True, slots=True)
class Resolution:
    """Everything downstream needs about one recipient, resolved once."""

    user_id: UUID
    in_app: bool
    decisions: Mapping[str, ChannelDecision]
    language: str
    tzinfo: tzinfo


def quiet_hours_defer_until(row: PreferenceRowLike | None, now: datetime, tz: tzinfo) -> datetime | None:
    """Pure: the UTC instant the current quiet window closes, or None when *now* is not inside one.
    `row` must already be loaded and `tz` already resolved (see `_resolve_timezone`)."""
    if row is None or not row.quiet_hours_enabled or row.quiet_hours_start is None or row.quiet_hours_end is None:
        return None
    start, end = row.quiet_hours_start, row.quiet_hours_end
    if start == end:
        # Zero-width window: treat as "no quiet hours" rather than trapping the user for 24h.
        return None
    local = now.astimezone(tz)
    local_t = local.time()
    inside = start <= local_t < end if start < end else (local_t >= start or local_t < end)
    if not inside:
        return None
    candidate = local.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    if candidate <= local:
        # The window wraps past midnight (22:00 -> 07:00): the end time is "tomorrow" relative to `local`.
        candidate += timedelta(days=1)
    return candidate.astimezone(ZoneInfo("UTC"))


def _resolve_timezone(row: PreferenceRowLike | None, default_timezone: str = "UTC") -> ZoneInfo:
    """The row's IANA zone, falling back to the deployment default (never a hardcoded product zone); an
    invalid name on EITHER side falls back rather than raising - a malformed row or a misconfigured
    deployment must never break dispatch."""
    default_name = default_timezone or "UTC"
    name = (row.timezone if row and row.timezone else default_name) or default_name
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        logger.warning("notification.bad_timezone", extra={"timezone": name, "fallback": default_name})
        try:
            return ZoneInfo(default_name)
        except (ZoneInfoNotFoundError, ValueError):
            return ZoneInfo("UTC")


def _channel_master_value(row: PreferenceRowLike | None, channel: str, default: bool) -> bool:
    """Step 3: the per-channel kill switch, or *default* (step 2's result) when untouched."""
    if row is None:
        return default
    return bool((row.channel_master or {}).get(channel, default))


def _type_channel_override(row: PreferenceRowLike | None, type: str, channel: str) -> bool | None:
    """Step 4: the stored per-(type, channel) override, or None for "no opinion" (defensive against a
    hand-edited row whose `channels[type]` is not a dict)."""
    if row is None:
        return None
    per_type = (row.channels or {}).get(type)
    if not isinstance(per_type, dict) or channel not in per_type:
        return None
    return bool(per_type[channel])


def _resolve_channel_decision(
    row: PreferenceRowLike | None,
    name: str,
    channel_spec: ChannelSpec,
    type: str,
    type_spec: NotificationTypeSpec,
    now: datetime,
    tz: tzinfo,
) -> ChannelDecision:
    """The six-step resolution for one (recipient, channel) pair. Step 1 (the allowlist) is enforced by the
    caller only ever invoking this for `name` in `enabled_channels()`: a decommissioned channel is never even
    considered, including from an operator broadcast with `respect_preferences=False`."""
    default_on = type in channel_spec.default_on_types  # step 2
    send = _channel_master_value(row, name, default_on)  # step 3
    override = _type_channel_override(row, type, name)  # step 4
    if override is not None:
        send = override
    if name in type_spec.required_channels:  # step 5
        send = True
    defer_until = None
    if send and not (channel_spec.quiet_hours_exempt or type_spec.bypass_quiet_hours):  # step 6
        defer_until = quiet_hours_defer_until(row, now, tz)
    return ChannelDecision(channel=name, send=send, defer_until=defer_until)


def _resolve_in_app(row: PreferenceRowLike | None, type: str) -> bool:
    """`in_app` resolution: steps 2-4 only, with default_on=True standing in for step 2, no allowlist step
    (never a registered Channel), no step 5, no step 6 (in_app arrives immediately)."""
    send = _channel_master_value(row, IN_APP_CHANNEL, True)
    override = _type_channel_override(row, type, IN_APP_CHANNEL)
    if override is not None:
        send = override
    return send


def resolve_rows(
    rows: Mapping[UUID, PreferenceRowLike],
    *,
    recipient_ids: list[UUID],
    type: str,
    now: datetime,
    channel_map: Mapping[str, ChannelSpec],
    type_spec: NotificationTypeSpec,
    default_language: str = "en",
    default_timezone: str = "UTC",
) -> dict[UUID, Resolution]:
    """The pure entry point: given ALREADY-FETCHED rows (missing entries = "no row"), the enabled-channel
    spec map and one type's spec, resolve every recipient's `Resolution` - no query, no registry access."""
    resolutions: dict[UUID, Resolution] = {}
    for uid in recipient_ids:
        row = rows.get(uid)
        tz = _resolve_timezone(row, default_timezone)
        decisions = {
            name: _resolve_channel_decision(row, name, spec, type, type_spec, now, tz)
            for name, spec in channel_map.items()
        }
        language = (row.language if row else "") or default_language
        resolutions[uid] = Resolution(
            user_id=uid, in_app=_resolve_in_app(row, type), decisions=decisions, language=language, tzinfo=tz
        )
    return resolutions
