"""FollowService: follow and unfollow handles."""

from __future__ import annotations

from collections.abc import Callable

from core.events import EventPublisher
from core.permissions import Actor
from ttylog.core.clock import Clock
from ttylog.follows.domain import FollowResult
from ttylog.follows.errors import (
    AlreadyFollowingError,
    CannotFollowSelfError,
    FollowTargetNotFoundError,
    NotFollowingError,
)
from ttylog.follows.events import UserFollowed, UserUnfollowed
from ttylog.follows.uow import FollowsUoW
from ttylog.profiles.public import normalize_nick


class FollowService:
    def __init__(
        self,
        uow_factory: Callable[[], FollowsUoW],
        *,
        clock: Clock,
        events: EventPublisher,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._events = events

    async def follow(self, actor: Actor, *, target_nick: str) -> FollowResult:
        clean_nick = normalize_nick(target_nick)
        now = self._clock.now()
        async with self._uow_factory() as uow:
            target = await uow.profiles.get_by_nick(clean_nick)
            if target is None:
                raise FollowTargetNotFoundError(f"Handle '@{clean_nick}' not found.")
            if target.user_id == actor.id:
                raise CannotFollowSelfError("You cannot follow yourself.")
            if await uow.follows.exists(actor.id, target.user_id):
                raise AlreadyFollowingError(f"Already following '@{target.nick}'.")
            await uow.follows.add(actor.id, target.user_id, now)
            count = await uow.follows.count_followers(target.user_id)
            await uow.commit()

        self._events.publish(UserFollowed(follower_id=actor.id, followee_id=target.user_id))
        return FollowResult(
            target_user_id=target.user_id,
            target_nick=target.nick,
            following=True,
            followers_count=count,
        )

    async def unfollow(self, actor: Actor, *, target_nick: str) -> FollowResult:
        clean_nick = normalize_nick(target_nick)
        async with self._uow_factory() as uow:
            target = await uow.profiles.get_by_nick(clean_nick)
            if target is None:
                raise FollowTargetNotFoundError(f"Handle '@{clean_nick}' not found.")
            if target.user_id == actor.id:
                raise CannotFollowSelfError("You cannot unfollow yourself.")
            removed = await uow.follows.remove(actor.id, target.user_id)
            if not removed:
                raise NotFollowingError(f"Not following '@{target.nick}'.")
            count = await uow.follows.count_followers(target.user_id)
            await uow.commit()

        self._events.publish(UserUnfollowed(follower_id=actor.id, followee_id=target.user_id))
        return FollowResult(
            target_user_id=target.user_id,
            target_nick=target.nick,
            following=False,
            followers_count=count,
        )
