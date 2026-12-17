"""Handler lookup + the process-wide handler registry (``app.state.ws_gateway_registry``)."""

from __future__ import annotations

from typing import Any

from ws_gateway.protocol import SYSTEM_TOPIC


def find_handler(handlers: Any, topic: str) -> tuple[Any | None, dict[str, str]]:
    """First registered handler whose pattern matches (``_system`` never matches)."""
    if topic == SYSTEM_TOPIC:
        return None, {}
    for handler in list(handlers):
        params = handler.match(topic)
        if params is not None:
            return handler, params
    return None, {}


class HandlerRegistry:
    """What other packages register their topic handlers on: ``registry.register_handler(handler)``.

    Lives at ``app.state.ws_gateway_registry`` (``ws_gateway.install`` creates it unless the host already did,
    so install the gateway BEFORE packages that register handlers in their own ``install``).
    """

    def __init__(self) -> None:
        self._handlers: list[Any] = []

    def register_handler(self, handler: Any) -> None:
        if not any(h is handler for h in self._handlers):
            self._handlers.append(handler)

    def unregister_handler(self, handler: Any) -> None:
        self._handlers = [h for h in self._handlers if h is not handler]

    @property
    def handlers(self) -> tuple[Any, ...]:
        return tuple(self._handlers)

    def find(self, topic: str) -> tuple[Any | None, dict[str, str]]:
        return find_handler(self._handlers, topic)

    def clear(self) -> None:
        self._handlers.clear()

    def __iter__(self):  # noqa: ANN204
        return iter(tuple(self._handlers))

    def __len__(self) -> int:
        return len(self._handlers)
