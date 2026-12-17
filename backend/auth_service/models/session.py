"""Sessions and the refresh-token ledger."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from core.models import BaseModel, UTCDateTime, utcnow, uuid7

from auth_service.constants import REFRESH_RECORD_STATUS_ACTIVE
from auth_service.models.types import IPAddress


class Session(BaseModel):
    """Active client session backed by a refresh-token JTI.

    One row per ``(user, refresh_jti)``. ``session_family_id`` groups every JTI in a rotation
    chain; on reuse of a consumed JTI every active row of the family is revoked.
    ``absolute_expiry`` caps the whole chain (set once at login, never advanced by rotation).
    """

    __tablename__ = "auth_sessions"
    __table_args__ = (
        Index("ix_auth_sessions_user_id_is_active", "user_id", "is_active"),
        Index("ix_auth_sessions_session_family_id_is_active", "session_family_id", "is_active"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("auth_users.id", ondelete="CASCADE"), index=True)
    refresh_token_jti: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    session_family_id: Mapped[uuid.UUID] = mapped_column(default=uuid7, index=True)

    device_type: Mapped[str] = mapped_column(String(32), default="")
    browser: Mapped[str] = mapped_column(String(64), default="")
    browser_version: Mapped[str] = mapped_column(String(64), default="")
    os: Mapped[str] = mapped_column(String(64), default="")
    os_version: Mapped[str] = mapped_column(String(64), default="")
    ip_address: Mapped[str | None] = mapped_column(IPAddress, default=None)

    # Coarse location (ISO 3166-1 alpha-2 / city), filled off the login path by the geo
    # enrichment subscriber; NULL = unknown.
    country: Mapped[str | None] = mapped_column(String(2), default=None)
    city: Mapped[str | None] = mapped_column(String(128), default=None)

    last_activity: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    absolute_expiry: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    revoke_reason: Mapped[str] = mapped_column(String(64), default="")


class RefreshTokenRecord(BaseModel):
    """DB-authoritative ledger entry for every refresh token in a rotation chain.

    ``active`` -> ``consumed`` on rotation; ``active``/``consumed`` -> ``revoked`` on reuse
    detection / family revocation / logout / password mutation. This table (not Redis, not a
    separate blacklist) is the correctness layer for rotation and theft detection.
    """

    __tablename__ = "auth_refresh_token_records"
    __table_args__ = (
        Index("ix_auth_refresh_token_records_session_family_id_status", "session_family_id", "status"),
        Index("ix_auth_refresh_token_records_user_id_status", "user_id", "status"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("auth_users.id", ondelete="CASCADE"), index=True)
    jti: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    # SHA-256 hex of the raw refresh token: a JTI-independent lookup path (NULL on legacy rows).
    refresh_token_hash: Mapped[str | None] = mapped_column(String(64), index=True, default=None)
    session_family_id: Mapped[uuid.UUID] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(String(16), default=REFRESH_RECORD_STATUS_ACTIVE, index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
