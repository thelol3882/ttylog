"""The per-type behaviour declaration mechanism (`NotificationTypeSpec`) and the `Message` copy IR.

Ships EMPTY: a host registers its own notification types at wiring time
(`install(app, types=[...])` or `app.state.notification_runtime.types.register(spec)`).

DELIBERATE GAP - `in_app` HAS NO ChannelSpec.default_on_types: `in_app` is never a registered Channel,
so it defaults ON, unconditionally, for every type (see `services/preference.py::_resolve_in_app`).

Unlike Django's module-global `_SPECS`, the registry is an object (`TypeRegistry`), one per app, so a
test can never leak state between apps.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any


@dataclass(frozen=True, slots=True)
class Message:
    """The rendered-copy IR every channel's `build()` starts from.

    `title`/`body` are the BELL copy (they also feed the WS payload and the web-push body). They are NOT
    automatically the email copy: `email_subject`/`email_text_body`, when set, override them for email
    only (`None` = fall back to the bell value), so a mixed-audience bell stays audience-neutral.
    `context` is render-only data for a `copy()` function or a channel template; nothing persists it.
    """

    title: str
    body: str = ""
    url: str | None = None
    image_url: str | None = None
    actions: tuple[Any, ...] = ()
    email_template: str | None = None
    email_subject: str | None = None
    email_text_body: str | None = None
    context: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RateLimit:
    """A per-user-per-category dispatch budget. `category` is an EXPLICIT axis, independent of
    `NotificationTypeSpec.group`: several types can share one budget."""

    category: str
    limit: int
    window: timedelta


@dataclass(frozen=True, slots=True)
class NotificationTypeSpec:
    """One notification type's behaviour, declared as data.

    `group` is a settings-UI section label ONLY. `required_channels` marks channels mandatory regardless
    of preference. `dedup_key_fn`/`dedup_window` and `group_key_fn`/`group_window` are declared in pairs
    (an unwindowed key is refused at `register()`). `copy` is None by default: dispatch then synthesises a
    `Message` from the caller's title/body; when set it takes `(data, lang)` and renders once per DISTINCT
    resolved language. Use NAMED module-level functions (never lambdas) for the callables: `register()`
    compares specs with dataclass `__eq__`, and two lambdas never compare equal.
    """

    type: str
    group: str = "system"
    required_channels: frozenset[str] = frozenset()
    bypass_quiet_hours: bool = False
    dedup_key_fn: Callable[[Mapping[str, Any]], str] | None = None
    dedup_window: timedelta | None = None
    group_key_fn: Callable[[Mapping[str, Any]], str] | None = None
    group_window: timedelta | None = None
    copy: Callable[[Mapping[str, Any], str], Message] | None = None
    rate_limit: RateLimit | None = None


#: The `group` label `get_or_default` stamps onto a fallback spec for a type nobody registered.
_UNREGISTERED_TYPE_GROUP = "system"

#: `Notification.dedup_key` / `.group_key` are bounded varchar(128): `_compose` hashes the natural key
#: down rather than let a long one raise on INSERT (and, in a bulk fan-out, poison the whole batch).
_MAX_COMPOSED_KEY_LEN = 128


class TypeRegistry:
    def __init__(self, specs: list[NotificationTypeSpec] | None = None) -> None:
        self._specs: dict[str, NotificationTypeSpec] = {}
        for spec in specs or ():
            self.register(spec)

    def register(self, spec: NotificationTypeSpec) -> None:
        """Register one type's behaviour.

        Refuses a key fn without its window, or a zero/negative window: without the bucket
        `f"{type}:{fn(data)}"` built from a stable id would collide with the partial unique index on
        `(recipient, dedup_key)` forever. Re-registering an EQUAL spec is a no-op; a DIFFERENT spec for the
        same type is a hard error (import order silently deciding the winner is worse than refusing).
        """
        if spec.dedup_key_fn is not None and spec.dedup_window is None:
            raise ValueError(
                f"{spec.type!r}: dedup_key_fn is set without dedup_window - an unwindowed dedup key would "
                f"permanently suppress every later notification of this type to the same recipient"
            )
        if spec.dedup_window is not None and spec.dedup_window.total_seconds() <= 0:
            raise ValueError(f"{spec.type!r}: dedup_window must be positive, got {spec.dedup_window!r}")
        if spec.group_key_fn is not None and spec.group_window is None:
            raise ValueError(
                f"{spec.type!r}: group_key_fn is set without group_window - an unwindowed group key would "
                f"coalesce every later notification of this type into the same row forever"
            )
        if spec.group_window is not None and spec.group_window.total_seconds() <= 0:
            raise ValueError(f"{spec.type!r}: group_window must be positive, got {spec.group_window!r}")
        if spec.rate_limit is not None:
            rl = spec.rate_limit
            if not rl.category:
                raise ValueError(f"{spec.type!r}: rate_limit.category must be non-empty")
            if rl.limit <= 0:
                raise ValueError(f"{spec.type!r}: rate_limit.limit must be positive, got {rl.limit!r}")
            if rl.window.total_seconds() <= 0:
                raise ValueError(f"{spec.type!r}: rate_limit.window must be positive, got {rl.window!r}")
        existing = self._specs.get(spec.type)
        if existing is not None and existing != spec:
            raise ValueError(
                f"{spec.type!r} is already registered with a different spec - two modules declaring "
                f"conflicting behaviour for the same type is drift, not the idempotent double-import this "
                f"check otherwise allows through"
            )
        self._specs[spec.type] = spec

    def get_or_default(self, type: str) -> NotificationTypeSpec:
        """The type's registered spec, or a permissive default. MUST NEVER raise and MUST NEVER drop the
        type: an unregistered type is a missing `register()` call, not a reason to fail the dispatch."""
        spec = self._specs.get(type)
        if spec is not None:
            return spec
        return NotificationTypeSpec(type=type, group=_UNREGISTERED_TYPE_GROUP)

    def all_specs(self) -> Mapping[str, NotificationTypeSpec]:
        """Every registered spec, in registration order."""
        return dict(self._specs)

    def snapshot(self) -> dict[str, NotificationTypeSpec]:
        return dict(self._specs)

    def restore(self, state: Mapping[str, NotificationTypeSpec]) -> None:
        self._specs.clear()
        self._specs.update(state)

    def reset(self) -> None:
        """A true, unconditional clear (the registry ships empty; there is nothing to re-seed)."""
        self._specs.clear()


def _compose(spec_type: str, natural: str, window: timedelta, now_ts: float) -> str:
    """`f"{spec_type}:{natural}:{bucket}"`, bounded to 128 chars.

    `bucket = floor(now_ts / window)`: the same natural key composed in two windows yields two distinct
    stored keys, so the unique index suppresses a genuine duplicate inside one window without suppressing
    every later event forever. `now_ts` is passed in (never read from the clock here): a pure function."""
    bucket = math.floor(now_ts / window.total_seconds())
    key = f"{spec_type}:{natural}:{bucket}"
    if len(key) > _MAX_COMPOSED_KEY_LEN:
        natural = hashlib.sha256(natural.encode()).hexdigest()[:32]
        key = f"{spec_type}:{natural}:{bucket}"
    return key


def compose_dedup_key(spec: NotificationTypeSpec, data: Mapping[str, Any], now_ts: float) -> str | None:
    """The dedup key for one (type, data, window) triple, or None if the spec declares no dedup window."""
    if spec.dedup_key_fn is None or spec.dedup_window is None:
        return None
    return _compose(spec.type, spec.dedup_key_fn(data), spec.dedup_window, now_ts)


def compose_group_key(spec: NotificationTypeSpec, data: Mapping[str, Any], now_ts: float) -> str | None:
    """Same composition for `group_key_fn` / `group_window`.

    A falsy natural key (a caller that forgot a required data field) means "no grouping for this event":
    composing anyway would collapse every distinct entity sharing that missing field into ONE bell row.
    Deliberately NOT applied to `compose_dedup_key` (that would change shipped dedup behaviour)."""
    if spec.group_key_fn is None or spec.group_window is None:
        return None
    natural = spec.group_key_fn(data)
    if not natural:
        return None
    return _compose(spec.type, natural, spec.group_window, now_ts)
