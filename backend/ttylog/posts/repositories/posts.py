"""Storage Protocol for posts."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from ttylog.posts.domain import Post


class PostRepository(Protocol):
    async def get_by_seq_id(self, seq_id: int) -> Post | None: ...
    async def add(
        self,
        *,
        post_id: UUID,
        author_id: UUID,
        body: str,
        tags: tuple[str, ...],
        reply_to_seq_id: int | None,
        created_at: datetime,
    ) -> Post: ...
