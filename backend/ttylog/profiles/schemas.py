"""Request and response schemas for profiles."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field

from core.schemas import BaseSchema


class RegisterIn(BaseSchema):
    nick: Annotated[str, Field(min_length=2, max_length=32)]
    password: Annotated[str, Field(min_length=1, max_length=128)]
    bio: Annotated[str, Field(default="", max_length=280)]


class BioUpdateIn(BaseSchema):
    bio: Annotated[str, Field(max_length=280)]


class ProfileOut(BaseSchema):
    user_id: UUID
    nick: str
    bio: str
    created_at: datetime
    subdomain_url: str


class RegisterOut(BaseSchema):
    profile: ProfileOut
    email: str


class WhoisOut(BaseSchema):
    user_id: UUID
    nick: str
    bio: str
    created_at: datetime
    posts_count: int
    followers_count: int
    following_count: int
    is_following: bool
    subdomain_url: str


class NickListOut(BaseSchema):
    nicks: list[str]
