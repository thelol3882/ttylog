"""Online presence tracking (who / finger) backed by Redis or in-memory cache."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from uuid import UUID

from fastapi import APIRouter

from core.cache import Cache
from core.db import SessionFactoryDep
from core.deps import CacheDep
from core.permissions import OptionalActor
from core.schemas import BaseSchema
from ttylog.profiles.public import ProfilesFacade, build_profiles_facade

PRESENCE_KEY = "ttylog:presence:users"
PRESENCE_TTL_SECONDS = 180


@dataclass(frozen=True)
class PresenceEntry:
    user_id: str
    nick: str
    seen_at: float


class OnlineUserOut(BaseSchema):
    user_id: str
    nick: str
    idle_seconds: int


class WhoOut(BaseSchema):
    count: int
    online: list[OnlineUserOut]


async def mark_user_online(cache: Cache, *, user_id: UUID, nick: str) -> None:
    now = time.time()
    raw = await cache.get(PRESENCE_KEY)
    data: dict[str, dict[str, object]] = {}
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                data = parsed
        except Exception:
            data = {}
    cutoff = now - PRESENCE_TTL_SECONDS
    cleaned = {
        uid: entry
        for uid, entry in data.items()
        if isinstance(entry, dict) and float(entry.get("seen_at", 0)) >= cutoff
    }
    cleaned[str(user_id)] = {"nick": nick, "seen_at": now}
    await cache.set(PRESENCE_KEY, json.dumps(cleaned), ttl=PRESENCE_TTL_SECONDS * 2)


async def list_online_users(cache: Cache) -> list[OnlineUserOut]:
    now = time.time()
    raw = await cache.get(PRESENCE_KEY)
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except Exception:
        return []
    if not isinstance(parsed, dict):
        return []
    cutoff = now - PRESENCE_TTL_SECONDS
    items: list[OnlineUserOut] = []
    for uid, entry in parsed.items():
        if not isinstance(entry, dict):
            continue
        seen_at = float(entry.get("seen_at", 0))
        if seen_at < cutoff:
            continue
        items.append(
            OnlineUserOut(
                user_id=str(uid),
                nick=str(entry.get("nick", "user")),
                idle_seconds=max(0, int(now - seen_at)),
            )
        )
    items.sort(key=lambda u: (u.idle_seconds, u.nick))
    return items


router = APIRouter(tags=["presence"])


@router.get("/who/", response_model=WhoOut)
async def who_online(
    cache: CacheDep,
    factory: SessionFactoryDep,
    actor: OptionalActor,
) -> WhoOut:
    # Touch caller's presence on HTTP `who` too so active CLI users show up immediately.
    if actor is not None:
        profiles: ProfilesFacade = build_profiles_facade(factory)
        ref = await profiles.get_by_user_id(actor.id)
        if ref is not None:
            await mark_user_online(cache, user_id=actor.id, nick=ref.nick)
    online = await list_online_users(cache)
    return WhoOut(count=len(online), online=online)
