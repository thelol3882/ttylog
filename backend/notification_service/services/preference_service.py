"""PreferenceResolver + NotificationPreferenceService - the DB-touching half of preference resolution.

Split from `services/preference.py` on the DATA boundary: `PreferenceResolver.resolve()` fetches rows and
then calls the pure `resolve_rows()`; `preference.py` must NOT re-export from here.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import datetime, time
from typing import TYPE_CHECKING, Any
from uuid import UUID

from core.config import get_core_settings
from core.errors import ConflictError, ValidationError
from core.i18n import localize
from core.models import utcnow
from notification_service.channels.base import IN_APP_CHANNEL
from notification_service.runtime import maybe_await
from notification_service.services.preference import (
    ChannelDecision,
    Resolution,
    _resolve_channel_decision,
    _resolve_in_app,
    _resolve_timezone,
    resolve_rows,
)

if TYPE_CHECKING:
    from core.permissions import Actor
    from notification_service.runtime import Runtime
    from notification_service.uow import NotificationsUoW

logger = logging.getLogger(__name__)

__all__ = ["ChannelDecision", "NotificationPreferenceService", "PreferenceResolver", "Resolution"]


class PreferenceResolver:
    """Resolves every channel decision for a fan-out in ONE query.

    Dispatch calls `resolve` once for the whole recipient list before the bulk insert; delivery calls it
    again, fresh, at send time (including at a quiet-hours ETA) - re-resolving from scratch is what makes a
    preference change made after enqueue take effect on work already queued. `resolve_one` is the same query
    for a single recipient. Pass `uow=` to reuse an open unit of work (dispatch does); otherwise a short
    read-only one is opened."""

    def __init__(self, runtime: Runtime) -> None:
        self.rt = runtime

    async def resolve(
        self,
        recipient_ids: Iterable[UUID],
        type: str,
        now: datetime | None = None,
        *,
        uow: NotificationsUoW | None = None,
    ) -> dict[UUID, Resolution]:
        rt = self.rt
        ids = list(recipient_ids)
        now = now or utcnow()
        rows: dict[UUID, Any] = {}
        if ids:  # ONE query for the whole fan-out, zero for an empty list
            if uow is not None:
                rows = await uow.preferences.get_for_users(ids)
            else:
                async with rt.uow_factory() as own:
                    rows = await own.preferences.get_for_users(ids)
        channel_map = {name: ch.spec for name, ch in rt.enabled_channels().items()}
        return resolve_rows(
            rows,
            recipient_ids=ids,
            type=type,
            now=now,
            channel_map=channel_map,
            type_spec=rt.types.get_or_default(type),
            default_language=get_core_settings().default_language,
            default_timezone=rt.settings.default_timezone,
        )

    async def resolve_one(self, recipient_id: UUID, type: str, now: datetime | None = None) -> Resolution:
        return (await self.resolve([recipient_id], type, now))[recipient_id]


async def _every_registered_type(rt: Runtime) -> list[str]:
    return list(rt.types.all_specs().keys())


async def _visible_types_for(rt: Runtime, actor: Actor) -> list[str]:
    """`hooks.visible_types_for`, or, when unset, every registered type in registration order."""
    if rt.hooks.visible_types_for is not None:
        return list(await maybe_await(rt.hooks.visible_types_for(actor)))
    return await _every_registered_type(rt)


class NotificationPreferenceService:
    """Actor-scoped reads/writes behind the preferences endpoints. Dispatch and delivery go through
    `PreferenceResolver` directly, never this class."""

    def __init__(self, runtime: Runtime) -> None:
        self.rt = runtime

    # -- reads ------------------------------------------------------------------------

    async def get_effective(self, *, actor: Actor) -> dict[str, Any]:
        """Merged view for the GET endpoint: the channel matrix (`in_app` plus every enabled
        user-configurable Channel) scoped to the types the actor can receive, the quiet-hours window and
        which (type, channel) pairs are locked on by `required_channels`. Does NOT create a row."""
        async with self.rt.uow_factory() as uow:
            row = await uow.preferences.get_for_user(actor.id)
        return await self._effective(actor, row)

    async def _effective(self, actor: Actor, row: Any) -> dict[str, Any]:
        rt = self.rt
        tz = _resolve_timezone(row, rt.settings.default_timezone)
        now = utcnow()
        matrix_channels = {
            name: channel for name, channel in rt.enabled_channels().items() if channel.spec.user_configurable
        }
        matrix: dict[str, dict[str, bool]] = {}
        locked: dict[str, list[str]] = {}
        for type_value in await _visible_types_for(rt, actor):
            type_spec = rt.types.get_or_default(type_value)
            row_matrix = {IN_APP_CHANNEL: _resolve_in_app(row, type_value)}
            for name, channel in matrix_channels.items():
                row_matrix[name] = _resolve_channel_decision(row, name, channel.spec, type_value, type_spec, now, tz).send
            matrix[type_value] = row_matrix
            locked[type_value] = sorted(type_spec.required_channels)
        return {
            "channels": matrix,
            "locked_channels": locked,
            "channel_master": dict(row.channel_master) if row else {},
            "quiet_hours_enabled": row.quiet_hours_enabled if row else False,
            "quiet_hours_start": row.quiet_hours_start if row else None,
            "quiet_hours_end": row.quiet_hours_end if row else None,
            "timezone": row.timezone if row and row.timezone else tz.key,
            "language": (row.language if row else "") or get_core_settings().default_language,
            "version": row.version if row else 0,
        }

    async def build_metadata(self, *, actor: Actor, lang: str) -> dict[str, Any]:
        """`{"channels": [...], "types": [...]}` - the settings-page catalog."""
        return {"channels": self._channel_columns(lang), "types": await self._type_rows(actor, lang)}

    def _channel_columns(self, lang: str) -> list[dict[str, Any]]:
        """The column catalog: the synthetic `in_app` column first, then every enabled channel that is
        EITHER a per-type matrix column (`user_configurable`) OR offers a whole-channel master switch
        (`user_master_switch`)."""
        rt = self.rt
        specs = rt.types.all_specs()
        visible_types = list(specs.keys())

        def _locked_for(channel_name: str) -> list[str]:
            return sorted(t for t, spec in specs.items() if channel_name in spec.required_channels)

        columns: list[dict[str, Any]] = [
            {
                "name": IN_APP_CHANNEL,
                "label": localize(dict(rt.settings.in_app_label_i18n), lang, IN_APP_CHANNEL),
                "user_configurable": True,
                "quiet_hours_exempt": True,
                "default_on_types": list(visible_types),
                "locked_for_types": [],
                "matrix_column": True,
                "master_switch": True,
            }
        ]
        for name, channel in sorted(rt.enabled_channels().items()):
            spec = channel.spec
            if not (spec.user_configurable or spec.user_master_switch):
                continue
            columns.append(
                {
                    "name": name,
                    "label": localize(dict(spec.label_i18n), lang, name),
                    "user_configurable": spec.user_configurable,
                    "quiet_hours_exempt": spec.quiet_hours_exempt,
                    "default_on_types": sorted(spec.default_on_types),
                    "locked_for_types": _locked_for(name),
                    "matrix_column": spec.user_configurable,
                    "master_switch": True,
                }
            )
        return columns

    async def _type_rows(self, actor: Actor, lang: str) -> list[dict[str, Any]]:
        """The row catalog: the types visible to `actor`, each with its registry `group` and a label via
        `hooks.type_label`."""
        rt = self.rt
        label_fn = rt.hooks.type_label
        return [
            {
                "type": type_value,
                "label": label_fn(type_value, lang) if label_fn else type_value,
                "group": rt.types.get_or_default(type_value).group,
            }
            for type_value in await _visible_types_for(rt, actor)
        ]

    # -- write ------------------------------------------------------------------------

    async def update_for_actor(
        self,
        *,
        actor: Actor,
        version: int,
        channels: dict | None = None,
        channel_master: dict | None = None,
        quiet_hours_enabled: bool | None = None,
        quiet_hours_start: time | None = None,
        quiet_hours_end: time | None = None,
        timezone_name: str | None = None,
        language: str | None = None,
    ) -> dict[str, Any]:
        """Self-only write with optimistic locking. The row may not exist yet; the first GET returns
        `version=0`, so a PATCH with `version=0` against a missing row creates it."""
        rt = self.rt
        enabled = rt.enabled_channels()
        matrix_channels = {n for n, ch in enabled.items() if ch.spec.user_configurable} | {IN_APP_CHANNEL}
        master_channels = {
            n for n, ch in enabled.items() if ch.spec.user_configurable or ch.spec.user_master_switch
        } | {IN_APP_CHANNEL}
        visible = set(await _visible_types_for(rt, actor))
        known_types = await self._known_types()

        if language is not None and language not in get_core_settings().supported_languages:
            raise ValidationError(f"Unknown language {language!r}.", details={"language": language})

        async with rt.uow_factory() as uow:
            row = await uow.preferences.get_for_user(actor.id)
            current_version = row.version if row else 0
            if version != current_version:
                raise ConflictError(
                    "Settings were modified elsewhere. Please refresh and try again.",
                    details={"expected_version": version, "current_version": current_version},
                )

            merged_channels: dict | None = None
            if channels is not None:
                merged_channels = dict(row.channels) if row else {}
                for type_value, chans in channels.items():
                    self._validate_override(
                        type_value, chans, visible_types=visible, valid_channels=matrix_channels, known_types=known_types
                    )
                    existing = dict(merged_channels.get(type_value, {}))
                    existing.update({c: bool(v) for c, v in chans.items()})
                    merged_channels[type_value] = existing

            merged_master: dict | None = None
            if channel_master is not None:
                for channel_name in channel_master:
                    if channel_name not in master_channels:
                        raise ValidationError(f"Unknown channel {channel_name!r}.", details={"channel": channel_name})
                merged_master = dict(row.channel_master) if row else {}
                merged_master.update({c: bool(v) for c, v in channel_master.items()})

            saved = await uow.preferences.save(
                user_id=actor.id,
                version=version,
                channels=merged_channels,
                channel_master=merged_master,
                quiet_hours_enabled=quiet_hours_enabled,
                quiet_hours_start=quiet_hours_start,
                quiet_hours_end=quiet_hours_end,
                timezone_name=timezone_name,
                language=language,
                default_timezone=rt.settings.default_timezone,
            )
            await uow.commit()
        return await self._effective(actor, saved)

    async def _known_types(self) -> set[str] | None:
        fn = self.rt.hooks.known_types
        if fn is None:
            return None
        known = await maybe_await(fn())
        return None if known is None else set(known)

    def _validate_override(
        self,
        type_value: str,
        chans: dict,
        *,
        visible_types: set[str],
        valid_channels: set[str],
        known_types: set[str] | None,
    ) -> None:
        """Reject a bad - or LOCKED - override outright (400), never a silent no-op."""
        if known_types is not None and type_value not in known_types:
            raise ValidationError(f"Unknown notification type {type_value!r}.", details={"type": type_value})
        if type_value not in visible_types:
            raise ValidationError(
                f"Notification type {type_value!r} is not available for your role.", details={"type": type_value}
            )
        type_spec = self.rt.types.get_or_default(type_value)
        for channel, value in chans.items():
            if channel not in valid_channels:
                raise ValidationError(f"Unknown channel {channel!r}.", details={"channel": channel})
            if channel in type_spec.required_channels and not value:
                raise ValidationError(
                    f"{channel!r} is mandatory for {type_value!r} and cannot be disabled.",
                    details={"type": type_value, "channel": channel},
                )
