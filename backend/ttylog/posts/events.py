"""Domain events published by the posts module (IDs only)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class PostCreated:
    post_id: UUID
    seq_id: int
    author_id: UUID
    reply_to_seq_id: int | None
    reply_to_author_id: UUID | None
    mentioned_user_ids: tuple[UUID, ...]
