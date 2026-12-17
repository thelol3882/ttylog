"""Settings. `CoreSettings` reads `CORE_*` env vars; packages declare their own class.

Access:
  * `get_core_settings()` - cached, env-backed; usable as a FastAPI dependency AND from
    non-request code (crypto, i18n, guards). `set_core_settings(obj)` replaces it
    (install_core does this when you pass settings; tests use it + reset).
  * Package settings: subclass `BaseSettings` with its own `env_prefix`, and expose it with
    `state_settings(AuthSettings, "auth_settings")` - see docs/fastapi-conventions.md.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
from typing import Annotated, Any, TypeVar

from starlette.requests import HTTPConnection
from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _split_csv(value: Any) -> Any:
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("["):
            import json

            return json.loads(text)
        return [p.strip() for p in text.split(",") if p.strip()]
    return value


class CoreSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CORE_",
        populate_by_name=True,
        hide_input_in_errors=True,  # validation errors must not echo secrets
        extra="ignore",
    )

    debug: bool = False  # CORE_DEBUG: permissive client-IP, dev encryption keys. Never in prod.
    secret_key: SecretStr | None = None  # CORE_SECRET_KEY: only used to derive DEV keys when debug
    admin_roles: Annotated[frozenset[str], NoDecode] = frozenset({"admin"})
    supported_languages: Annotated[tuple[str, ...], NoDecode] = ("en",)
    default_language: str = "en"
    trusted_proxies: Annotated[list[str], NoDecode] = Field(default_factory=list)
    log_excluded_paths: Annotated[frozenset[str], NoDecode] = frozenset(
        {"/health", "/health/", "/ready", "/ready/"}
    )
    log_json: bool = True  # setup_logging(): JSON (prod) vs colored console
    log_level: str = "INFO"
    # purpose -> ordered Fernet keys (first encrypts, rest only decrypt). JSON in the env:
    # CORE_ENCRYPTION_KEYS='{"totp": ["<key>"], "chat": ["<new>", "<old>"]}'
    encryption_keys: dict[str, list[SecretStr]] = Field(default_factory=dict)
    backend_public_url: str = ""  # CORE_BACKEND_PUBLIC_URL: anchors media URLs
    database_url: str | None = Field(
        default=None, validation_alias=AliasChoices("CORE_DATABASE_URL", "DATABASE_URL")
    )
    redis_url: str | None = None  # CORE_REDIS_URL: enables RedisCache in install_core
    password_min_length: int = 8
    pwned_check_enabled: bool = True
    pwned_check_timeout: float = 2.0
    pwned_check_threshold: int = 1
    pwned_check_cache_ttl: int = 3600

    @field_validator("admin_roles", "log_excluded_paths", mode="before")
    @classmethod
    def _frozen(cls, v: Any) -> Any:
        v = _split_csv(v)
        return frozenset(v) if isinstance(v, (list, tuple, set, frozenset)) else v

    @field_validator("supported_languages", mode="before")
    @classmethod
    def _langs(cls, v: Any) -> Any:
        v = _split_csv(v)
        return tuple(v) if isinstance(v, (list, set, frozenset)) else v

    @field_validator("trusted_proxies", mode="before")
    @classmethod
    def _proxies(cls, v: Any) -> Any:
        return _split_csv(v)


_override: CoreSettings | None = None


@lru_cache(maxsize=1)
def _env_settings() -> CoreSettings:
    return CoreSettings()


def get_core_settings() -> CoreSettings:
    """The active settings: an explicit override if set, else parsed once from the env."""
    return _override if _override is not None else _env_settings()


def set_core_settings(settings: CoreSettings | None) -> None:
    """Install (or with None, clear) the process-wide settings. One host app per process."""
    global _override
    _override = settings


def reset_core_settings() -> None:
    """Forget the override and the env cache (tests)."""
    set_core_settings(None)
    _env_settings.cache_clear()


S = TypeVar("S", bound=BaseSettings)


def state_settings(cls: type[S], state_attr: str) -> Callable[[HTTPConnection], S]:
    """Build a dependency returning `request.app.state.<state_attr>` if the host set it,
    else a cached `cls()` parsed from the environment. Override per test with
    `app.state.<state_attr> = ...` or `app.dependency_overrides[dep] = ...`."""

    @lru_cache(maxsize=1)
    def _from_env() -> S:
        return cls()

    def dependency(conn: HTTPConnection) -> S:
        value = getattr(conn.app.state, state_attr, None)
        return value if value is not None else _from_env()

    dependency.__name__ = f"get_{state_attr}"
    dependency.cache_clear = _from_env.cache_clear  # type: ignore[attr-defined]
    return dependency
