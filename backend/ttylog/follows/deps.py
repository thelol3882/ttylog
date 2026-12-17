"""FastAPI dependency wiring for follows."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from core.db import SessionFactoryDep
from ttylog.core.clock import SystemClock
from ttylog.follows.services.follows import FollowService
from ttylog.follows.uow import FollowsUoW


def get_follow_service(
    request: Request,
    factory: SessionFactoryDep,
) -> FollowService:
    clock = SystemClock()
    nudge = getattr(request.app.state, "outbox_nudge", None)
    return FollowService(
        lambda: FollowsUoW(factory, clock=clock, on_commit_nudge=nudge),
        clock=clock,
    )


FollowServiceDep = Annotated[FollowService, Depends(get_follow_service)]
