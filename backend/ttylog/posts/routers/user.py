"""HTTP endpoints for posts: feed, create post, reply, detail."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from core.permissions import CurrentActor
from core.throttle import rate_limit
from ttylog.posts.deps import PostServiceDep
from ttylog.posts.domain import PostView
from ttylog.posts.schemas import FeedOut, PostCreateIn, PostOut

router = APIRouter(tags=["posts"])


def _to_out(view: PostView) -> PostOut:
    return PostOut(
        seq_id=view.seq_id,
        id=view.id,
        author_id=view.author_id,
        author_nick=view.author_nick,
        body=view.body,
        tags=list(view.tags),
        mentions=list(view.mentions),
        reply_to_seq_id=view.reply_to_seq_id,
        reply_to_nick=view.reply_to_nick,
        reply_count=view.reply_count,
        created_at=view.created_at,
    )


@router.get("/", response_model=FeedOut)
async def list_feed(
    service: PostServiceDep,
    tag: Annotated[str | None, Query(max_length=32)] = None,
    author: Annotated[str | None, Query(max_length=32)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    before_seq_id: Annotated[int | None, Query(ge=1)] = None,
) -> FeedOut:
    items = await service.feed(
        tag=tag,
        author_nick=author,
        limit=limit,
        before_seq_id=before_seq_id,
    )
    next_cursor = items[-1].seq_id if len(items) == limit else None
    return FeedOut(items=[_to_out(v) for v in items], next_before_seq_id=next_cursor)


@router.post(
    "/",
    response_model=PostOut,
    status_code=201,
    dependencies=[Depends(rate_limit("30/min", scope="bbs_post"))],
)
async def create_post(
    data: PostCreateIn,
    actor: CurrentActor,
    service: PostServiceDep,
) -> PostOut:
    view = await service.create_post(actor, body=data.body)
    return _to_out(view)


@router.post(
    "/{seq_id}/reply/",
    response_model=PostOut,
    status_code=201,
    dependencies=[Depends(rate_limit("30/min", scope="bbs_post"))],
)
async def reply_to_post(
    seq_id: int,
    data: PostCreateIn,
    actor: CurrentActor,
    service: PostServiceDep,
) -> PostOut:
    view = await service.create_post(actor, body=data.body, reply_to_seq_id=seq_id)
    return _to_out(view)


@router.get("/{seq_id}/", response_model=PostOut)
async def get_post(
    seq_id: int,
    service: PostServiceDep,
) -> PostOut:
    return _to_out(await service.get_post(seq_id))


@router.get("/{seq_id}/replies/", response_model=list[PostOut])
async def list_replies(
    seq_id: int,
    service: PostServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[PostOut]:
    items = await service.list_replies(seq_id, limit=limit)
    return [_to_out(v) for v in items]
