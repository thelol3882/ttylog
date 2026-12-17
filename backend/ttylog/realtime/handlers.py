"""Framework-free outbox event handlers shared by the arq worker and inline test mode."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from core.db import SessionFactory
from notification_service.public import NotificationsFacade
from ttylog.posts.public import build_posts_facade
from ttylog.profiles.public import build_profiles_facade
from ttylog.realtime.notification_types import TYPE_FOLLOW, TYPE_LIKE, TYPE_MENTION, TYPE_REPLY

logger = logging.getLogger(__name__)

LIVE_FEED_GROUP = "feed_live"
LIVE_FEED_TOPIC = "feed.live"

type WsPushFn = Callable[..., Awaitable[bool]]


class OutboxHandlers:
    """Idempotent handlers invoked from the transactional outbox (zero FastAPI imports)."""

    def __init__(
        self,
        *,
        session_factory: SessionFactory,
        notifications: NotificationsFacade,
        push_to_group: WsPushFn,
    ) -> None:
        self._session_factory = session_factory
        self._notifications = notifications
        self._push_to_group = push_to_group

    async def dispatch(self, event_type: str, payload: dict[str, Any]) -> None:
        if event_type == "posts.post_created":
            await self.on_post_created(payload)
        elif event_type == "posts.post_liked":
            await self.on_post_liked(payload)
        elif event_type == "follows.user_followed":
            await self.on_user_followed(payload)
        elif event_type == "follows.user_unfollowed":
            return None
        else:
            logger.debug("outbox.unhandled_event", extra={"event_type": event_type})

    async def on_post_created(self, payload: dict[str, Any]) -> None:
        seq_id = int(payload["seq_id"])
        author_id = UUID(str(payload["author_id"]))
        reply_to_seq_id = (
            int(payload["reply_to_seq_id"]) if payload.get("reply_to_seq_id") is not None else None
        )
        reply_to_author_id = (
            UUID(str(payload["reply_to_author_id"]))
            if payload.get("reply_to_author_id") is not None
            else None
        )
        mentioned_user_ids = [UUID(str(uid)) for uid in payload.get("mentioned_user_ids") or ()]

        post = await build_posts_facade(self._session_factory).get_post_view(seq_id)
        if post is None:
            return

        ws_payload: dict[str, Any] = {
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
            "likes_count": post.likes_count,
            "liked_by_me": False,
            "version": post.version,
            "edited": post.edited,
            "created_at": post.created_at.isoformat(),
            "updated_at": post.updated_at.isoformat(),
        }
        await self._push_to_group(
            group_name=LIVE_FEED_GROUP,
            topic=LIVE_FEED_TOPIC,
            msg_type="post.created",
            data=ws_payload,
        )

        excerpt = post.body[:140]
        notified_ids = {author_id}

        if (
            reply_to_author_id is not None
            and reply_to_author_id not in notified_ids
            and reply_to_seq_id is not None
        ):
            notified_ids.add(reply_to_author_id)
            await self._notifications.dispatch(
                recipient_id=reply_to_author_id,
                type=TYPE_REPLY,
                title=f"@{post.author_nick} replied to #{reply_to_seq_id}",
                body=excerpt,
                target_type="post",
                target_id=post.id,
                dedup_key=f"reply:{post.id}:{reply_to_author_id}",
                data={
                    "actor_nick": post.author_nick,
                    "post_seq_id": post.seq_id,
                    "reply_to_seq_id": reply_to_seq_id,
                    "excerpt": excerpt,
                },
            )

        for mentioned_uid in mentioned_user_ids:
            if mentioned_uid in notified_ids:
                continue
            notified_ids.add(mentioned_uid)
            await self._notifications.dispatch(
                recipient_id=mentioned_uid,
                type=TYPE_MENTION,
                title=f"@{post.author_nick} mentioned you in #{post.seq_id}",
                body=excerpt,
                target_type="post",
                target_id=post.id,
                dedup_key=f"mention:{post.id}:{mentioned_uid}",
                data={
                    "actor_nick": post.author_nick,
                    "post_seq_id": post.seq_id,
                    "excerpt": excerpt,
                },
            )

    async def on_post_liked(self, payload: dict[str, Any]) -> None:
        seq_id = int(payload["seq_id"])
        post_id = UUID(str(payload["post_id"]))
        actor_id = UUID(str(payload["actor_id"]))
        post_author_id = UUID(str(payload["post_author_id"]))
        if actor_id == post_author_id:
            return
        liker = await build_profiles_facade(self._session_factory).get_by_user_id(actor_id)
        if liker is None:
            return
        await self._notifications.dispatch(
            recipient_id=post_author_id,
            type=TYPE_LIKE,
            title=f"@{liker.nick} liked post #{seq_id}",
            body="",
            target_type="post",
            target_id=post_id,
            dedup_key=f"like:{post_id}:{actor_id}",
            data={"actor_nick": liker.nick, "post_seq_id": seq_id},
        )

    async def on_user_followed(self, payload: dict[str, Any]) -> None:
        follower_id = UUID(str(payload["follower_id"]))
        followee_id = UUID(str(payload["followee_id"]))
        follower = await build_profiles_facade(self._session_factory).get_by_user_id(follower_id)
        if follower is None:
            return
        await self._notifications.dispatch(
            recipient_id=followee_id,
            type=TYPE_FOLLOW,
            title=f"@{follower.nick} started following you",
            body="",
            target_type="profile",
            target_id=follower_id,
            dedup_key=f"follow:{follower_id}:{followee_id}",
            data={"actor_nick": follower.nick},
        )
