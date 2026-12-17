"""Domain events published by the posts module (IDs only)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar
from uuid import UUID


@dataclass(frozen=True)
class PostCreated:
    OUTBOX_TYPE: ClassVar[str] = "posts.post_created"

    post_id: UUID
    seq_id: int
    author_id: UUID
    reply_to_seq_id: int | None
    reply_to_author_id: UUID | None
    mentioned_user_ids: tuple[UUID, ...]


@dataclass(frozen=True)
class PostLiked:
    OUTBOX_TYPE: ClassVar[str] = "posts.post_liked"

    post_id: UUID
    seq_id: int
    actor_id: UUID
    post_author_id: UUID
