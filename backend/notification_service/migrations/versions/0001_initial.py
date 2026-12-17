"""notification_service initial schema (the Django `0001_initial`, same tables/columns/indexes).

Revision ID: notifications_0001
Revises: -
Branch: notifications

Adopting an existing Django database: every `CREATE` below is guarded (skipped when the table / index
already exists), so `alembic upgrade heads` is safe on a database Django already migrated; alternatively
`alembic stamp notifications_0001`. Foreign keys to the user table are deliberately NOT created here (this
package does not own it; Django's `ON DELETE CASCADE` FKs on an adopted database keep working, and a fresh
database can add its own in a host revision).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from core.db import JSONType

revision = "notifications_0001"
down_revision = None
branch_labels = ("notifications",)
depends_on = None


def _base_columns() -> list[sa.Column]:
    """`core.models.BaseModel`: id, created_at, updated_at, created_by, updated_by, version."""
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), server_default="0", nullable=False),
    ]


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _index_names(table: str) -> set[str]:
    return {ix["name"] for ix in sa.inspect(op.get_bind()).get_indexes(table)}


def _create_index(name: str, table: str, columns: list, **kw) -> None:
    if name not in _index_names(table):
        op.create_index(name, table, columns, **kw)


def upgrade() -> None:
    existing = _tables()

    if "kit_notifications" not in existing:
        op.create_table(
            "kit_notifications",
            *_base_columns(),
            sa.Column("recipient_id", sa.Uuid(), nullable=False),
            sa.Column("type", sa.String(64), nullable=False),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("data", JSONType, nullable=False),
            sa.Column("in_app", sa.Boolean(), nullable=False),
            sa.Column("is_read", sa.Boolean(), nullable=False),
            sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("target_type", sa.String(64), nullable=True),
            sa.Column("target_id", sa.Uuid(), nullable=True),
            sa.Column("dedup_key", sa.String(128), nullable=True),
            sa.Column("group_key", sa.String(128), nullable=True),
            sa.Column("group_count", sa.Integer(), nullable=False),
            sa.Column("language", sa.String(8), nullable=False),
            sa.PrimaryKeyConstraint("id", name="pk_kit_notifications"),
        )
    _create_index("ix_kit_notifications_type", "kit_notifications", ["type"])
    _create_index(
        "kit_notific_recipie_2804e5_idx", "kit_notifications", ["recipient_id", "is_read", sa.text("created_at DESC")]
    )
    _create_index("kit_notific_target__805cc4_idx", "kit_notifications", ["target_type", "target_id"])
    _create_index(
        "kit_notif_unread_idx",
        "kit_notifications",
        ["recipient_id", sa.text("created_at DESC")],
        postgresql_where=sa.text("is_read = false AND in_app = true"),
        sqlite_where=sa.text("is_read = 0 AND in_app = 1"),
    )
    # Enforced in the database: under at-least-once delivery only a real constraint closes the race.
    _create_index(
        "kit_notif_dedup_uniq",
        "kit_notifications",
        ["recipient_id", "dedup_key"],
        unique=True,
        postgresql_where=sa.text("dedup_key IS NOT NULL"),
        sqlite_where=sa.text("dedup_key IS NOT NULL"),
    )

    if "kit_notification_delivery_attempts" not in existing:
        op.create_table(
            "kit_notification_delivery_attempts",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("notification_id", sa.Uuid(), nullable=True),
            sa.Column("recipient_id", sa.Uuid(), nullable=True),
            sa.Column("channel", sa.String(32), nullable=False),
            sa.Column("address_key", sa.String(255), nullable=False),
            sa.Column("attempt", sa.SmallInteger(), nullable=False),
            sa.Column("disposition", sa.String(16), nullable=False),
            sa.Column("evidence", sa.String(32), nullable=False),
            sa.Column("provider_status", sa.String(64), nullable=False),
            sa.Column("retry_after_s", sa.Integer(), nullable=True),
            sa.Column("detail", sa.String(64), nullable=False),
            sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("replayed_at", sa.DateTime(timezone=True), nullable=True),
            sa.PrimaryKeyConstraint("id", name="pk_kit_notification_delivery_attempts"),
        )
    _create_index("kit_notific_notific_3a30bc_idx", "kit_notification_delivery_attempts", ["notification_id", "channel"])
    _create_index(
        "kit_notific_recipie_29edaa_idx", "kit_notification_delivery_attempts", ["recipient_id", sa.text("occurred_at DESC")]
    )
    _create_index("kit_notific_occurre_3d3023_idx", "kit_notification_delivery_attempts", [sa.text("occurred_at DESC")])
    _create_index(
        "kit_notif_deadletter_idx",
        "kit_notification_delivery_attempts",
        ["channel", sa.text("occurred_at DESC")],
        postgresql_where=sa.text("disposition = 'failed' AND replayed_at IS NULL"),
        sqlite_where=sa.text("disposition = 'failed' AND replayed_at IS NULL"),
    )

    if "kit_notification_preferences" not in existing:
        op.create_table(
            "kit_notification_preferences",
            *_base_columns(),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("channels", JSONType, nullable=False),
            sa.Column("channel_master", JSONType, nullable=False),
            sa.Column("quiet_hours_enabled", sa.Boolean(), nullable=False),
            sa.Column("quiet_hours_start", sa.Time(), nullable=True),
            sa.Column("quiet_hours_end", sa.Time(), nullable=True),
            sa.Column("timezone", sa.String(64), nullable=False),
            sa.Column("language", sa.String(8), nullable=False),
            sa.PrimaryKeyConstraint("id", name="pk_kit_notification_preferences"),
            sa.UniqueConstraint("user_id", name="kit_uniq_notif_pref_user"),
        )

    if "kit_web_push_subscriptions" not in existing:
        op.create_table(
            "kit_web_push_subscriptions",
            *_base_columns(),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("endpoint", sa.Text(), nullable=False),
            sa.Column("address_key", sa.String(32), nullable=False),
            sa.Column("p256dh", sa.String(128), nullable=False),
            sa.Column("auth", sa.String(32), nullable=False),
            sa.Column("application_server_key", sa.String(128), nullable=False),
            sa.Column("scope", sa.String(32), nullable=False),
            sa.Column("user_agent", sa.String(256), nullable=False),
            sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id", name="pk_kit_web_push_subscriptions"),
            sa.UniqueConstraint("address_key", name="kit_uniq_webpush_address_key"),
        )
    _create_index(
        "kit_webpush_user_idx", "kit_web_push_subscriptions", ["user_id", sa.text("created_at DESC")]
    )


def downgrade() -> None:
    for table in (
        "kit_web_push_subscriptions",
        "kit_notification_preferences",
        "kit_notification_delivery_attempts",
        "kit_notifications",
    ):
        op.drop_table(table)
