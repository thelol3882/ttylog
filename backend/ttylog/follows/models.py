"""SQLAlchemy ORM model for ttylog_follows."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from core.db import Base
from core.models import UTCDateTime


class FollowModel(Base):
    __tablename__ = "ttylog_follows"
    __table_args__ = (
        CheckConstraint("follower_id <> followee_id", name="ck_ttylog_follows_no_self"),
    )

    follower_id: Mapped[UUID] = mapped_column(
        ForeignKey("ttylog_profiles.user_id", ondelete="CASCADE"),
        primary_key=True,
    )
    followee_id: Mapped[UUID] = mapped_column(
        ForeignKey("ttylog_profiles.user_id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
