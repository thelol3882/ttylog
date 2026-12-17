"""The publisher API: how services/jobs/other packages push to connected clients.

    from ws_gateway.push import push_to_group
    await push_to_group(group_name="article_1", topic="articles.1", msg_type="article.updated", data={...})

* ``GatewayPublisher`` (``app.state.ws_gateway_publisher``, DI: ``get_publisher``) offers three spellings of the
  SAME operation so each consumer plugs in without an adapter:
    - ``push_to_group(*, group_name, topic, msg_type, data) -> bool``  Django-compatible; notifications uses it
    - ``publish(*, group, topic, msg_type, data) -> None``             chat's ``ChatPublisher`` Protocol
    - ``await publisher(group, topic, msg_type, data) -> None``        ai's ``QuotaPublisher`` callable
* All of them NEVER raise (a realtime hiccup must not roll back a committed write); ``push_to_group`` returns
  ``False`` on failure / when no gateway is installed.
* The envelope always carries ``group`` AND ``topic``: that is what routes an event to exactly the matching
  topic of a multi-subscription connection (regression: no cross-topic leakage).
* Module-level ``push_to_group`` uses the process default set by ``install()`` (``reset_default_publisher()`` in
  tests); with several apps in one process pass an explicit publisher instead.
"""

from __future__ import annotations

import logging
from typing import Any

from starlette.requests import HTTPConnection

from ws_gateway.broadcast import BroadcastBackend

logger = logging.getLogger(__name__)


class GatewayPublisher:
    def __init__(self, backend: BroadcastBackend) -> None:
        self.backend = backend

    async def push_to_group(self, *, group_name: str, topic: str, msg_type: str, data: Any = None) -> bool:
        try:
            await self.backend.publish(
                group_name,
                {"type": "gateway_event", "group": group_name, "topic": topic, "msg_type": msg_type, "data": data},
            )
        except Exception:  # noqa: BLE001
            logger.exception(
                "ws_gateway.push_to_group_failed", extra={"group": group_name, "topic": topic, "msg_type": msg_type}
            )
            return False
        return True

    async def publish(self, *, group: str, topic: str, msg_type: str, data: Any = None) -> None:
        await self.push_to_group(group_name=group, topic=topic, msg_type=msg_type, data=data)

    async def __call__(self, group: str, topic: str, msg_type: str, data: Any = None) -> None:
        await self.push_to_group(group_name=group, topic=topic, msg_type=msg_type, data=data)


_default: GatewayPublisher | None = None


def set_default_publisher(publisher: GatewayPublisher | None) -> None:
    global _default
    _default = publisher


def reset_default_publisher() -> None:
    set_default_publisher(None)


def get_default_publisher() -> GatewayPublisher | None:
    return _default


async def push_to_group(*, group_name: str, topic: str, msg_type: str, data: Any = None) -> bool:
    """Broadcast to ``group_name`` subscribers via the process default publisher. ``False`` if none/failed."""
    if _default is None:
        return False
    return await _default.push_to_group(group_name=group_name, topic=topic, msg_type=msg_type, data=data)


def get_publisher(conn: HTTPConnection) -> GatewayPublisher:
    publisher = getattr(conn.app.state, "ws_gateway_publisher", None)
    if publisher is None:
        raise RuntimeError("app.state.ws_gateway_publisher is not set; call ws_gateway.install(app)")
    return publisher
