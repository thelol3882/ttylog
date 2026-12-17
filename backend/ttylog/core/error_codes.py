"""Stable domain error codes shared between backend and frontend."""

from __future__ import annotations

from enum import StrEnum


class TtylogErrorCode(StrEnum):
    NICK_INVALID = "profiles.nick_invalid"
    NICK_RESERVED = "profiles.nick_reserved"
    NICK_TAKEN = "profiles.nick_taken"
    PROFILE_NOT_FOUND = "profiles.not_found"
    BIO_TOO_LONG = "profiles.bio_too_long"

    POST_NOT_FOUND = "posts.not_found"
    POST_EMPTY = "posts.empty"
    POST_TOO_LONG = "posts.too_long"
    POST_FORBIDDEN = "posts.forbidden"
    POST_VERSION_CONFLICT = "posts.version_conflict"
    ALREADY_LIKED = "posts.already_liked"
    NOT_LIKED = "posts.not_liked"

    CANNOT_FOLLOW_SELF = "follows.cannot_follow_self"
    ALREADY_FOLLOWING = "follows.already_following"
    NOT_FOLLOWING = "follows.not_following"
