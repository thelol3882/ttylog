"""FastAPI dependency wiring for posts."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from core.db import SessionFactoryDep
from ttylog.core.clock import SystemClock
from ttylog.posts.services.posts import PostService
from ttylog.posts.uow import PostsUoW


def get_post_service(
    request: Request,
    factory: SessionFactoryDep,
) -> PostService:
    clock = SystemClock()
    nudge = getattr(request.app.state, "outbox_nudge", None)
    return PostService(
        lambda: PostsUoW(factory, clock=clock, on_commit_nudge=nudge),
        clock=clock,
    )


PostServiceDep = Annotated[PostService, Depends(get_post_service)]
