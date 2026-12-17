"""Unit of Work for follows."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from core.uow import SqlUnitOfWork
from ttylog.follows.repositories.follows import FollowRepository
from ttylog.follows.repositories.sql import SqlFollowRepository
from ttylog.profiles.public import ProfileLookup


class FollowsUoW(SqlUnitOfWork):
    follows: FollowRepository
    profiles: ProfileLookup

    def _init_repositories(self, session: AsyncSession) -> None:
        self.follows = SqlFollowRepository(session)
        self.profiles = ProfileLookup(session)
