"""FastAPI wiring: settings, services, throttling."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import Depends
from starlette.requests import HTTPConnection

from core.cache import MemoryCache
from core.deps import EventCollectorDep
from core.net import resolve_client_ip
from core.permissions import Actor, CurrentActor, resolve_actor
from core.throttle import Throttle

from auth_service.runtime import AuthRuntime, make_context
from auth_service.services import AuthServices
from auth_service.settings import AuthSettings, get_auth_settings

AuthSettingsDep = Annotated[AuthSettings, Depends(get_auth_settings)]


def get_runtime(conn: HTTPConnection) -> AuthRuntime:
    rt = getattr(conn.app.state, "auth_runtime", None)
    if rt is None:
        rt = AuthRuntime()
        conn.app.state.auth_runtime = rt
    return rt


def build_services(conn: HTTPConnection, settings: AuthSettings, events) -> AuthServices:  # type: ignore[no-untyped-def]
    cache = getattr(conn.app.state, "cache", None)
    if cache is None:
        cache = MemoryCache()
        conn.app.state.cache = cache
    factory = getattr(conn.app.state, "session_factory", None)
    if factory is None:
        raise RuntimeError("app.state.session_factory is not set; pass database_url/session_factory to install_core")
    ctx = make_context(session_factory=factory, settings=settings, events=events, cache=cache, runtime=get_runtime(conn))
    override = getattr(conn.app.state, "auth_uow_factory", None)
    if override is not None:
        ctx.uow_factory = override
    return AuthServices(ctx)


def get_services(conn: HTTPConnection, events: EventCollectorDep, settings: AuthSettingsDep) -> AuthServices:
    return build_services(conn, settings, events)


ServicesDep = Annotated[AuthServices, Depends(get_services)]


def throttle(scope: str, *, by: Literal["ip", "user"] = "ip"):  # type: ignore[no-untyped-def]
    """Dependency for a DRF throttle scope. Rates come from ``AuthSettings.throttle_rates`` at
    request time. ``ip`` = AnonRateThrottle (always by client IP: these endpoints ignore Bearer);
    ``user`` = UserRateThrottle (authenticated endpoints; 401 comes first, then the limit)."""

    async def _check(conn: HTTPConnection, settings: AuthSettings, ident: str) -> None:
        cache = getattr(conn.app.state, "cache", None)
        rate = settings.throttle_rates.get(scope)
        if cache is None or not rate:
            return
        await Throttle(cache, rate, scope=scope).check(ident)

    async def by_ip(conn: HTTPConnection, settings: AuthSettingsDep) -> None:
        await _check(conn, settings, resolve_client_ip(conn) or "unknown")

    async def by_user(conn: HTTPConnection, settings: AuthSettingsDep, actor: CurrentActor) -> None:
        await _check(conn, settings, f"user:{actor.id}")

    return by_ip if by == "ip" else by_user


__all__ = ["Actor", "AuthSettingsDep", "ServicesDep", "build_services", "get_services", "resolve_actor", "throttle"]
