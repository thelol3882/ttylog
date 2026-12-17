"""ORM models. Table and column names are Django's (`kit_*`), so a project can switch backends on the
same database.

`recipient_id` / `user_id` are plain UUID columns: this package does not own the users table, so it
declares no ForeignKey to it (Django had `ForeignKey(AUTH_USER_MODEL, CASCADE)`). The database
constraint of an adopted Django database keeps working untouched; on a fresh database add the FK in the
host's own migration if you want ON DELETE CASCADE (see README).
"""

from __future__ import annotations

import uuid
from datetime import datetime, time
from typing import Any

from sqlalchemy import Boolean, Index, Integer, SmallInteger, String, Text, Time, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from core.db import Base, JSONType
from core.models import BaseModel, UTCDateTime, utcnow, uuid7

#: `evidence` values. See `DeliveryAttempt` for the distinction.
EVIDENCE_HANDOFF = "handoff"
EVIDENCE_PROVIDER_CONFIRMED = "provider_confirmed"

#: Must equal `settings.web_push_scopes[0]` and the web package's `DEFAULT_PUSH_SCOPE`.
DEFAULT_PUSH_SCOPE = "default"


class Notification(BaseModel):
    """One dispatched notification for a single user: the inbox row and the delivery ledger's parent.

    ALWAYS written, whether or not the recipient wants it in their inbox (`in_app` decides inbox
    visibility, not row existence): every channel's ledger attaches to this row's id, and `dedup_key` /
    `group_key` need a row to exist before a decision about suppressing or coalescing it can be made.
    `type` carries no enum: a host's type catalogue must never become a migration dependency.
    """

    __tablename__ = "kit_notifications"

    recipient_id: Mapped[uuid.UUID] = mapped_column()
    type: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    # The resolved inbox decision, frozen at dispatch time (see class docstring).
    in_app: Mapped[bool] = mapped_column(Boolean, default=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    target_type: Mapped[str | None] = mapped_column(String(64), default=None)
    target_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    # `f"{type}:{fn(data)}:{bucket}"` - never a bare stable id (see registry._compose).
    dedup_key: Mapped[str | None] = mapped_column(String(128), default=None)
    group_key: Mapped[str | None] = mapped_column(String(128), default=None)
    group_count: Mapped[int] = mapped_column(Integer, default=1)
    # Language the title/body were rendered in - set once at dispatch.
    language: Mapped[str] = mapped_column(String(8), default="")

    def __repr__(self) -> str:
        return f"Notification({self.type}, to={self.recipient_id})"


Index("kit_notific_recipie_2804e5_idx", Notification.recipient_id, Notification.is_read, Notification.created_at.desc())
Index("kit_notific_target__805cc4_idx", Notification.target_type, Notification.target_id)
Index(
    "kit_notif_unread_idx",
    Notification.recipient_id,
    Notification.created_at.desc(),
    postgresql_where=text("is_read = false AND in_app = true"),
    sqlite_where=text("is_read = 0 AND in_app = 1"),
)
# Enforced in the database, not a SELECT-then-INSERT: under at-least-once delivery a re-delivered dispatch
# racing its own first attempt can only be closed by a real constraint. Partial on `dedup_key IS NOT NULL`.
Index(
    "kit_notif_dedup_uniq",
    Notification.recipient_id,
    Notification.dedup_key,
    unique=True,
    postgresql_where=text("dedup_key IS NOT NULL"),
    sqlite_where=text("dedup_key IS NOT NULL"),
)


class DeliveryAttempt(Base):
    """One row per `Ledger.record` call - the delivery ledger.

    A plain table (NOT `BaseModel`): it grows far faster than `Notification` and audit columns are dead
    weight on an append-only, system-written fact table.

    `notification_id` / `recipient_id` are plain UUIDs, NOT foreign keys: the dedup-suppression path
    writes a draft id that is deliberately not a row, and transactional sends record
    `notification_id=None`. Deleting a Notification does not cascade away its delivery evidence.

    `channel` and `disposition` carry no enum (a new channel must never need a migration; "in_app" is a
    name the channel registry REFUSES to register).

    `evidence` is THE HONESTY COLUMN: `disposition="delivered"` + `evidence="handoff"` means the TRANSPORT
    ACCEPTED the message, NOT that a human received it. `provider_confirmed` is reserved for a future
    webhook consumer and is written by nothing here.

    DEAD-LETTER STATE MACHINE: `RETRY` is the only non-terminal disposition. A row IS a dead letter iff
    `disposition == "failed" AND replayed_at IS NULL` (see `repositories`); there is deliberately no
    `is_terminal` / `dead_lettered_at` column that could drift from `disposition`.
    """

    __tablename__ = "kit_notification_delivery_attempts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    notification_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    recipient_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    channel: Mapped[str] = mapped_column(String(32))
    address_key: Mapped[str] = mapped_column(String(255), default="")
    attempt: Mapped[int] = mapped_column(SmallInteger)
    disposition: Mapped[str] = mapped_column(String(16))
    evidence: Mapped[str] = mapped_column(String(32), default=EVIDENCE_HANDOFF)
    provider_status: Mapped[str] = mapped_column(String(64), default="")
    retry_after_s: Mapped[int | None] = mapped_column(Integer, default=None)
    detail: Mapped[str] = mapped_column(String(64), default="")
    # The SAME instant the log line used - never a server default - so the log and the row agree.
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime)
    # The only non-derivable state column: whether/when this dead letter was replayed.
    replayed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)


