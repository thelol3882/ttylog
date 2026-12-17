"""SQLAlchemy repository for posts: ORM in, domain objects out."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ttylog.posts.domain import Post, extract_mentions, extract_tags
from ttylog.posts.models import PostModel, PostTagModel


class SqlPostRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_seq_id(self, seq_id: int) -> Post | None:
        row = await self._session.get(PostModel, seq_id)
        if row is None:
            return None
        tag_stmt = select(PostTagModel.tag).where(PostTagModel.post_seq_id == row.seq_id)
        tags = tuple((await self._session.execute(tag_stmt)).scalars().all())
        return Post(
            seq_id=row.seq_id,
            id=row.id,
            author_id=row.author_id,
            body=row.body,
            tags=tags or extract_tags(row.body),
            mentions=extract_mentions(row.body),
            reply_to_seq_id=row.reply_to_seq_id,
            created_at=row.created_at,
        )

    async def add(
        self,
        *,
        post_id: UUID,
        author_id: UUID,
        body: str,
        tags: tuple[str, ...],
        reply_to_seq_id: int | None,
        created_at: datetime,
    ) -> Post:
        row = PostModel(
            id=post_id,
            author_id=author_id,
            body=body,
            reply_to_seq_id=reply_to_seq_id,
            created_at=created_at,
        )
        self._session.add(row)
        await self._session.flush()
        for tag in tags:
            self._session.add(PostTagModel(post_seq_id=row.seq_id, tag=tag))
        if tags:
            await self._session.flush()
        return Post(
            seq_id=row.seq_id,
            id=row.id,
            author_id=row.author_id,
            body=row.body,
            tags=tags,
            mentions=extract_mentions(row.body),
            reply_to_seq_id=row.reply_to_seq_id,
            created_at=row.created_at,
        )
