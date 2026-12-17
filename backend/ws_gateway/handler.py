"""``TopicHandler`` - base class for pluggable topic handlers (same shape as Django).

Pattern syntax: dot-delimited segments, ``{param}`` matches one dot-free segment. ``_system`` is reserved and
never matched. Handlers are duck-typed: anything with ``match``, ``can_subscribe``, ``get_group_name`` (and
optionally ``on_subscribe``/``handle_message``/``handle_event``) works; every hook may be sync or ``async``.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ws_gateway.consumer import GatewayConnection


class TopicHandler:
    pattern: str = ""

    def __init__(self) -> None:
        regex = re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>[^.]+)", re.escape(self.pattern))
        self._regex = re.compile(regex)

    def match(self, topic: str) -> dict[str, str] | None:
        m = self._regex.fullmatch(topic)
        return m.groupdict() if m else None

    def can_subscribe(self, consumer: GatewayConnection, topic: str, params: dict[str, str]) -> bool | Awaitable[bool]:
        """Sync or async; an awaitable result is awaited (a bare coroutine is truthy - a permission bypass)."""
        return True

    def get_group_name(self, params: dict[str, str]) -> str:
        """Broadcast group (``[A-Za-z0-9_.-]{1,100}``)."""
        raise NotImplementedError

    async def on_subscribe(self, consumer: GatewayConnection, topic: str, params: dict[str, str]) -> None:
        """After a successful subscribe (e.g. send a snapshot)."""

    async def handle_message(
        self, consumer: GatewayConnection, topic: str, msg_type: str, data: dict[str, Any] | None
    ) -> None:
        """Inbound client message on a subscribed topic."""

    async def handle_event(self, consumer: GatewayConnection, topic: str, event: dict[str, Any]) -> None:
        """A broadcast for the topic's group. ``event`` = ``{type, group, topic, msg_type, data}``; echo
        ``event.get("topic") or topic`` so a client never sees an alias key."""
