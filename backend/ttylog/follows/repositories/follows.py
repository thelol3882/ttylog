"""Storage Protocol for follows."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID


class FollowRepository(Protocol):
    async def exists(self, follower_id: UUID, followee_id: UUID) -> bool: ...
    async def add(self, follower_id: UUID, followee_id: UUID, created_at: datetime) -> None: ...
    async def remove(self, follower_id: UUID, followee_id: UUID) -> bool: ...
    async def count_followers(self, user_id: UUID) -> int: ...
