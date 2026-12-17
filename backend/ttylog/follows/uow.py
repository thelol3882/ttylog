"""Unit of Work for follows (with transactional outbox)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ttylog.core.outbox import OutboxUnitOfWork
from ttylog.follows.repositories.follows import FollowRepository
from ttylog.follows.repositories.sql import SqlFollowRepository
from ttylog.profiles.public import ProfileLookup


class FollowsUoW(OutboxUnitOfWork):
    follows: FollowRepository
    profiles: ProfileLookup

    def _init_repositories(self, session: AsyncSession) -> None:
        self.follows = SqlFollowRepository(session)
        self.profiles = ProfileLookup(session)
