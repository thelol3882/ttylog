"""Read-only CQRS queries for profile screens (whois, me)."""

from __future__ import annotations

from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ttylog.profiles.domain import ProfileSummaryView
from ttylog.profiles.models import ProfileModel

# Lightweight table references keep read queries single-roundtrip without importing other modules.
_posts_tbl = sa.table("ttylog_posts", sa.column("id", sa.Uuid), sa.column("author_id", sa.Uuid))
_follows_tbl = sa.table(
    "ttylog_follows",
    sa.column("follower_id", sa.Uuid),
    sa.column("followee_id", sa.Uuid),
)


class ProfileQueries:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_summary_by_nick(
        self, nick: str, viewer_id: UUID | None
    ) -> ProfileSummaryView | None:
        return await self._get_summary(ProfileModel.nick == nick, viewer_id)

    async def get_summary_by_user_id(
        self, user_id: UUID, viewer_id: UUID | None
    ) -> ProfileSummaryView | None:
        return await self._get_summary(ProfileModel.user_id == user_id, viewer_id)

    async def _get_summary(
        self, criterion: sa.ColumnElement[bool], viewer_id: UUID | None
    ) -> ProfileSummaryView | None:
        posts_sq = (
            select(func.count(_posts_tbl.c.id))
            .where(_posts_tbl.c.author_id == ProfileModel.user_id)
            .scalar_subquery()
        )
        followers_sq = (
            select(func.count(_follows_tbl.c.follower_id))
            .where(_follows_tbl.c.followee_id == ProfileModel.user_id)
            .scalar_subquery()
        )
        following_sq = (
            select(func.count(_follows_tbl.c.followee_id))
            .where(_follows_tbl.c.follower_id == ProfileModel.user_id)
            .scalar_subquery()
        )
        if viewer_id is not None:
            is_following_expr = sa.exists(
                select(sa.literal(1)).where(
                    _follows_tbl.c.follower_id == viewer_id,
                    _follows_tbl.c.followee_id == ProfileModel.user_id,
                )
            )
        else:
            is_following_expr = sa.literal(False)

        stmt = select(
            ProfileModel.user_id,
            ProfileModel.nick,
            ProfileModel.bio,
            ProfileModel.created_at,
            posts_sq.label("posts_count"),
            followers_sq.label("followers_count"),
            following_sq.label("following_count"),
            is_following_expr.label("is_following"),
        ).where(criterion)

        row = (await self._session.execute(stmt)).one_or_none()
        if row is None:
            return None
        return ProfileSummaryView(
            user_id=row.user_id,
            nick=row.nick,
            bio=row.bio,
            created_at=row.created_at,
            posts_count=int(row.posts_count or 0),
            followers_count=int(row.followers_count or 0),
            following_count=int(row.following_count or 0),
            is_following=bool(row.is_following),
        )
