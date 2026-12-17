"""ProfileService: registration, whois, bio updates, and nick resolution."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

from auth_service.public import AuthFacade
from core.cache import Cache
from core.events import EventPublisher
from core.password_validators import validate_password
from core.permissions import Actor
from ttylog.config import TtylogSettings
from ttylog.core.clock import Clock
from ttylog.profiles.domain import (
    Profile,
    ProfileSummaryView,
    nick_to_email,
    normalize_nick,
    validate_bio,
    validate_nick,
)
from ttylog.profiles.errors import NickTakenError, ProfileNotFoundError
from ttylog.profiles.events import ProfileBioUpdated, ProfileRegistered
from ttylog.profiles.uow import ProfilesUoW


class ProfileService:
    def __init__(
        self,
        uow_factory: Callable[[], ProfilesUoW],
        *,
        clock: Clock,
        events: EventPublisher,
        settings: TtylogSettings,
        auth_facade: AuthFacade,
        cache: Cache | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._events = events
        self._settings = settings
        self._auth = auth_facade
        self._cache = cache

    async def register(
        self, *, nick: str, password: str, bio: str = ""
    ) -> tuple[Profile, str]:
        reserved = frozenset(self._settings.reserved_nicks)
        clean_nick = validate_nick(nick, reserved)
        clean_bio = validate_bio(bio)

        # Enforce shared-kit password policy before creating the auth account.
        await validate_password(password, user_attrs={"nick": clean_nick}, cache=self._cache)

        email = nick_to_email(clean_nick, self._settings.email_domain)
        async with self._uow_factory() as uow:
            if await uow.profiles.get_by_nick(clean_nick) is not None:
                raise NickTakenError(f"Handle '@{clean_nick}' is already taken.")

        existing_auth = await self._auth.find_user_id_by_email(email)
        if existing_auth is not None:
            raise NickTakenError(f"Handle '@{clean_nick}' is already taken.")

        user = await self._auth.create_customer(
            email=email,
            password=password,
            full_name=clean_nick,
            must_change_password=False,
            email_verified=True,
        )

        now = self._clock.now()
        profile = Profile(
            user_id=user.id,
            nick=clean_nick,
            bio=clean_bio,
            created_at=now,
            updated_at=now,
        )
        async with self._uow_factory() as uow:
            saved = await uow.profiles.add(profile)
            await uow.commit()

        self._events.publish(ProfileRegistered(user_id=saved.user_id))
        return saved, email

    async def update_bio(self, actor: Actor, *, bio: str) -> Profile:
        clean_bio = validate_bio(bio)
        now = self._clock.now()
        async with self._uow_factory() as uow:
            updated = await uow.profiles.update_bio(actor.id, clean_bio, now)
            if updated is None:
                raise ProfileNotFoundError("Profile not found.")
            await uow.commit()
        self._events.publish(ProfileBioUpdated(user_id=updated.user_id))
        return updated

    async def whois(self, nick: str, *, viewer_id: UUID | None = None) -> ProfileSummaryView:
        clean_nick = normalize_nick(nick)
        async with self._uow_factory() as uow:
            summary = await uow.queries.get_summary_by_nick(clean_nick, viewer_id)
        if summary is None:
            raise ProfileNotFoundError(f"Handle '@{clean_nick}' not found.")
        return summary

    async def get_me(self, actor: Actor) -> ProfileSummaryView:
        async with self._uow_factory() as uow:
            summary = await uow.queries.get_summary_by_user_id(actor.id, actor.id)
        if summary is None:
            raise ProfileNotFoundError("Profile not found.")
        return summary

    async def search_nicks(self, prefix: str = "", limit: int = 10) -> list[str]:
        clean = normalize_nick(prefix)
        capped = max(1, min(limit, 50))
        async with self._uow_factory() as uow:
            return await uow.profiles.search_nicks(clean, capped)

    def resolve_login_email(self, identifier: str) -> str:
        raw = identifier.strip().lower()
        if "@" in raw:
            return raw
        clean = normalize_nick(raw)
        return nick_to_email(clean, self._settings.email_domain)


def profile_subdomain_url(nick: str, settings: TtylogSettings) -> str:
    from ttylog.core.host import build_profile_url

    return build_profile_url(
        nick,
        base_domain=settings.base_domain,
        scheme=settings.base_scheme,
        web_port=settings.public_web_port,
    )


def serialize_profile_dict(profile: Profile, settings: TtylogSettings) -> dict[str, Any]:
    return {
        "user_id": profile.user_id,
        "nick": profile.nick,
        "bio": profile.bio,
        "created_at": profile.created_at,
        "subdomain_url": profile_subdomain_url(profile.nick, settings),
    }
