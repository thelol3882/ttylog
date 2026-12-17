"""HTTP routes serving ANSI-colored text for curl/* clients and Host subdomains."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response

from core.db import SessionFactoryDep
from ttylog.config import TtylogSettings, get_ttylog_settings
from ttylog.core.ansi import (
    AnsiPostItem,
    AnsiProfileCard,
    render_feed_ansi,
    render_not_found_ansi,
    render_profile_ansi,
)
from ttylog.core.host import build_profile_url, extract_subdomain, is_curl_user_agent
from ttylog.posts.public import build_posts_facade
from ttylog.profiles.public import build_profiles_facade

router = APIRouter(tags=["ansi"])
SettingsDep = Annotated[TtylogSettings, Depends(get_ttylog_settings)]


def _base_url(settings: TtylogSettings) -> str:
    default_port = 443 if settings.base_scheme == "https" else 80
    port = settings.public_web_port
    port_part = f":{port}" if port and port != default_port else ""
    return f"{settings.base_scheme}://{settings.base_domain}{port_part}"


async def _render_profile_response(
    nick: str,
    *,
    factory: SessionFactoryDep,
    settings: TtylogSettings,
    limit: int = 15,
) -> PlainTextResponse:
    profiles = build_profiles_facade(factory)
    posts = build_posts_facade(factory)

    summary = await profiles.get_summary_by_nick(nick)
    if summary is None:
        return PlainTextResponse(
            render_not_found_ansi(nick),
            status_code=404,
            media_type="text/plain; charset=utf-8",
        )

    recent = await posts.list_feed(author_nick=summary.nick, limit=limit)
    card = AnsiProfileCard(
        nick=summary.nick,
        bio=summary.bio,
        created_at=summary.created_at,
        posts_count=summary.posts_count,
        followers_count=summary.followers_count,
        following_count=summary.following_count,
        subdomain_url=build_profile_url(
            summary.nick,
            base_domain=settings.base_domain,
            scheme=settings.base_scheme,
            web_port=settings.public_web_port,
        ),
    )
    items = [
        AnsiPostItem(
            seq_id=p.seq_id,
            author_nick=p.author_nick,
            body=p.body,
            created_at=p.created_at,
            reply_to_seq_id=p.reply_to_seq_id,
            reply_count=p.reply_count,
        )
        for p in recent
    ]
    return PlainTextResponse(
        render_profile_ansi(card, items),
        media_type="text/plain; charset=utf-8",
    )


async def _render_feed_response(
    *,
    factory: SessionFactoryDep,
    settings: TtylogSettings,
    tag: str | None = None,
    limit: int = 20,
) -> PlainTextResponse:
    posts = build_posts_facade(factory)
    recent = await posts.list_feed(tag=tag, limit=limit)
    items = [
        AnsiPostItem(
            seq_id=p.seq_id,
            author_nick=p.author_nick,
            body=p.body,
            created_at=p.created_at,
            reply_to_seq_id=p.reply_to_seq_id,
            reply_count=p.reply_count,
        )
        for p in recent
    ]
    return PlainTextResponse(
        render_feed_ansi(items, tag=tag, base_url=_base_url(settings)),
        media_type="text/plain; charset=utf-8",
    )


@router.get("/api/v1/ansi/u/{nick}", response_class=PlainTextResponse)
@router.get("/api/v1/ansi/u/{nick}/", response_class=PlainTextResponse)
async def ansi_profile(
    nick: str,
    factory: SessionFactoryDep,
    settings: SettingsDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 15,
) -> PlainTextResponse:
    return await _render_profile_response(nick, factory=factory, settings=settings, limit=limit)


@router.get("/api/v1/ansi/feed", response_class=PlainTextResponse)
@router.get("/api/v1/ansi/feed/", response_class=PlainTextResponse)
async def ansi_feed(
    factory: SessionFactoryDep,
    settings: SettingsDep,
    tag: Annotated[str | None, Query(max_length=32)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> PlainTextResponse:
    return await _render_feed_response(factory=factory, settings=settings, tag=tag, limit=limit)


@router.get("/u/{nick}", response_class=PlainTextResponse)
@router.get("/u/{nick}/", response_class=PlainTextResponse)
async def short_profile(
    nick: str,
    factory: SessionFactoryDep,
    settings: SettingsDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 15,
) -> PlainTextResponse:
    return await _render_profile_response(nick, factory=factory, settings=settings, limit=limit)


@router.get("/")
async def root_host_dispatch(
    request: Request,
    factory: SessionFactoryDep,
    settings: SettingsDep,
) -> Response:
    host = request.headers.get("x-forwarded-host") or request.headers.get("host")
    subdomain = extract_subdomain(host, settings.base_domain)
    if is_curl_user_agent(request.headers.get("user-agent")):
        if subdomain:
            return await _render_profile_response(subdomain, factory=factory, settings=settings)
        return await _render_feed_response(factory=factory, settings=settings)

    return JSONResponse(
        {
            "service": "ttylog",
            "status": "ok",
            "subdomain": subdomain,
            "docs": "/docs",
        }
    )
