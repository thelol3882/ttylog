"""FastAPI dependency wiring for the profiles module."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from auth_service.public import AuthFacade, get_auth_facade
from core.db import SessionFactoryDep
from core.deps import CacheDep, EventCollectorDep
from ttylog.config import TtylogSettings, get_ttylog_settings
from ttylog.core.clock import SystemClock
from ttylog.profiles.services.profiles import ProfileService
from ttylog.profiles.uow import ProfilesUoW


def get_profile_service(
    factory: SessionFactoryDep,
    events: EventCollectorDep,
    cache: CacheDep,
    settings: Annotated[TtylogSettings, Depends(get_ttylog_settings)],
    auth_facade: Annotated[AuthFacade, Depends(get_auth_facade)],
) -> ProfileService:
    return ProfileService(
        lambda: ProfilesUoW(factory),
        clock=SystemClock(),
        events=events,
        settings=settings,
        auth_facade=auth_facade,
        cache=cache,
    )


ProfileServiceDep = Annotated[ProfileService, Depends(get_profile_service)]
SettingsDep = Annotated[TtylogSettings, Depends(get_ttylog_settings)]
