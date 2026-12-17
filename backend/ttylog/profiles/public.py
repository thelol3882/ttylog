"""Public API of the profiles module — the ONLY import allowed from other domain modules."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from core.db import SessionFactory
from ttylog.profiles.domain import ProfileRef, ProfileSummaryView, normalize_nick
from ttylog.profiles.repositories.sql import SqlProfileRepository
from ttylog.profiles.services.facade import ProfilesFacade
from ttylog.profiles.uow import ProfilesUoW

__all__ = [
    "ProfileLookup",
    "ProfileRef",
    "ProfileSummaryView",
    "ProfilesFacade",
    "build_profiles_facade",
    "normalize_nick",
]


class ProfileLookup:
    """Read port attached inside another module's UoW on the caller's session."""

    def __init__(self, session: AsyncSession) -> None:
        self._repo = SqlProfileRepository(session)

    async def get_by_user_id(self, user_id: UUID) -> ProfileRef | None:
        p = await self._repo.get_by_user_id(user_id)
        if p is None:
            return None
        return ProfileRef(user_id=p.user_id, nick=p.nick, bio=p.bio, created_at=p.created_at)

    async def get_by_nick(self, nick: str) -> ProfileRef | None:
        p = await self._repo.get_by_nick(normalize_nick(nick))
        if p is None:
            return None
        return ProfileRef(user_id=p.user_id, nick=p.nick, bio=p.bio, created_at=p.created_at)

    async def get_by_nicks(self, nicks: Sequence[str]) -> list[ProfileRef]:
        cleaned = [normalize_nick(n) for n in nicks if n.strip()]
        rows = await self._repo.get_by_nicks(cleaned)
        return [
            ProfileRef(user_id=p.user_id, nick=p.nick, bio=p.bio, created_at=p.created_at)
            for p in rows
        ]

    async def get_by_user_ids(self, user_ids: Sequence[UUID]) -> dict[UUID, ProfileRef]:
        rows = await self._repo.get_by_user_ids(user_ids)
        return {
            p.user_id: ProfileRef(
                user_id=p.user_id, nick=p.nick, bio=p.bio, created_at=p.created_at
            )
            for p in rows
        }


def build_profiles_facade(session_factory: SessionFactory) -> ProfilesFacade:
    return ProfilesFacade(lambda: ProfilesUoW(session_factory))
