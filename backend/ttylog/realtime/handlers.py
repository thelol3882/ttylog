"""Post-commit event handlers bridging domain events to ws_gateway and notification_service."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI

from notification_service.public import facade_for_app
from ttylog.follows.events import UserFollowed
from ttylog.posts.events import PostCreated
from ttylog.posts.public import PostsFacade, build_posts_facade
from ttylog.profiles.public import ProfilesFacade, build_profiles_facade
from ttylog.realtime.notification_types import TYPE_FOLLOW, TYPE_MENTION, TYPE_REPLY
from ttylog.realtime.topics import LIVE_FEED_GROUP, LIVE_FEED_TOPIC
from ws_gateway.push import push_to_group

logger = logging.getLogger(__name__)


class RealtimeHandlers:
    def __init__(self, app: FastAPI) -> None:
        self._app = app

    def _posts_facade(self) -> PostsFacade:
        return build_posts_facade(self._app.state.session_factory)

    def _profiles_facade(self) -> ProfilesFacade:
        return build_profiles_facade(self._app.state.session_factory)

    async def on_post_created(self, event: PostCreated) -> None:
        post = await self._posts_facade().get_post_view(event.seq_id)
        if post is None:
            return

        payload: dict[str, Any] = {
            "seq_id": post.seq_id,
            "id": str(post.id),
            "author_id": str(post.author_id),
            "author_nick": post.author_nick,
            "body": post.body,
            "tags": list(post.tags),
            "mentions": list(post.mentions),
            "reply_to_seq_id": post.reply_to_seq_id,
            "reply_to_nick": post.reply_to_nick,
            "reply_count": post.reply_count,
            "created_at": post.created_at.isoformat(),
        }
        await push_to_group(
            group_name=LIVE_FEED_GROUP,
            topic=LIVE_FEED_TOPIC,
            msg_type="post.created",
            data=payload,
        )

        notifications = facade_for_app(self._app)
        excerpt = post.body[:140]
        notified_ids = {event.author_id}

        if (
            event.reply_to_author_id is not None
            and event.reply_to_author_id not in notified_ids
            and event.reply_to_seq_id is not None
        ):
            notified_ids.add(event.reply_to_author_id)
            await notifications.dispatch(
                recipient_id=event.reply_to_author_id,
                type=TYPE_REPLY,
                title=f"@{post.author_nick} replied to #{event.reply_to_seq_id}",
                body=excerpt,
                target_type="post",
                target_id=post.id,
                data={
                    "actor_nick": post.author_nick,
                    "post_seq_id": post.seq_id,
                    "reply_to_seq_id": event.reply_to_seq_id,
                    "excerpt": excerpt,
                },
            )

        for mentioned_uid in event.mentioned_user_ids:
            if mentioned_uid in notified_ids:
                continue
            notified_ids.add(mentioned_uid)
            await notifications.dispatch(
                recipient_id=mentioned_uid,
                type=TYPE_MENTION,
                title=f"@{post.author_nick} mentioned you in #{post.seq_id}",
                body=excerpt,
                target_type="post",
                target_id=post.id,
                data={
                    "actor_nick": post.author_nick,
                    "post_seq_id": post.seq_id,
                    "excerpt": excerpt,
                },
            )

    async def on_user_followed(self, event: UserFollowed) -> None:
        follower = await self._profiles_facade().get_by_user_id(event.follower_id)
        if follower is None:
            return
        notifications = facade_for_app(self._app)
        await notifications.dispatch(
            recipient_id=event.followee_id,
            type=TYPE_FOLLOW,
            title=f"@{follower.nick} started following you",
            body="",
            target_type="profile",
            target_id=event.follower_id,
            data={"actor_nick": follower.nick},
        )


def register_handlers(app: FastAPI) -> None:
    handlers = RealtimeHandlers(app)
    bus = app.state.event_bus
    bus.subscribe(PostCreated, handlers.on_post_created)
    bus.subscribe(UserFollowed, handlers.on_user_followed)
