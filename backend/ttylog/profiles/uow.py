"""Unit of Work for the profiles module."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from core.uow import SqlUnitOfWork
from ttylog.profiles.queries import ProfileQueries
from ttylog.profiles.repositories.profiles import ProfileRepository
from ttylog.profiles.repositories.sql import SqlProfileRepository


class ProfilesUoW(SqlUnitOfWork):
    profiles: ProfileRepository
    queries: ProfileQueries

    def _init_repositories(self, session: AsyncSession) -> None:
        self.profiles = SqlProfileRepository(session)
        self.queries = ProfileQueries(session)
