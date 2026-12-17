"""ws_gateway TopicHandlers for ttylog epoll notifications, presence, and live feed."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI

from ttylog.profiles.public import build_profiles_facade
from ttylog.realtime.handlers import LIVE_FEED_GROUP, LIVE_FEED_TOPIC
from ttylog.realtime.presence import mark_user_online
from ws_gateway.public import TopicHandler, get_registry


class NotificationsTopicHandler(TopicHandler):
    """Matches `notification_service.realtime.default_topic_builder` (`notifications.{user_id}`)."""

    pattern = "notifications.{user_id}"

    def get_group_name(self, params: dict[str, str]) -> str:
        return f"notifications_{params['user_id']}"

    async def can_subscribe(self, consumer: Any, topic: str, params: dict[str, str]) -> bool:
        if consumer.actor is None:
            return False
        return str(consumer.actor.id) == params["user_id"]

    async def on_subscribe(self, consumer: Any, topic: str, params: dict[str, str]) -> None:
        if consumer.actor is None:
            return
        cache = getattr(consumer.app.state, "cache", None)
        factory = getattr(consumer.app.state, "session_factory", None)
        if cache is None or factory is None:
            return
        profile = await build_profiles_facade(factory).get_by_user_id(consumer.actor.id)
        if profile is not None:
            await mark_user_online(cache, user_id=consumer.actor.id, nick=profile.nick)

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
