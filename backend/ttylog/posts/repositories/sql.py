"""SQLAlchemy repository for posts, tags, and likes: ORM in, domain objects out."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ttylog.posts.domain import Post, extract_mentions, extract_tags
from ttylog.posts.errors import AlreadyLikedError
from ttylog.posts.models import PostLikeModel, PostModel, PostTagModel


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
            version=row.version,
            created_at=row.created_at,
            updated_at=row.updated_at,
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
            version=1,
            created_at=created_at,
            updated_at=created_at,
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
            version=row.version,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    async def update_body(
        self,
        *,
        seq_id: int,
        expected_version: int,
        body: str,
        tags: tuple[str, ...],
        updated_at: datetime,
    ) -> Post | None:
        stmt = (
            update(PostModel)
            .where(PostModel.seq_id == seq_id, PostModel.version == expected_version)
            .values(body=body, version=expected_version + 1, updated_at=updated_at)
        )
        res = await self._session.execute(stmt)
        if (res.rowcount or 0) == 0:
            return None

        await self._session.execute(delete(PostTagModel).where(PostTagModel.post_seq_id == seq_id))
        for tag in tags:
            self._session.add(PostTagModel(post_seq_id=seq_id, tag=tag))
        await self._session.flush()

        self._session.expire_all()
        return await self.get_by_seq_id(seq_id)

    async def delete(self, seq_id: int) -> bool:
        res = await self._session.execute(delete(PostModel).where(PostModel.seq_id == seq_id))
        return (res.rowcount or 0) > 0

    async def has_like(self, seq_id: int, user_id: UUID) -> bool:
        stmt = select(PostLikeModel.user_id).where(
            PostLikeModel.post_seq_id == seq_id,
            PostLikeModel.user_id == user_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none() is not None

    async def add_like(self, seq_id: int, user_id: UUID, created_at: datetime) -> int:
        self._session.add(PostLikeModel(post_seq_id=seq_id, user_id=user_id, created_at=created_at))
        try:
            await self._session.flush()
        except IntegrityError as exc:
            raise AlreadyLikedError(f"Already liked post #{seq_id}.") from exc
        return await self.count_likes(seq_id)

    async def remove_like(self, seq_id: int, user_id: UUID) -> tuple[bool, int]:
        res = await self._session.execute(
            delete(PostLikeModel).where(
                PostLikeModel.post_seq_id == seq_id,
                PostLikeModel.user_id == user_id,
            )
        )
        removed = (res.rowcount or 0) > 0
        count = await self.count_likes(seq_id)
        return removed, count

    async def count_likes(self, seq_id: int) -> int:
        stmt = select(func.count(PostLikeModel.user_id)).where(PostLikeModel.post_seq_id == seq_id)
        return int((await self._session.execute(stmt)).scalar_one() or 0)
