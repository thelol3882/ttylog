"""PostsFacade: cross-module read entry point for realtime and ANSI rendering."""

from __future__ import annotations

from collections.abc import Callable

from ttylog.posts.domain import PostView
from ttylog.posts.uow import PostsUoW


class PostsFacade:
    def __init__(self, uow_factory: Callable[[], PostsUoW]) -> None:
        self._uow_factory = uow_factory

    async def get_post_view(self, seq_id: int) -> PostView | None:
        async with self._uow_factory() as uow:
            return await uow.queries.get_by_seq_id(seq_id)

    async def list_feed(
        self,
        *,
        tag: str | None = None,
        author_nick: str | None = None,
        limit: int = 20,
    ) -> list[PostView]:
        async with self._uow_factory() as uow:
            return await uow.queries.list_feed(
                tag=tag,
                author_nick=author_nick,
                limit=max(1, min(limit, 100)),
            )
