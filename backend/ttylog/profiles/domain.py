"""Pure domain objects and rules for BBS profiles."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from ttylog.profiles.errors import BioTooLongError, InvalidNickError, ReservedNickError

NICK_MIN_LEN = 2
NICK_MAX_LEN = 32
BIO_MAX_LEN = 280
_NICK_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])$")


@dataclass(frozen=True)
class Profile:
    user_id: UUID
    nick: str
    bio: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ProfileRef:
    user_id: UUID
    nick: str
    bio: str
    created_at: datetime


@dataclass(frozen=True)
class ProfileSummaryView:
    user_id: UUID
    nick: str
    bio: str
    created_at: datetime
    posts_count: int
    followers_count: int
    following_count: int
    is_following: bool


def normalize_nick(raw: str) -> str:
    value = raw.strip().lower()
    if value.startswith("@"):
        value = value[1:]
    return value


def validate_nick(raw: str, reserved: frozenset[str]) -> str:
    nick = normalize_nick(raw)
    if (
        len(nick) < NICK_MIN_LEN
        or len(nick) > NICK_MAX_LEN
        or "--" in nick
        or not _NICK_RE.match(nick)
    ):
        raise InvalidNickError(
            "Nick must be 2-32 chars, lowercase letters/digits/hyphens, DNS-safe."
        )
    if nick in reserved:
        raise ReservedNickError(f"Nick '{nick}' is reserved.")
    return nick


def validate_bio(raw: str) -> str:
    cleaned = raw.strip()
    if len(cleaned) > BIO_MAX_LEN:
        raise BioTooLongError(f"Bio must be at most {BIO_MAX_LEN} characters.")
    return cleaned


def nick_to_email(nick: str, email_domain: str) -> str:
    return f"{nick}@{email_domain}"
