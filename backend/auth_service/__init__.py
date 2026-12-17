"""``auth_service`` (FastAPI) - the identity provider. Vendored as ``backend/auth_service/``.

    from fastapi import FastAPI
    import auth_service
    from core.app import install_core

    app = FastAPI(redirect_slashes=False)
    install_core(app, actor_resolver=auth_service.actor_resolver)
    auth_service.install(app, hooks=auth_service.AuthHooks(...))        # mounts /v1/auth

Importing this module does no I/O.
"""

from auth_service import models
from auth_service.authentication import actor_from_user, actor_resolver
from auth_service.hooks import AuthHooks
from auth_service.install import install
from auth_service.public import AuthFacade, UserInfo, get_auth_facade
from auth_service.routers import router
from auth_service.settings import AuthSettings, get_auth_settings

__all__ = [
    "AuthFacade",
    "AuthHooks",
    "AuthSettings",
    "UserInfo",
    "actor_from_user",
    "actor_resolver",
    "get_auth_facade",
    "get_auth_settings",
    "install",
    "models",
    "router",
]
