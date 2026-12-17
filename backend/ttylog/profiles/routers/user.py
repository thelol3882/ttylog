"""HTTP endpoints for profiles: register, me, bio, whois, nick autocomplete."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from core.permissions import CurrentActor, OptionalActor
from core.throttle import rate_limit
from ttylog.profiles.deps import ProfileServiceDep, SettingsDep
from ttylog.profiles.schemas import (
    BioUpdateIn,
    NickListOut,
    ProfileOut,
    RegisterIn,
    RegisterOut,
    WhoisOut,
)
from ttylog.profiles.services.profiles import profile_subdomain_url

router = APIRouter(tags=["profiles"])


@router.post(
    "/register/",
    response_model=RegisterOut,
    status_code=201,
    dependencies=[Depends(rate_limit("10/min", scope="bbs_register", by="ip"))],
)
async def register(
    data: RegisterIn,
    service: ProfileServiceDep,
    settings: SettingsDep,
) -> RegisterOut:
    profile, email = await service.register(nick=data.nick, password=data.password, bio=data.bio)
    return RegisterOut(
        profile=ProfileOut(
            user_id=profile.user_id,
            nick=profile.nick,
            bio=profile.bio,
            created_at=profile.created_at,
            subdomain_url=profile_subdomain_url(profile.nick, settings),
        ),
        email=email,
    )


@router.get("/me/", response_model=WhoisOut)
async def me(
    actor: CurrentActor,
    service: ProfileServiceDep,
    settings: SettingsDep,
) -> WhoisOut:
    summary = await service.get_me(actor)
    return WhoisOut(
        user_id=summary.user_id,
        nick=summary.nick,
        bio=summary.bio,
        created_at=summary.created_at,
        posts_count=summary.posts_count,
        followers_count=summary.followers_count,
        following_count=summary.following_count,
        is_following=summary.is_following,
        subdomain_url=profile_subdomain_url(summary.nick, settings),
    )


@router.patch("/me/bio/", response_model=ProfileOut)
async def update_bio(
    data: BioUpdateIn,
    actor: CurrentActor,
    service: ProfileServiceDep,
    settings: SettingsDep,
) -> ProfileOut:
    profile = await service.update_bio(actor, bio=data.bio)
    return ProfileOut(
        user_id=profile.user_id,
        nick=profile.nick,
        bio=profile.bio,
        created_at=profile.created_at,
        subdomain_url=profile_subdomain_url(profile.nick, settings),
    )


@router.get("/whois/{nick}/", response_model=WhoisOut)
async def whois(
    nick: str,
    actor: OptionalActor,
    service: ProfileServiceDep,
    settings: SettingsDep,
) -> WhoisOut:
    summary = await service.whois(nick, viewer_id=actor.id if actor else None)
    return WhoisOut(
        user_id=summary.user_id,
        nick=summary.nick,
        bio=summary.bio,
        created_at=summary.created_at,
        posts_count=summary.posts_count,
        followers_count=summary.followers_count,
        following_count=summary.following_count,
        is_following=summary.is_following,
        subdomain_url=profile_subdomain_url(summary.nick, settings),
    )


@router.get("/nicks/", response_model=NickListOut)
async def search_nicks(
    service: ProfileServiceDep,
    prefix: Annotated[str, Query(max_length=32)] = "",
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> NickListOut:
    nicks = await service.search_nicks(prefix=prefix, limit=limit)
    return NickListOut(nicks=nicks)
