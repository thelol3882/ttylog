"""Read-only CQRS queries for feeds, profile timelines, and post details."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ttylog.posts.domain import PostView, extract_mentions, extract_tags
from ttylog.posts.models import PostModel, PostTagModel

_profiles_tbl = sa.table(
    "ttylog_profiles",
    sa.column("user_id", sa.Uuid),
    sa.column("nick", sa.String),
)


class PostQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_feed(
        self,
        *,
        tag: str | None = None,
        author_nick: str | None = None,
        limit: int = 20,
        before_seq_id: int | None = None,
    ) -> list[PostView]:
        author = _profiles_tbl.alias("author_profile")
        parent_post = sa.orm.aliased(PostModel, name="parent_post")
        parent_author = _profiles_tbl.alias("parent_author")
        reply_counter = sa.orm.aliased(PostModel, name="reply_counter")

        reply_count_sq = (
            select(func.count(reply_counter.seq_id))
            .where(reply_counter.reply_to_seq_id == PostModel.seq_id)
            .scalar_subquery()
        )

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
                PostModel.created_at,
            )
            .join(author, author.c.user_id == PostModel.author_id)
            .outerjoin(parent_post, parent_post.seq_id == PostModel.reply_to_seq_id)
            .outerjoin(parent_author, parent_author.c.user_id == parent_post.author_id)
        )

        if tag:
            clean_tag = tag.lstrip("#").strip().lower()
            stmt = stmt.join(PostTagModel, PostTagModel.post_seq_id == PostModel.seq_id).where(
                PostTagModel.tag == clean_tag
            )

        if author_nick:
            stmt = stmt.where(author.c.nick == author_nick.lstrip("@").strip().lower())

        if before_seq_id is not None:
            stmt = stmt.where(PostModel.seq_id < before_seq_id)

        stmt = stmt.order_by(PostModel.seq_id.desc()).limit(limit)
        rows = (await self._session.execute(stmt)).all()
        return [
            PostView(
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
                created_at=row.created_at,
            )
            for row in rows
        ]

    async def get_by_seq_id(self, seq_id: int) -> PostView | None:
        author = _profiles_tbl.alias("author_profile")
        parent_post = sa.orm.aliased(PostModel, name="parent_post")
        parent_author = _profiles_tbl.alias("parent_author")
        reply_counter = sa.orm.aliased(PostModel, name="reply_counter")

        reply_count_sq = (
            select(func.count(reply_counter.seq_id))
            .where(reply_counter.reply_to_seq_id == PostModel.seq_id)
            .scalar_subquery()
        )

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
                PostModel.created_at,
            )
            .join(author, author.c.user_id == PostModel.author_id)
            .outerjoin(parent_post, parent_post.seq_id == PostModel.reply_to_seq_id)
            .outerjoin(parent_author, parent_author.c.user_id == parent_post.author_id)
            .where(PostModel.seq_id == seq_id)
        )
        row = (await self._session.execute(stmt)).one_or_none()
        if row is None:
            return None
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
            created_at=row.created_at,
        )

    async def list_replies(self, parent_seq_id: int, limit: int = 50) -> list[PostView]:
        author = _profiles_tbl.alias("author_profile")
        parent_post = sa.orm.aliased(PostModel, name="parent_post")
        parent_author = _profiles_tbl.alias("parent_author")
        reply_counter = sa.orm.aliased(PostModel, name="reply_counter")

        reply_count_sq = (
            select(func.count(reply_counter.seq_id))
            .where(reply_counter.reply_to_seq_id == PostModel.seq_id)
            .scalar_subquery()
        )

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
                PostModel.created_at,
            )
            .join(author, author.c.user_id == PostModel.author_id)
            .outerjoin(parent_post, parent_post.seq_id == PostModel.reply_to_seq_id)
            .outerjoin(parent_author, parent_author.c.user_id == parent_post.author_id)
            .where(PostModel.reply_to_seq_id == parent_seq_id)
            .order_by(PostModel.seq_id.asc())
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).all()
        return [
            PostView(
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
                created_at=row.created_at,
            )
            for row in rows
        ]
