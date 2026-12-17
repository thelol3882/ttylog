"""Domain events published by follows (IDs only)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar
from uuid import UUID


@dataclass(frozen=True)
class UserFollowed:
    OUTBOX_TYPE: ClassVar[str] = "follows.user_followed"

    follower_id: UUID
    followee_id: UUID


@dataclass(frozen=True)
class UserUnfollowed:
    OUTBOX_TYPE: ClassVar[str] = "follows.user_unfollowed"

    follower_id: UUID
    followee_id: UUID
