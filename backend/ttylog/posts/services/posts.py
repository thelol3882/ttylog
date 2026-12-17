"""PostService: creating, editing, deleting, liking, searching, and reading feeds."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from uuid import UUID

from core.models import uuid7
from core.permissions import Actor
from ttylog.core.clock import Clock
from ttylog.posts.domain import (
    LikeResult,
    PostView,
    TagStat,
    extract_mentions,
    extract_tags,
    validate_post_body,
)
from ttylog.posts.errors import (
    AlreadyLikedError,
    NotLikedError,
    PostForbiddenError,
    PostNotFoundError,
    PostVersionConflictError,
)
from ttylog.posts.events import PostCreated, PostLiked
from ttylog.posts.uow import PostsUoW


class PostService:
    def __init__(
        self,
        uow_factory: Callable[[], PostsUoW],
        *,
        clock: Clock,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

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
            mentioned_ids = tuple(p.user_id for p in mentioned_profiles if p.user_id != actor.id)

            saved = await uow.posts.add(
                post_id=post_id,
                author_id=actor.id,
                body=clean_body,
                tags=tags,
                reply_to_seq_id=reply_to_seq_id,
                created_at=now,
            )
            uow.publish(
                PostCreated(
                    post_id=saved.id,
                    seq_id=saved.seq_id,
                    author_id=actor.id,
                    reply_to_seq_id=saved.reply_to_seq_id,
                    reply_to_author_id=reply_to_author_id,
                    mentioned_user_ids=mentioned_ids,
                )
            )
            await uow.commit()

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
            likes_count=0,
            liked_by_me=False,
            version=saved.version,
            edited=False,
            created_at=saved.created_at,
            updated_at=saved.updated_at,
        )

    async def edit_post(
        self,
        actor: Actor,
        *,
        seq_id: int,
        body: str,
        version: int | None = None,
    ) -> PostView:
        clean_body = validate_post_body(body)
        tags = extract_tags(clean_body)
        now = self._clock.now()

        async with self._uow_factory() as uow:
            existing = await uow.posts.get_by_seq_id(seq_id)
            if existing is None:
                raise PostNotFoundError(f"Post #{seq_id} not found.")
            if existing.author_id != actor.id:
                raise PostForbiddenError("You can only edit your own posts.")
            expected_version = version if version is not None else existing.version
            updated = await uow.posts.update_body(
                seq_id=seq_id,
                expected_version=expected_version,
                body=clean_body,
                tags=tags,
                updated_at=now,
            )
            if updated is None:
                raise PostVersionConflictError(
                    f"Post #{seq_id} was modified concurrently (version mismatch)."
                )
            view = await uow.queries.get_by_seq_id(seq_id, viewer_id=actor.id)
            await uow.commit()
        if view is None:
            raise PostNotFoundError(f"Post #{seq_id} not found.")
        return view

    async def delete_post(self, actor: Actor, *, seq_id: int) -> None:
        async with self._uow_factory() as uow:
            existing = await uow.posts.get_by_seq_id(seq_id)
            if existing is None:
                raise PostNotFoundError(f"Post #{seq_id} not found.")
            if existing.author_id != actor.id and not actor.is_admin():
                raise PostForbiddenError("You can only delete your own posts.")
            await uow.posts.delete(seq_id)
            await uow.commit()

    async def like_post(self, actor: Actor, *, seq_id: int) -> LikeResult:
        now = self._clock.now()
        async with self._uow_factory() as uow:
            post = await uow.posts.get_by_seq_id(seq_id)
            if post is None:
                raise PostNotFoundError(f"Post #{seq_id} not found.")
            if await uow.posts.has_like(seq_id, actor.id):
                raise AlreadyLikedError(f"Already liked post #{seq_id}.")
            count = await uow.posts.add_like(seq_id, actor.id, now)
            if post.author_id != actor.id:
                uow.publish(
                    PostLiked(
                        post_id=post.id,
                        seq_id=post.seq_id,
                        actor_id=actor.id,
                        post_author_id=post.author_id,
                    )
                )
            await uow.commit()
        return LikeResult(post_seq_id=seq_id, liked=True, likes_count=count)

    async def unlike_post(self, actor: Actor, *, seq_id: int) -> LikeResult:
        async with self._uow_factory() as uow:
            post = await uow.posts.get_by_seq_id(seq_id)
            if post is None:
                raise PostNotFoundError(f"Post #{seq_id} not found.")
            removed, count = await uow.posts.remove_like(seq_id, actor.id)
            if not removed:
                raise NotLikedError(f"Post #{seq_id} is not liked.")
            await uow.commit()
        return LikeResult(post_seq_id=seq_id, liked=False, likes_count=count)

    async def feed(
        self,
        *,
        tag: str | None = None,
        author_nick: str | None = None,
        query: str | None = None,
        following_only: bool = False,
        viewer_id: UUID | None = None,
        limit: int = 20,
        before_seq_id: int | None = None,
    ) -> list[PostView]:
        capped = max(1, min(limit, 100))
        async with self._uow_factory() as uow:
            return await uow.queries.list_feed(
                tag=tag,
                author_nick=author_nick,
                query=query,
                following_only=following_only,
                viewer_id=viewer_id,
                limit=capped,
                before_seq_id=before_seq_id,
            )

    async def get_post(self, seq_id: int, *, viewer_id: UUID | None = None) -> PostView:
        async with self._uow_factory() as uow:
            view = await uow.queries.get_by_seq_id(seq_id, viewer_id=viewer_id)
        if view is None:
            raise PostNotFoundError(f"Post #{seq_id} not found.")
        return view

    async def list_replies(
        self, seq_id: int, *, viewer_id: UUID | None = None, limit: int = 50
    ) -> list[PostView]:
        capped = max(1, min(limit, 100))
        async with self._uow_factory() as uow:
            parent = await uow.queries.get_by_seq_id(seq_id)
            if parent is None:
                raise PostNotFoundError(f"Post #{seq_id} not found.")
            return await uow.queries.list_replies(seq_id, viewer_id=viewer_id, limit=capped)

    async def trending_tags(self, *, hours: int = 24, limit: int = 15) -> list[TagStat]:
        since = self._clock.now() - timedelta(hours=hours) if hours > 0 else None
        capped = max(1, min(limit, 50))
        async with self._uow_factory() as uow:
            return await uow.queries.trending_tags(since=since, limit=capped)
