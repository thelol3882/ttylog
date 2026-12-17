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
    async def update_body(
        self,
        *,
        seq_id: int,
        expected_version: int,
        body: str,
        tags: tuple[str, ...],
        updated_at: datetime,
    ) -> Post | None: ...
    async def delete(self, seq_id: int) -> bool: ...
    async def has_like(self, seq_id: int, user_id: UUID) -> bool: ...
    async def add_like(self, seq_id: int, user_id: UUID, created_at: datetime) -> int: ...
    async def remove_like(self, seq_id: int, user_id: UUID) -> tuple[bool, int]: ...
    async def count_likes(self, seq_id: int) -> int: ...
