"""Unit of Work for the posts module (with transactional outbox)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ttylog.core.outbox import OutboxUnitOfWork
from ttylog.posts.queries import PostQueries
from ttylog.posts.repositories.posts import PostRepository
from ttylog.posts.repositories.sql import SqlPostRepository
from ttylog.profiles.public import ProfileLookup


class PostsUoW(OutboxUnitOfWork):
    posts: PostRepository
    queries: PostQueries
    profiles: ProfileLookup

    def _init_repositories(self, session: AsyncSession) -> None:
        self.posts = SqlPostRepository(session)
        self.queries = PostQueries(session)
        self.profiles = ProfileLookup(session)
