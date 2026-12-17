"""SQLAlchemy repository for follows."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ttylog.follows.errors import AlreadyFollowingError
from ttylog.follows.models import FollowModel


class SqlFollowRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def exists(self, follower_id: UUID, followee_id: UUID) -> bool:
        stmt = select(FollowModel.follower_id).where(
            FollowModel.follower_id == follower_id,
            FollowModel.followee_id == followee_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none() is not None

    async def add(self, follower_id: UUID, followee_id: UUID, created_at: datetime) -> None:
        self._session.add(
            FollowModel(
                follower_id=follower_id,
                followee_id=followee_id,
                created_at=created_at,
            )
        )
        try:
            await self._session.flush()
        except IntegrityError as exc:
            raise AlreadyFollowingError("Already following this handle.") from exc

    async def remove(self, follower_id: UUID, followee_id: UUID) -> bool:
        stmt = delete(FollowModel).where(
            FollowModel.follower_id == follower_id,
            FollowModel.followee_id == followee_id,
        )
        res = await self._session.execute(stmt)
        return (res.rowcount or 0) > 0

    async def count_followers(self, user_id: UUID) -> int:
        stmt = select(func.count(FollowModel.follower_id)).where(
            FollowModel.followee_id == user_id
        )
        return int((await self._session.execute(stmt)).scalar_one() or 0)
