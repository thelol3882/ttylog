"""The channel registry (an object, not a module global: one per app, resettable in tests).

Registration and the allowlist are deliberately independent axes: a channel can be registered without
being allowlisted (the default, safe state) and allowlisted without being registered (a typo, which
`validate_allowlist` reports).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from notification_service.channels.base import IN_APP_CHANNEL, Channel, ChannelContractError


class ChannelRegistry:
    def __init__(self, channels: Iterable[Channel[Any]] = ()) -> None:
        self._channels: dict[str, Channel[Any]] = {}
        for channel in channels:
            self.register(channel)

    def register(self, channel: Channel[Any]) -> None:
        """Called once per channel at wiring time. We hold an INSTANCE, so `__abstractmethods__` is
        populated and an abstract base is rejected on its own terms; the INSTANCE spec is validated (a
        fixture that overrides `spec` per instance would otherwise only have the class placeholder checked)."""
        cls = type(channel)
        if cls.__abstractmethods__:
            raise ChannelContractError(f"{cls.__name__} is abstract: {sorted(cls.__abstractmethods__)}")
        cls.validate_declaration(channel.spec)
        name = channel.spec.name
        if name == IN_APP_CHANNEL:
            raise ChannelContractError(f"{IN_APP_CHANNEL!r} is reserved for the inbox row")
        existing = self._channels.get(name)
        if existing is not None and type(existing) is not cls:
            raise ChannelContractError(f"channel {name!r} already registered by {type(existing).__name__}")
        self._channels[name] = channel

    def get(self, name: str) -> Channel[Any]:
        try:
            return self._channels[name]
        except KeyError:
            raise LookupError(f"No channel registered for {name!r}") from None

    def all_channels(self) -> Mapping[str, Channel[Any]]:
        """Every registered channel, configured or not."""
        return dict(self._channels)

    def enabled_channels(self, settings: Any) -> Mapping[str, Channel[Any]]:
        """THE allowlist: registered AND named in `settings.channels` AND `is_configured(settings)`.

        Every send path intersects with this (organic dispatch, quiet-hours re-send, retry, operator
        broadcast with `respect_preferences=False`, transactional send). `DeliveryService` re-checks it at
        send time, not only at dispatch, so decommissioning a channel also stops work already queued."""
        allowed = tuple(settings.channels)
        return {
            name: ch for name, ch in self._channels.items() if name in allowed and ch.is_configured(settings)
        }

    def reset(self) -> None:
        """Test-only."""
        self._channels.clear()

    def snapshot(self) -> dict[str, Channel[Any]]:
        return dict(self._channels)

    def restore(self, state: Mapping[str, Channel[Any]]) -> None:
        self._channels.clear()
        self._channels.update(state)
