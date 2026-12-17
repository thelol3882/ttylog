"""Application settings for ttylog BBS (configured strictly via environment variables)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from core.config import state_settings

DEFAULT_RESERVED_NICKS = (
    "www",
    "api",
    "ws",
    "admin",
    "root",
    "system",
    "sys",
    "bbs",
    "ttylog",
    "mail",
    "ftp",
    "static",
    "assets",
    "cdn",
    "status",
    "health",
    "auth",
    "login",
    "logout",
    "register",
    "feed",
    "live",
    "help",
    "events",
    "ack",
)


class TtylogSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TTYLOG_",
        extra="ignore",
        hide_input_in_errors=True,
    )

    base_domain: str = "localhost"
    base_scheme: str = "http"
    public_web_port: int | None = 3000
    cors_origins: str = "http://localhost:3000"
    cors_origin_regex: str = r"^https?://([a-z0-9-]+\.)?localhost(:[0-9]+)?$"
    email_domain: str = "ttylog.local"
    outbox_mode: Literal["worker", "inline"] = "worker"
    reserved_nicks: tuple[str, ...] = Field(default=DEFAULT_RESERVED_NICKS)

    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


get_ttylog_settings = state_settings(TtylogSettings, "ttylog_settings")
