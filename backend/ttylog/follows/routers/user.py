"""HTTP endpoints for follows: follow and unfollow."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from core.permissions import CurrentActor
from core.throttle import rate_limit
from ttylog.follows.deps import FollowServiceDep
from ttylog.follows.schemas import FollowOut

router = APIRouter(tags=["follows"])


@router.post(
    "/{nick}/",
    response_model=FollowOut,
    status_code=201,
    dependencies=[Depends(rate_limit("60/min", scope="bbs_follow"))],
)
async def follow_user(
    nick: str,
    actor: CurrentActor,
    service: FollowServiceDep,
) -> FollowOut:
    res = await service.follow(actor, target_nick=nick)
    return FollowOut(
        target_user_id=res.target_user_id,
        target_nick=res.target_nick,
        following=res.following,
        followers_count=res.followers_count,
    )


@router.delete(
    "/{nick}/",
    response_model=FollowOut,
    dependencies=[Depends(rate_limit("60/min", scope="bbs_follow"))],
)
async def unfollow_user(
    nick: str,
    actor: CurrentActor,
    service: FollowServiceDep,
) -> FollowOut:
    res = await service.unfollow(actor, target_nick=nick)
    return FollowOut(
        target_user_id=res.target_user_id,
        target_nick=res.target_nick,
        following=res.following,
        followers_count=res.followers_count,
    )
