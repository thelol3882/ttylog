"""Add composite index on ttylog_post_tags(tag, post_seq_id DESC) for tag feeds.

Revision ID: ttylog_0003
Revises: ttylog_0002
Create Date: 2026-12-18
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "ttylog_0003"
down_revision = "ttylog_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_ttylog_post_tags_tag_seq",
        "ttylog_post_tags",
        ["tag", sa.text("post_seq_id DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_ttylog_post_tags_tag_seq", table_name="ttylog_post_tags")
