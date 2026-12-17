"""SQLAlchemy repository for profiles: ORM in, frozen domain objects out."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ttylog.profiles.domain import Profile
from ttylog.profiles.errors import NickTakenError
from ttylog.profiles.models import ProfileModel


def _to_domain(row: ProfileModel) -> Profile:
    return Profile(
        user_id=row.user_id,
        nick=row.nick,
        bio=row.bio,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class SqlProfileRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_user_id(self, user_id: UUID) -> Profile | None:
        row = await self._session.get(ProfileModel, user_id)
        return _to_domain(row) if row is not None else None

    async def get_by_nick(self, nick: str) -> Profile | None:
        stmt = select(ProfileModel).where(ProfileModel.nick == nick)
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return _to_domain(row) if row is not None else None

    async def get_by_nicks(self, nicks: Sequence[str]) -> list[Profile]:
        if not nicks:
            return []
        stmt = select(ProfileModel).where(ProfileModel.nick.in_(list(nicks)))
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_domain(r) for r in rows]

    async def get_by_user_ids(self, user_ids: Sequence[UUID]) -> list[Profile]:
        if not user_ids:
            return []
        stmt = select(ProfileModel).where(ProfileModel.user_id.in_(list(user_ids)))
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_domain(r) for r in rows]

    async def add(self, profile: Profile) -> Profile:
        row = ProfileModel(
            user_id=profile.user_id,
            nick=profile.nick,
            bio=profile.bio,
            created_at=profile.created_at,
            updated_at=profile.updated_at,
        )
        self._session.add(row)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            raise NickTakenError(f"Handle '@{profile.nick}' is already taken.") from exc
        return _to_domain(row)

    async def update_bio(
        self, user_id: UUID, bio: str, updated_at: datetime
    ) -> Profile | None:
        stmt = (
            update(ProfileModel)
            .where(ProfileModel.user_id == user_id)
            .values(bio=bio, updated_at=updated_at)
        )
        res = await self._session.execute(stmt)
        if (res.rowcount or 0) == 0:
            return None
        row = await self._session.get(ProfileModel, user_id)
        return _to_domain(row) if row is not None else None

    async def search_nicks(self, prefix: str, limit: int) -> list[str]:
        stmt = select(ProfileModel.nick).order_by(ProfileModel.nick.asc()).limit(limit)
        if prefix:
            stmt = stmt.where(ProfileModel.nick.startswith(prefix))
        return list((await self._session.execute(stmt)).scalars().all())
