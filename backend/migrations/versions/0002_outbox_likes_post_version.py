"""Add post versioning, post likes, and transactional outbox table.

Revision ID: ttylog_0002
Revises: ttylog_0001
Create Date: 2026-12-18
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "ttylog_0002"
down_revision = "ttylog_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ttylog_posts",
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
    )
    op.add_column(
        "ttylog_posts",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.execute("UPDATE ttylog_posts SET updated_at = created_at")

    op.create_table(
        "ttylog_post_likes",
        sa.Column("post_seq_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["post_seq_id"], ["ttylog_posts.seq_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["ttylog_profiles.user_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("post_seq_id", "user_id"),
    )
    op.create_index("ix_ttylog_post_likes_user_id", "ttylog_post_likes", ["user_id"], unique=False)

    op.create_table(
        "ttylog_outbox",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column(
            "payload",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ttylog_outbox_event_type", "ttylog_outbox", ["event_type"], unique=False)
    op.create_index("ix_ttylog_outbox_created_at", "ttylog_outbox", ["created_at"], unique=False)
    op.create_index(
        "ix_ttylog_outbox_next_attempt_at", "ttylog_outbox", ["next_attempt_at"], unique=False
    )
    op.create_index(
        "ix_ttylog_outbox_pending",
        "ttylog_outbox",
        ["processed_at", "failed_at", "next_attempt_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_ttylog_outbox_pending", table_name="ttylog_outbox")
    op.drop_index("ix_ttylog_outbox_next_attempt_at", table_name="ttylog_outbox")
    op.drop_index("ix_ttylog_outbox_created_at", table_name="ttylog_outbox")
    op.drop_index("ix_ttylog_outbox_event_type", table_name="ttylog_outbox")
    op.drop_table("ttylog_outbox")
    op.drop_index("ix_ttylog_post_likes_user_id", table_name="ttylog_post_likes")
    op.drop_table("ttylog_post_likes")
    op.drop_column("ttylog_posts", "updated_at")
    op.drop_column("ttylog_posts", "version")
