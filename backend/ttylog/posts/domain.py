"""Pure domain objects and rules for BBS posts."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from ttylog.posts.errors import PostEmptyError, PostTooLongError

POST_MAX_LEN = 500
_TAG_RE = re.compile(r"(?<![a-zA-Z0-9_])#([a-zA-Z0-9][a-zA-Z0-9_-]{0,31})(?![a-zA-Z0-9_-])")
_MENTION_RE = re.compile(r"(?<![a-zA-Z0-9_])@([a-zA-Z0-9][a-zA-Z0-9-]{1,31})(?![a-zA-Z0-9_-])")


@dataclass(frozen=True)
class Post:
    seq_id: int
    id: UUID
    author_id: UUID
    body: str
    tags: tuple[str, ...]
    mentions: tuple[str, ...]
    reply_to_seq_id: int | None
    version: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class PostView:
    seq_id: int
    id: UUID
    author_id: UUID
    author_nick: str
    body: str
    tags: tuple[str, ...]
    mentions: tuple[str, ...]
    reply_to_seq_id: int | None
    reply_to_nick: str | None
    reply_count: int
    likes_count: int
    liked_by_me: bool
    version: int
    edited: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class LikeResult:
    post_seq_id: int
    liked: bool
    likes_count: int


@dataclass(frozen=True)
class TagStat:
    tag: str
    posts_count: int


def validate_post_body(raw: str) -> str:
    cleaned = raw.strip()
    if not cleaned:
        raise PostEmptyError("Post body cannot be empty.")
    if len(cleaned) > POST_MAX_LEN:
        raise PostTooLongError(f"Post must be at most {POST_MAX_LEN} characters.")
    return cleaned


def extract_tags(body: str) -> tuple[str, ...]:
    seen: dict[str, None] = {}
    for match in _TAG_RE.finditer(body):
        seen[match.group(1).lower()] = None
    return tuple(seen.keys())


def extract_mentions(body: str) -> tuple[str, ...]:
    seen: dict[str, None] = {}
    for match in _MENTION_RE.finditer(body):
        seen[match.group(1).lower()] = None
    return tuple(seen.keys())
