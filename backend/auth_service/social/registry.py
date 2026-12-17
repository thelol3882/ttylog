"""Provider registry. Per-app (``ServiceContext.providers``), not a module global: build the
default set with ``default_providers()`` and add your own in ``install(app, social_providers=...)``.

    class GitHubProvider(SocialProvider):
        id = "github"; display_name = "GitHub"; email_trust = "verified"
        async def verify(self, credential, settings): ...   # -> SocialIdentity

    install(app, social_providers={"github": GitHubProvider()})
"""

from __future__ import annotations

from typing import Any

from auth_service.social.apple import AppleProvider
from auth_service.social.base import SocialProvider
from auth_service.social.google import GoogleProvider


def default_providers() -> dict[str, SocialProvider]:
    return {"google": GoogleProvider(), "apple": AppleProvider()}


def descriptor(providers: dict[str, SocialProvider]) -> list[dict[str, Any]]:
    """Public per-provider metadata for the discovery endpoint."""
    return [{"id": p.id, "display_name": p.display_name} for p in providers.values()]
