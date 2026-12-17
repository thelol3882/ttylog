"""Domain events published by follows (IDs only)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class UserFollowed:
    follower_id: UUID
    followee_id: UUID


@dataclass(frozen=True)
class UserUnfollowed:
    follower_id: UUID
    followee_id: UUID