Index("kit_notific_notific_3a30bc_idx", DeliveryAttempt.notification_id, DeliveryAttempt.channel)
Index("kit_notific_recipie_29edaa_idx", DeliveryAttempt.recipient_id, DeliveryAttempt.occurred_at.desc())
Index("kit_notific_occurre_3d3023_idx", DeliveryAttempt.occurred_at.desc())
Index(
    "kit_notif_deadletter_idx",
    DeliveryAttempt.channel,
    DeliveryAttempt.occurred_at.desc(),
    postgresql_where=text("disposition = 'failed' AND replayed_at IS NULL"),
    sqlite_where=text("disposition = 'failed' AND replayed_at IS NULL"),
)


class NotificationPreference(BaseModel):
    """Per-user notification settings - one row per user.

    A sparse `channels` override map (`{type: {channel: bool}}`, ONLY deviations from each channel's
    declared default), the per-channel kill switch `channel_master` (`{channel: bool}`, checked ahead of
    the per-type override) and the quiet-hours window (a local-wall-clock window during which a non-exempt
    channel is deferred, never dropped). Absence of a key at any level means no opinion; a user with no
    row resolves exactly as if every switch were at its declared default.
    """

    __tablename__ = "kit_notification_preferences"
    __table_args__ = (UniqueConstraint("user_id", name="kit_uniq_notif_pref_user"),)

    user_id: Mapped[uuid.UUID] = mapped_column()
    channels: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    channel_master: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    quiet_hours_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    quiet_hours_start: Mapped[time | None] = mapped_column(Time, default=None)
    quiet_hours_end: Mapped[time | None] = mapped_column(Time, default=None)
    # Defaulted from `settings.default_timezone` by the repository at creation time.
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    language: Mapped[str] = mapped_column(String(8), default="")


class WebPushSubscription(BaseModel):
    """One browser/device Web Push (RFC 8030/8291/8292) subscription.

    Uniqueness is GLOBAL on `address_key` (hence on `endpoint`), NOT `(user, endpoint)`: the endpoint is a
    browser-profile identity, not a user identity. If a profile changes hands the push service hands the
    new user the SAME endpoint, and a `(user, endpoint)` key would leave the previous owner's row alive
    (cross-account leak). Registration therefore REASSIGNS the row (`user` included).

    `scope` is an OPEN, host-defined shell label, stored (not derived at send time) so resolving it costs
    zero extra queries per fan-out. `endpoint` is bearer material (RFC 8030 §8.1/§8.5): never serialized,
    never logged, never in `__repr__`.
    """

    __tablename__ = "kit_web_push_subscriptions"
    __table_args__ = (UniqueConstraint("address_key", name="kit_uniq_webpush_address_key"),)

    user_id: Mapped[uuid.UUID] = mapped_column()
    # No index / unique on the raw text (unbounded URLs): `address_key` is THE uniqueness key.
    endpoint: Mapped[str] = mapped_column(Text)
    # sha256(endpoint)[:32]: the ledger key, the guard key, the forget_address argument and this row's identity.
    address_key: Mapped[str] = mapped_column(String(32))
    p256dh: Mapped[str] = mapped_column(String(128))
    auth: Mapped[str] = mapped_column(String(32))
    # RFC 8292 §4.2: a signing-key change invalidates every subscription, so remember which key each used.
    application_server_key: Mapped[str] = mapped_column(String(128))
    scope: Mapped[str] = mapped_column(String(32), default=DEFAULT_PUSH_SCOPE)
    user_agent: Mapped[str] = mapped_column(String(256), default="")
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    def __repr__(self) -> str:  # NEVER the endpoint - it is bearer material
        return f"WebPushSubscription(user={self.user_id}, key={self.address_key})"


Index("kit_webpush_user_idx", WebPushSubscription.user_id, WebPushSubscription.created_at.desc())
