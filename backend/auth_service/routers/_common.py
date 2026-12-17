"""Shared router helpers: DTO -> wire schema projection."""

from __future__ import annotations

from typing import Any

from auth_service.schemas import MFAChallengeOut, SessionOut, TokenPairOut, UserOut
from auth_service.services.auth import MFAChallenge, TokenPair


def token_pair_out(pair: TokenPair) -> TokenPairOut:
    return TokenPairOut(
        access=pair.access,
        refresh=pair.refresh or "",
        expires_in=pair.access_expires_in,
        refresh_expires_in=pair.refresh_expires_in or 0,
        user=UserOut.model_validate(pair.user),
        session=SessionOut.model_validate(pair.session),
        mfa_setup_required=pair.mfa_setup_required,
    )


def login_out(result: TokenPair | MFAChallenge) -> Any:
    """``TokenPair`` -> full pair; ``MFAChallenge`` -> ``{mfa_required: true, mfa_token}`` (no tokens)."""
    if isinstance(result, MFAChallenge):
        return MFAChallengeOut(mfa_token=result.mfa_token)
    return token_pair_out(result)
