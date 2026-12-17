"""Google ID-token verification (``google-auth``; optional dependency, imported lazily)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from core.errors import BadRequestError, UnauthorizedError

from auth_service.errors import AuthErrorCode as C
from auth_service.settings import AuthSettings
from auth_service.social.base import SocialIdentity, SocialProvider

logger = logging.getLogger(__name__)


class GoogleProvider(SocialProvider):
    id = "google"
    display_name = "Google"
    email_trust = "verified"

    async def verify(self, credential: str, settings: AuthSettings) -> SocialIdentity:
        client_ids = list(settings.google_oauth_client_ids)
        if not client_ids:
            raise BadRequestError("Google OAuth is not configured on this server.", code=C.PROVIDER_NOT_CONFIGURED)
        try:
            from google.auth.transport.requests import Request as GoogleRequest
            from google.oauth2 import id_token as google_id_token
        except ImportError as exc:
            raise BadRequestError("google-auth library is not installed.", code=C.PROVIDER_NOT_CONFIGURED) from exc

        def _verify() -> dict[str, Any]:
            return google_id_token.verify_oauth2_token(credential, GoogleRequest(), audience=None)

        try:
            idinfo = await asyncio.to_thread(_verify)
        except ValueError as exc:
            logger.info("social.google.token_invalid", extra={"reason": str(exc)})
            raise UnauthorizedError("Invalid or expired Google token.", code=C.INVALID_SOCIAL_TOKEN) from exc

        aud = idinfo.get("aud", "")
        aud_list = [aud] if isinstance(aud, str) else list(aud)
        if not any(c in aud_list for c in client_ids):
            logger.warning("social.google.audience_mismatch", extra={"aud": aud, "allowed": client_ids})
            raise UnauthorizedError("Google token was issued for an unknown client.", code=C.INVALID_SOCIAL_TOKEN)
        return SocialIdentity(
            provider=self.id,
            sub=idinfo["sub"],
            email=idinfo.get("email", ""),
            email_verified=bool(idinfo.get("email_verified", False)),
            full_name=idinfo.get("name", ""),
            raw=dict(idinfo),
        )
