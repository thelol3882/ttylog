"""ProfilesFacade: cross-module entry point running its own UoW."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from ttylog.profiles.domain import ProfileRef, ProfileSummaryView, normalize_nick
from ttylog.profiles.uow import ProfilesUoW


class ProfilesFacade:
    def __init__(self, uow_factory: Callable[[], ProfilesUoW]) -> None:
        self._uow_factory = uow_factory

    async def get_by_user_id(self, user_id: UUID) -> ProfileRef | None:
        async with self._uow_factory() as uow:
            profile = await uow.profiles.get_by_user_id(user_id)
        if profile is None:
            return None
        return ProfileRef(
            user_id=profile.user_id,
            nick=profile.nick,
            bio=profile.bio,
            created_at=profile.created_at,
        )

    async def get_by_nick(self, nick: str) -> ProfileRef | None:
        clean = normalize_nick(nick)
        async with self._uow_factory() as uow:
            profile = await uow.profiles.get_by_nick(clean)
        if profile is None:
            return None
        return ProfileRef(
            user_id=profile.user_id,
            nick=profile.nick,
            bio=profile.bio,
            created_at=profile.created_at,
        )

    async def get_summary_by_nick(
        self, nick: str, *, viewer_id: UUID | None = None
    ) -> ProfileSummaryView | None:
        clean = normalize_nick(nick)
        async with self._uow_factory() as uow:
            return await uow.queries.get_summary_by_nick(clean, viewer_id)
