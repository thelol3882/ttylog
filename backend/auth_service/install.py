"""``install(app)``: error codes, subscribers, facade, router. Idempotent."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from fastapi import FastAPI

from core.error_codes import register_error_codes

from auth_service.errors import AuthErrorCode
from auth_service.hooks import AuthHooks
from auth_service.public import AuthFacade
from auth_service.routers import router
from auth_service.runtime import AuthRuntime
from auth_service.settings import AuthSettings
from auth_service.social.registry import default_providers
from auth_service.subscribers import subscribe_all

DEFAULT_PREFIX = "/v1/auth"


def install(
    app: FastAPI,
    settings: AuthSettings | None = None,
    *,
    prefix: str = DEFAULT_PREFIX,
    hooks: AuthHooks | None = None,
    social_providers: dict[str, Any] | None = None,
    clock: Callable[[], datetime] | None = None,
) -> None:
    """Call once from the host AFTER ``install_core(app, actor_resolver=auth_service.actor_resolver)``.

    * ``settings``: else ``AuthSettings()`` from the environment (``app.state.auth_settings`` wins).
    * ``hooks``: delivery callables (OTP / reset / temp password / security alert).
    * ``social_providers``: extra ``SocialProvider`` instances by id (added to google + apple).
    * ``prefix``: the mount; the default ``/v1/auth`` is what ``auth/web``'s ``auth.config.ts`` uses.
    """
    if settings is not None:
        app.state.auth_settings = settings
    if getattr(app.state, "auth_installed", False):
        rt: AuthRuntime = app.state.auth_runtime
        if hooks is not None:
            rt.hooks = hooks
        if social_providers:
            rt.providers.update(social_providers)
        return
    app.state.auth_installed = True
    register_error_codes("auth_service", AuthErrorCode)
    rt = AuthRuntime(hooks=hooks or AuthHooks(), providers={**default_providers(), **(social_providers or {})})
    if clock is not None:
        rt.clock = clock
    app.state.auth_runtime = rt
    subscribe_all(app, app.state.event_bus)
    app.state.auth_facade = AuthFacade(app)
    app.include_router(router, prefix=prefix)
