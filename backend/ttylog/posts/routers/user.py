"""HTTP endpoints for posts: feed, search, tags, create, edit, delete, reply, likes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from core.errors import UnauthorizedError
from core.permissions import CurrentActor, OptionalActor
from core.throttle import rate_limit
from ttylog.posts.deps import PostServiceDep
from ttylog.posts.domain import PostView
from ttylog.posts.schemas import (
    FeedOut,
    LikeOut,
    PostCreateIn,
    PostDeleteOut,
    PostEditIn,
    PostOut,
    TagStatOut,
)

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
        likes_count=view.likes_count,
        liked_by_me=view.liked_by_me,
        version=view.version,
        edited=view.edited,
        created_at=view.created_at,
        updated_at=view.updated_at,
    )


@router.get("/", response_model=FeedOut)
async def list_feed(
    service: PostServiceDep,
    actor: OptionalActor,
    tag: Annotated[str | None, Query(max_length=32)] = None,
    author: Annotated[str | None, Query(max_length=32)] = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
    following: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    before_seq_id: Annotated[int | None, Query(ge=1)] = None,
) -> FeedOut:
    if following and actor is None:
        raise UnauthorizedError("Authentication required for --following feed.")
    items = await service.feed(
        tag=tag,
        author_nick=author,
        query=q,
        following_only=following,
        viewer_id=actor.id if actor else None,
        limit=limit,
        before_seq_id=before_seq_id,
    )
    next_cursor = items[-1].seq_id if len(items) == limit else None
    return FeedOut(items=[_to_out(v) for v in items], next_before_seq_id=next_cursor)


@router.get("/tags/", response_model=list[TagStatOut])
async def trending_tags(
    service: PostServiceDep,
    hours: Annotated[int, Query(ge=0, le=720)] = 24,
    limit: Annotated[int, Query(ge=1, le=50)] = 15,
) -> list[TagStatOut]:
    stats = await service.trending_tags(hours=hours, limit=limit)
    return [TagStatOut(tag=s.tag, posts_count=s.posts_count) for s in stats]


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


@router.patch(
    "/{seq_id}/",
    response_model=PostOut,
    dependencies=[Depends(rate_limit("30/min", scope="bbs_post"))],
)
async def edit_post(
    seq_id: int,
    data: PostEditIn,
    actor: CurrentActor,
    service: PostServiceDep,
) -> PostOut:
    view = await service.edit_post(actor, seq_id=seq_id, body=data.body, version=data.version)
    return _to_out(view)


@router.delete(
    "/{seq_id}/",
    response_model=PostDeleteOut,
    dependencies=[Depends(rate_limit("30/min", scope="bbs_post"))],
)
async def delete_post(
    seq_id: int,
    actor: CurrentActor,
    service: PostServiceDep,
) -> PostDeleteOut:
    await service.delete_post(actor, seq_id=seq_id)
    return PostDeleteOut(deleted=True, seq_id=seq_id)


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


@router.post(
    "/{seq_id}/like/",
    response_model=LikeOut,
    status_code=201,
    dependencies=[Depends(rate_limit("60/min", scope="bbs_like"))],
)
async def like_post(
    seq_id: int,
    actor: CurrentActor,
    service: PostServiceDep,
) -> LikeOut:
    res = await service.like_post(actor, seq_id=seq_id)
    return LikeOut(post_seq_id=res.post_seq_id, liked=res.liked, likes_count=res.likes_count)


@router.delete(
    "/{seq_id}/like/",
    response_model=LikeOut,
    dependencies=[Depends(rate_limit("60/min", scope="bbs_like"))],
)
async def unlike_post(
    seq_id: int,
    actor: CurrentActor,
    service: PostServiceDep,
) -> LikeOut:
    res = await service.unlike_post(actor, seq_id=seq_id)
    return LikeOut(post_seq_id=res.post_seq_id, liked=res.liked, likes_count=res.likes_count)


@router.get("/{seq_id}/", response_model=PostOut)
async def get_post(
    seq_id: int,
    actor: OptionalActor,
    service: PostServiceDep,
) -> PostOut:
    return _to_out(await service.get_post(seq_id, viewer_id=actor.id if actor else None))


@router.get("/{seq_id}/replies/", response_model=list[PostOut])
async def list_replies(
    seq_id: int,
    actor: OptionalActor,
    service: PostServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[PostOut]:
    items = await service.list_replies(seq_id, viewer_id=actor.id if actor else None, limit=limit)
    return [_to_out(v) for v in items]
