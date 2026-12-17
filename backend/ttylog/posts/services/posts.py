"""PostService: creating posts, replying, and reading feeds."""

from __future__ import annotations

from collections.abc import Callable

from core.events import EventPublisher
from core.models import uuid7
from core.permissions import Actor
from ttylog.core.clock import Clock
from ttylog.posts.domain import (
    PostView,
    extract_mentions,
    extract_tags,
    validate_post_body,
)
from ttylog.posts.errors import PostNotFoundError
from ttylog.posts.events import PostCreated
from ttylog.posts.uow import PostsUoW


class PostService:
    def __init__(
        self,
        uow_factory: Callable[[], PostsUoW],
        *,
        clock: Clock,
        events: EventPublisher,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._events = events

    async def create_post(
        self,
        actor: Actor,
        *,
        body: str,
        reply_to_seq_id: int | None = None,
    ) -> PostView:
        clean_body = validate_post_body(body)
        tags = extract_tags(clean_body)
        mentions = extract_mentions(clean_body)
        now = self._clock.now()
        post_id = uuid7()

        reply_to_author_id = None
        reply_to_nick = None

        async with self._uow_factory() as uow:
            author_profile = await uow.profiles.get_by_user_id(actor.id)
            if author_profile is None:
                raise PostNotFoundError("Author profile not found.")

            if reply_to_seq_id is not None:
                parent = await uow.posts.get_by_seq_id(reply_to_seq_id)
                if parent is None:
                    raise PostNotFoundError(f"Post #{reply_to_seq_id} not found.")
                reply_to_author_id = parent.author_id
                parent_author = await uow.profiles.get_by_user_id(parent.author_id)
                reply_to_nick = parent_author.nick if parent_author else None

            mentioned_profiles = await uow.profiles.get_by_nicks(mentions) if mentions else []
            mentioned_ids = tuple(
                p.user_id for p in mentioned_profiles if p.user_id != actor.id
            )

            saved = await uow.posts.add(
                post_id=post_id,
                author_id=actor.id,
                body=clean_body,
                tags=tags,
                reply_to_seq_id=reply_to_seq_id,
                created_at=now,
            )
            await uow.commit()

        self._events.publish(
            PostCreated(
                post_id=saved.id,
                seq_id=saved.seq_id,
                author_id=actor.id,
                reply_to_seq_id=saved.reply_to_seq_id,
                reply_to_author_id=reply_to_author_id,
                mentioned_user_ids=mentioned_ids,
            )
        )

        return PostView(
            seq_id=saved.seq_id,
            id=saved.id,
            author_id=saved.author_id,
            author_nick=author_profile.nick,
            body=saved.body,
            tags=saved.tags,
            mentions=saved.mentions,
            reply_to_seq_id=saved.reply_to_seq_id,
            reply_to_nick=reply_to_nick,
            reply_count=0,
            created_at=saved.created_at,
        )

    async def feed(
        self,
        *,
        tag: str | None = None,
        author_nick: str | None = None,
        limit: int = 20,
        before_seq_id: int | None = None,
    ) -> list[PostView]:
        capped = max(1, min(limit, 100))
        async with self._uow_factory() as uow:
            return await uow.queries.list_feed(
                tag=tag,
                author_nick=author_nick,
                limit=capped,
                before_seq_id=before_seq_id,
            )

    async def get_post(self, seq_id: int) -> PostView:
        async with self._uow_factory() as uow:
            view = await uow.queries.get_by_seq_id(seq_id)
        if view is None:
            raise PostNotFoundError(f"Post #{seq_id} not found.")
        return view

    async def list_replies(self, seq_id: int, *, limit: int = 50) -> list[PostView]:
        capped = max(1, min(limit, 100))
        async with self._uow_factory() as uow:
            parent = await uow.queries.get_by_seq_id(seq_id)
            if parent is None:
                raise PostNotFoundError(f"Post #{seq_id} not found.")
            return await uow.queries.list_replies(seq_id, limit=capped)
