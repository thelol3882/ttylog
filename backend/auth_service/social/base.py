"""Social provider abstraction - base class and identity DTO."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Literal

from auth_service.settings import AuthSettings


@dataclass(frozen=True)
class SocialIdentity:
    """Normalised identity after verification. ``sub`` is the provider-scoped stable subject
    (``SocialAccount.uid``); ``raw`` is stored as ``extra_data`` (audit only, never exposed)."""

    provider: str
    sub: str
    email: str
    email_verified: bool
    full_name: str
    raw: dict[str, Any]


class SocialProvider(ABC):
    """Subclass, set ``id`` / ``display_name`` / ``email_trust``, implement ``verify``, register it
    (``install(app, social_providers={...})``) - ``POST /social/<id>/`` then works automatically.

    ``email_trust``: ``"verified"`` = the provider guarantees email ownership (Google, Apple), which
    permits auto-linking to an existing local account with that email; ``"unverified"`` never links.
    """

    id: str
    display_name: str
    email_trust: Literal["verified", "unverified"]

    @abstractmethod
    async def verify(self, credential: str, settings: AuthSettings) -> SocialIdentity:
        """Raises ``UnauthorizedError`` (invalid / expired / wrong audience) or ``BadRequestError``
        (provider not configured). Blocking SDK calls must run in a thread."""
