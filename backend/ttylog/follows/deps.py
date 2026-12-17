"""FastAPI dependency wiring for follows."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from core.db import SessionFactoryDep
from core.deps import EventCollectorDep
from ttylog.core.clock import SystemClock
from ttylog.follows.services.follows import FollowService
from ttylog.follows.uow import FollowsUoW


def get_follow_service(
    factory: SessionFactoryDep,
    events: EventCollectorDep,
) -> FollowService:
    return FollowService(
        lambda: FollowsUoW(factory),
        clock=SystemClock(),
        events=events,
    )


FollowServiceDep = Annotated[FollowService, Depends(get_follow_service)]
