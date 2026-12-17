"""FastAPI dependency wiring for posts."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from core.db import SessionFactoryDep
from core.deps import EventCollectorDep
from ttylog.core.clock import SystemClock
from ttylog.posts.services.posts import PostService
from ttylog.posts.uow import PostsUoW


def get_post_service(
    factory: SessionFactoryDep,
    events: EventCollectorDep,
) -> PostService:
    return PostService(
        lambda: PostsUoW(factory),
        clock=SystemClock(),
        events=events,
    )


PostServiceDep = Annotated[PostService, Depends(get_post_service)]
