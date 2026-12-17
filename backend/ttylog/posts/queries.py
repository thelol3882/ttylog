"""Read-only CQRS queries for feeds, profile timelines, search, threads, and trending tags."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ttylog.posts.domain import PostView, TagStat, extract_mentions, extract_tags
from ttylog.posts.models import PostLikeModel, PostModel, PostTagModel

_profiles_tbl = sa.table(
    "ttylog_profiles",
    sa.column("user_id", sa.Uuid),
    sa.column("nick", sa.String),
)
_follows_tbl = sa.table(
    "ttylog_follows",
    sa.column("follower_id", sa.Uuid),
    sa.column("followee_id", sa.Uuid),
)


class PostQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _base_select(self, viewer_id: UUID | None) -> tuple[Any, Any]:
        author = _profiles_tbl.alias("author_profile")
        parent_post = sa.orm.aliased(PostModel, name="parent_post")
        parent_author = _profiles_tbl.alias("parent_author")
        reply_counter = sa.orm.aliased(PostModel, name="reply_counter")

        reply_count_sq = (
            select(func.count(reply_counter.seq_id))
            .where(reply_counter.reply_to_seq_id == PostModel.seq_id)
            .scalar_subquery()
        )
        likes_count_sq = (
            select(func.count(PostLikeModel.user_id))
            .where(PostLikeModel.post_seq_id == PostModel.seq_id)
            .scalar_subquery()
        )
        if viewer_id is not None:
            liked_by_me_expr = sa.exists(
                select(sa.literal(1)).where(
                    PostLikeModel.post_seq_id == PostModel.seq_id,
                    PostLikeModel.user_id == viewer_id,
                )
            )
        else:
            liked_by_me_expr = sa.literal(False)

        stmt = (
            select(
                PostModel.seq_id,
                PostModel.id,
                PostModel.author_id,
                author.c.nick.label("author_nick"),
                PostModel.body,
                PostModel.reply_to_seq_id,
                parent_author.c.nick.label("reply_to_nick"),
                reply_count_sq.label("reply_count"),
                likes_count_sq.label("likes_count"),
                liked_by_me_expr.label("liked_by_me"),
                PostModel.version,
                PostModel.created_at,
                PostModel.updated_at,
            )
            .join(author, author.c.user_id == PostModel.author_id)
            .outerjoin(parent_post, parent_post.seq_id == PostModel.reply_to_seq_id)
            .outerjoin(parent_author, parent_author.c.user_id == parent_post.author_id)
        )
        return stmt, author

    @staticmethod
    def _row_to_view(row: Any) -> PostView:
        return PostView(
            seq_id=row.seq_id,
            id=row.id,
            author_id=row.author_id,
            author_nick=row.author_nick,
            body=row.body,
            tags=extract_tags(row.body),
            mentions=extract_mentions(row.body),
            reply_to_seq_id=row.reply_to_seq_id,
            reply_to_nick=row.reply_to_nick,
            reply_count=int(row.reply_count or 0),
            likes_count=int(row.likes_count or 0),
            liked_by_me=bool(row.liked_by_me),
            version=int(row.version),
            edited=int(row.version) > 1,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    async def list_feed(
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
        stmt, author = self._base_select(viewer_id)

        if tag:
            clean_tag = tag.lstrip("#").strip().lower()
            stmt = stmt.join(PostTagModel, PostTagModel.post_seq_id == PostModel.seq_id).where(
                PostTagModel.tag == clean_tag
            )

        if author_nick:
            stmt = stmt.where(author.c.nick == author_nick.lstrip("@").strip().lower())

        if following_only and viewer_id is not None:
            followed_sq = select(_follows_tbl.c.followee_id).where(
                _follows_tbl.c.follower_id == viewer_id
            )
            stmt = stmt.where(
                sa.or_(PostModel.author_id.in_(followed_sq), PostModel.author_id == viewer_id)
            )

        if query:
            cleaned_q = query.strip()
            if cleaned_q:
                escaped_q = (
                    cleaned_q.replace("\\", "\\\\")
                    .replace("%", "\\%")
                    .replace("_", "\\_")
                )
                stmt = stmt.where(PostModel.body.ilike(f"%{escaped_q}%", escape="\\"))

        if before_seq_id is not None:
            stmt = stmt.where(PostModel.seq_id < before_seq_id)

        stmt = stmt.order_by(PostModel.seq_id.desc()).limit(limit)
        rows = (await self._session.execute(stmt)).all()
        return [self._row_to_view(r) for r in rows]

    async def get_by_seq_id(self, seq_id: int, *, viewer_id: UUID | None = None) -> PostView | None:
        stmt, _ = self._base_select(viewer_id)
        stmt = stmt.where(PostModel.seq_id == seq_id)
        row = (await self._session.execute(stmt)).one_or_none()
        return self._row_to_view(row) if row is not None else None

    async def list_replies(
        self, parent_seq_id: int, *, viewer_id: UUID | None = None, limit: int = 100
    ) -> list[PostView]:
        # Recursive CTE fetches the full descendant tree (up to depth 10) for nested threads.
        cte = (
            select(PostModel.seq_id, sa.literal(1).label("depth"))
            .where(PostModel.reply_to_seq_id == parent_seq_id)
            .cte(name="reply_tree", recursive=True)
        )
        child = sa.orm.aliased(PostModel, name="reply_child")
        cte = cte.union_all(
            select(child.seq_id, (cte.c.depth + 1).label("depth"))
            .join(cte, child.reply_to_seq_id == cte.c.seq_id)
            .where(cte.c.depth < 10)
        )

        stmt, _ = self._base_select(viewer_id)
        stmt = (
            stmt.join(cte, PostModel.seq_id == cte.c.seq_id)
            .order_by(PostModel.seq_id.asc())
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).all()
        return [self._row_to_view(r) for r in rows]

    async def trending_tags(
        self, *, since: datetime | None = None, limit: int = 15
    ) -> list[TagStat]:
        stmt = select(
            PostTagModel.tag,
            func.count(PostTagModel.post_seq_id).label("posts_count"),
        ).join(PostModel, PostModel.seq_id == PostTagModel.post_seq_id)
        if since is not None:
            stmt = stmt.where(PostModel.created_at >= since)
        stmt = (
            stmt.group_by(PostTagModel.tag)
            .order_by(sa.desc("posts_count"), PostTagModel.tag.asc())
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).all()
        return [TagStat(tag=row.tag, posts_count=int(row.posts_count)) for row in rows]
