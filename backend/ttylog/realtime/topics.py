"""ws_gateway TopicHandlers for ttylog epoll notifications and live feed streaming."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI

from ws_gateway.public import TopicHandler, get_registry

LIVE_FEED_GROUP = "feed_live"
LIVE_FEED_TOPIC = "feed.live"


class NotificationsTopicHandler(TopicHandler):
    """Matches `notification_service.realtime.default_topic_builder` (`notifications.{user_id}`)."""

    pattern = "notifications.{user_id}"

    def get_group_name(self, params: dict[str, str]) -> str:
        return f"notifications_{params['user_id']}"

    async def can_subscribe(self, consumer: Any, topic: str, params: dict[str, str]) -> bool:
        if consumer.actor is None:
            return False
        return str(consumer.actor.id) == params["user_id"]

    async def handle_event(self, consumer: Any, topic: str, event: dict[str, Any]) -> None:
        await consumer.send_to_client(
            event.get("topic") or topic,
            event["msg_type"],
            event["data"],
        )


class LiveFeedTopicHandler(TopicHandler):
    """Real-time global feed topic for the terminal `live` command."""

    pattern = LIVE_FEED_TOPIC

    def get_group_name(self, params: dict[str, str]) -> str:
        return LIVE_FEED_GROUP

    async def can_subscribe(self, consumer: Any, topic: str, params: dict[str, str]) -> bool:
        return consumer.actor is not None

    async def handle_event(self, consumer: Any, topic: str, event: dict[str, Any]) -> None:
        await consumer.send_to_client(
            event.get("topic") or topic,
            event["msg_type"],
            event["data"],
        )


def register_topics(app: FastAPI) -> None:
    registry = get_registry(app)
    registry.register_handler(NotificationsTopicHandler())
    registry.register_handler(LiveFeedTopicHandler())
