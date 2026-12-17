"""Public API of the posts module."""

from __future__ import annotations

from core.db import SessionFactory
from ttylog.posts.domain import PostView
from ttylog.posts.services.facade import PostsFacade
from ttylog.posts.uow import PostsUoW

__all__ = ["PostView", "PostsFacade", "build_posts_facade"]


def build_posts_facade(session_factory: SessionFactory) -> PostsFacade:
    return PostsFacade(lambda: PostsUoW(session_factory))
