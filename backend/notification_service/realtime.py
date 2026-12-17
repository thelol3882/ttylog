"""The `ws_gateway` seam: `default_publisher`, `default_topic_builder`, `publish`.

No module-scope import of `ws_gateway`: the default publisher reaches `ws_gateway.push.push_to_group`
LAZILY and degrades to a logged no-op (returning False) when the gateway is absent. A host wires its own
transport with `NotificationHooks.publisher`. `publish()` swallows ANY exception a publisher raises: the
`Notification` row is the source of truth and a channel-layer hiccup must never re-raise into a committed
write path.
"""

from __future__ import annotations

import inspect
import logging
from collections.abc import Awaitable, Callable
from typing import Any

logger = logging.getLogger(__name__)

type Publisher = Callable[[Any, str, dict[str, Any]], Awaitable[bool] | bool]
type TopicBuilder = Callable[[Any], tuple[str, str]]


def default_topic_builder(user_id: Any) -> tuple[str, str]:
    """`(group_name, topic)` for one user's notification WS group. Pure string formatting - what a host's
    own topic handler must agree with bit for bit."""
    uid = str(user_id)
    return f"notifications_{uid}", f"notifications.{uid}"


async def default_publisher(
    user_id: Any, event_type: str, payload: dict[str, Any], *, topic_builder: TopicBuilder = default_topic_builder
) -> bool:
    """Best-effort WS push to `user_id`'s notification topic via `ws_gateway.push.push_to_group` (imported
    lazily; sync or async). `ImportError` -> one WARNING and False."""
    group_name, topic = topic_builder(user_id)
    try:
        from ws_gateway.push import push_to_group  # type: ignore[import-not-found]
    except ImportError:
        logger.warning(
            "notification.realtime_publisher_unavailable",
            extra={"event": "notification.ws_gateway_missing", "user_id": str(user_id)},
        )
        return False
    result = push_to_group(group_name=group_name, topic=topic, msg_type=event_type, data=payload)
    if inspect.isawaitable(result):
        result = await result
    return bool(result)


async def publish(hooks: Any, user_id: Any, event_type: str, payload: dict[str, Any]) -> bool:
    """The seam callers use: resolves `hooks.publisher` (default: `default_publisher` honouring
    `hooks.topic_builder`) and calls it, swallowing ANY exception. Returns whether the publisher reported
    success (False on any failure, including an absent gateway) - the WS-push ledger row records that bool
    as DELIVERED/FAILED so a channel-layer outage is visible instead of vanishing."""
    publisher = getattr(hooks, "publisher", None)
    topic_builder = getattr(hooks, "topic_builder", None) or default_topic_builder
    try:
        if publisher is None:
            return await default_publisher(user_id, event_type, payload, topic_builder=topic_builder)
        result = publisher(user_id, event_type, payload)
        if inspect.isawaitable(result):
            result = await result
        return bool(result)
    except Exception:  # noqa: BLE001 - contract: publish() never raises
        logger.exception("notification.realtime_publish_failed", extra={"event": event_type, "user_id": str(user_id)})
        return False
