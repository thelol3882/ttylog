"""Request and response schemas for posts."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field

from core.schemas import BaseSchema


class PostCreateIn(BaseSchema):
    body: Annotated[str, Field(min_length=1, max_length=500)]


class PostOut(BaseSchema):
    seq_id: int
    id: UUID
    author_id: UUID
    author_nick: str
    body: str
    tags: list[str]
    mentions: list[str]
    reply_to_seq_id: int | None
    reply_to_nick: str | None
    reply_count: int
    created_at: datetime


class FeedOut(BaseSchema):
    items: list[PostOut]
    next_before_seq_id: int | None
