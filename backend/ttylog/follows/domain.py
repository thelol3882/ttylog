"""Pure domain objects and rules for follows."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class Follow:
    follower_id: UUID
    followee_id: UUID
    created_at: datetime


@dataclass(frozen=True)
class FollowResult:
    target_user_id: UUID
    target_nick: str
    following: bool
    followers_count: int
