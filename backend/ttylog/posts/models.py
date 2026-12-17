"""SQLAlchemy ORM models for posts, tags, and likes."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from core.db import Base
from core.models import UTCDateTime, uuid7


class PostModel(Base):
    __tablename__ = "ttylog_posts"

    seq_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[UUID] = mapped_column(default=uuid7, unique=True, index=True, nullable=False)
    author_id: Mapped[UUID] = mapped_column(
        ForeignKey("ttylog_profiles.user_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    body: Mapped[str] = mapped_column(String(500), nullable=False)
    reply_to_seq_id: Mapped[int | None] = mapped_column(
        ForeignKey("ttylog_posts.seq_id", ondelete="SET NULL"),
        index=True,
        nullable=True,
        default=None,
    )
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class PostTagModel(Base):
    __tablename__ = "ttylog_post_tags"

    post_seq_id: Mapped[int] = mapped_column(
        ForeignKey("ttylog_posts.seq_id", ondelete="CASCADE"),
        primary_key=True,
    )
    tag: Mapped[str] = mapped_column(String(32), primary_key=True, index=True)


class PostLikeModel(Base):
    __tablename__ = "ttylog_post_likes"

    post_seq_id: Mapped[int] = mapped_column(
        ForeignKey("ttylog_posts.seq_id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("ttylog_profiles.user_id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


Index("ix_ttylog_posts_author_seq", PostModel.author_id, PostModel.seq_id.desc())
