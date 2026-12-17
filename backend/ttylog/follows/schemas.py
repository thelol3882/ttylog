"""Request and response schemas for follows."""

from __future__ import annotations

from uuid import UUID

from core.schemas import BaseSchema


class FollowOut(BaseSchema):
    target_user_id: UUID
    target_nick: str
    following: bool
    followers_count: int
