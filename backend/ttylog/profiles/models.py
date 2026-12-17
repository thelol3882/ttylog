"""SQLAlchemy ORM model for ttylog_profiles (1:1 extension of auth_users)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from core.db import Base
from core.models import UTCDateTime


class ProfileModel(Base):
    __tablename__ = "ttylog_profiles"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("auth_users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    nick: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    bio: Mapped[str] = mapped_column(String(280), nullable=False, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
