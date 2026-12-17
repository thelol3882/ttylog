"""Per-connection subscription state (port of the Django ``SubscriptionRegistry``) incl. alias groups."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any


class SubscriptionRegistry:
    __slots__ = ("_subscriptions", "_handler_map", "_extra_groups")

    def __init__(self) -> None:
        self._subscriptions: dict[str, str] = {}
        self._handler_map: dict[str, tuple[Any, dict]] = {}
        self._extra_groups: dict[str, list[str]] = {}

    def is_alias(self, key: str) -> bool:
        """Alias keys are internal: never addressable by the client."""
        return any(key in v for v in self._extra_groups.values())

    def add(self, topic: str, group_name: str, handler: Any, params: dict) -> None:
        self._subscriptions[topic] = group_name
        self._handler_map[topic] = (handler, params)

    def add_alias(self, parent_topic: str, alias: str, group_name: str) -> bool:
        if parent_topic not in self._handler_map:
            return False
        handler, params = self._handler_map[parent_topic]
        self._subscriptions[alias] = group_name
        self._handler_map[alias] = (handler, params)
        aliases = self._extra_groups.setdefault(parent_topic, [])
        if alias not in aliases:
            aliases.append(alias)
        return True

    def remove(self, topic: str) -> list[str]:
        """Remove ``topic`` and its aliases; returns the group names that were bound."""
        groups: list[str] = []
        for alias in self._extra_groups.pop(topic, []):
            g = self._subscriptions.pop(alias, None)
            self._handler_map.pop(alias, None)
            if g is not None:
                groups.append(g)
        g = self._subscriptions.pop(topic, None)
        self._handler_map.pop(topic, None)
        if g is not None:
            groups.append(g)
        return groups

    def clear(self) -> None:
        self._subscriptions.clear()
        self._handler_map.clear()
        self._extra_groups.clear()

    def __contains__(self, topic: object) -> bool:
        return topic in self._subscriptions

    def get_group(self, topic: str) -> str | None:
        return self._subscriptions.get(topic)

    def get_handler(self, topic: str) -> tuple[Any, dict]:
        return self._handler_map[topic]

    def all_groups(self) -> Iterator[str]:
        return iter(list(self._subscriptions.values()))

    def find_topic_for_group(self, group_name: str) -> str | None:
        for topic, g in self._subscriptions.items():
            if g == group_name:
                return topic
        return None

    def all_topics(self) -> Iterator[str]:
        return iter(list(self._subscriptions))

    def topic_count(self) -> int:
        """Client-visible subscriptions (aliases excluded)."""
        return len(self._subscriptions) - sum(len(v) for v in self._extra_groups.values())
