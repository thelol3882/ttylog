"""Services container: ``AuthServices(ctx)`` wires every service once per request / job."""

from __future__ import annotations

from auth_service.context import ServiceContext
from auth_service.services.auth import AuthService, MFAChallenge, TokenPair
from auth_service.services.lockout import Lockout
from auth_service.services.mfa_token import MFATokenService
from auth_service.services.otp import OTPService
from auth_service.services.passkey import PasskeyService
from auth_service.services.passkey_challenge import PasskeyChallengeService
from auth_service.services.password_reset import PasswordResetService
from auth_service.services.password_setup import PasswordSetupService
from auth_service.services.phone_login import PhoneLoginService
from auth_service.services.refresh import RefreshResult, RefreshService
from auth_service.services.revocation import FamilyRevocation
from auth_service.services.session import SessionService
from auth_service.services.social import SocialAuthService
from auth_service.services.staff import StaffService
from auth_service.services.token_family import TokenFamilyMap
from auth_service.services.totp import TOTPService
from auth_service.services.user import UserService
from auth_service.services.ws_ticket import WsTicket, WsTicketService


class AuthServices:
    """All services sharing one ``ServiceContext`` (cheap: plain objects, no I/O on construction)."""

    def __init__(self, ctx: ServiceContext) -> None:
        self.ctx = ctx
        self.lockout = Lockout(ctx)
        self.revocation = FamilyRevocation(ctx)
        self.families = TokenFamilyMap(ctx)
        self.sessions = SessionService(ctx, self.revocation, self.families)
        self.totp = TOTPService(ctx, self.lockout)
        self.mfa_tokens = MFATokenService(ctx)
        self.auth = AuthService(
            ctx,
            lockout=self.lockout,
            sessions=self.sessions,
            families=self.families,
            revocation=self.revocation,
            totp=self.totp,
            mfa_tokens=self.mfa_tokens,
        )
        self.refresh = RefreshService(ctx, self.sessions, self.families)
        self.otp = OTPService(ctx, self.lockout)
        self.phone_login = PhoneLoginService(ctx, self.lockout, self.auth)
        self.password_reset = PasswordResetService(ctx, self.sessions)
        self.password_setup = PasswordSetupService(ctx, self.sessions)
        self.users = UserService(ctx, self.sessions)
        self.staff = StaffService(ctx, self.password_reset)
        self.social = SocialAuthService(ctx, self.auth)
        self.ws_tickets = WsTicketService(ctx)
        self.passkey_challenges = PasskeyChallengeService(ctx)
        self.passkeys = PasskeyService(
            ctx, challenges=self.passkey_challenges, auth=self.auth, totp=self.totp, mfa_tokens=self.mfa_tokens
        )


__all__ = [
    "AuthServices",
    "AuthService",
    "MFAChallenge",
    "RefreshResult",
    "TokenPair",
    "WsTicket",
]
