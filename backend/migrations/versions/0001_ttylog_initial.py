"""ttylog initial schema: profiles, posts, post_tags, follows.

Revision ID: ttylog_0001
Revises:
Create Date: 2026-12-18
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "ttylog_0001"
down_revision = None
branch_labels = ("ttylog",)
depends_on = ("auth_0001",)


def upgrade() -> None:
    op.create_table(
        "ttylog_profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("nick", sa.String(length=32), nullable=False),
        sa.Column("bio", sa.String(length=280), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["auth_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_index("ix_ttylog_profiles_nick", "ttylog_profiles", ["nick"], unique=True)

    op.create_table(
        "ttylog_posts",
        sa.Column("seq_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("body", sa.String(length=500), nullable=False),
        sa.Column("reply_to_seq_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["author_id"], ["ttylog_profiles.user_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reply_to_seq_id"], ["ttylog_posts.seq_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("seq_id"),
    )
    op.create_index("ix_ttylog_posts_id", "ttylog_posts", ["id"], unique=True)
    op.create_index("ix_ttylog_posts_author_id", "ttylog_posts", ["author_id"], unique=False)
    op.create_index("ix_ttylog_posts_reply_to_seq_id", "ttylog_posts", ["reply_to_seq_id"], unique=False)
    op.create_index("ix_ttylog_posts_created_at", "ttylog_posts", ["created_at"], unique=False)
    op.create_index(
        "ix_ttylog_posts_author_seq",
        "ttylog_posts",
        ["author_id", sa.text("seq_id DESC")],
        unique=False,
    )

    op.create_table(
        "ttylog_post_tags",
        sa.Column("post_seq_id", sa.Integer(), nullable=False),
        sa.Column("tag", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(["post_seq_id"], ["ttylog_posts.seq_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("post_seq_id", "tag"),
    )
    op.create_index("ix_ttylog_post_tags_tag", "ttylog_post_tags", ["tag"], unique=False)

    op.create_table(
        "ttylog_follows",
        sa.Column("follower_id", sa.Uuid(), nullable=False),
        sa.Column("followee_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("follower_id <> followee_id", name="ck_ttylog_follows_no_self"),
        sa.ForeignKeyConstraint(["follower_id"], ["ttylog_profiles.user_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["followee_id"], ["ttylog_profiles.user_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("follower_id", "followee_id"),
    )
    op.create_index("ix_ttylog_follows_followee_id", "ttylog_follows", ["followee_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_ttylog_follows_followee_id", table_name="ttylog_follows")
    op.drop_table("ttylog_follows")
    op.drop_index("ix_ttylog_post_tags_tag", table_name="ttylog_post_tags")
    op.drop_table("ttylog_post_tags")
    op.drop_index("ix_ttylog_posts_author_seq", table_name="ttylog_posts")
    op.drop_index("ix_ttylog_posts_created_at", table_name="ttylog_posts")
    op.drop_index("ix_ttylog_posts_reply_to_seq_id", table_name="ttylog_posts")
    op.drop_index("ix_ttylog_posts_author_id", table_name="ttylog_posts")
    op.drop_index("ix_ttylog_posts_id", table_name="ttylog_posts")
    op.drop_table("ttylog_posts")
    op.drop_index("ix_ttylog_profiles_nick", table_name="ttylog_profiles")
    op.drop_table("ttylog_profiles")
