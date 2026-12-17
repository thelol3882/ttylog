"""Cache-backed brute-force lockouts (login / OTP / MFA).

Layered on top of request throttling: throttles cap request volume per IP; this tracks *failed*
attempts per identifier and locks it for ``LOCKOUT_DURATION_MINUTES`` past ``MAX_FAILED_ATTEMPTS``.
Every helper falls open on a cache outage (a Redis blip cannot lock everyone out).
"""

from __future__ import annotations

from auth_service import cache_keys as k
from auth_service.context import ServiceContext
from auth_service.settings import LockoutConfig


class _Scope:
    def __init__(self, ctx: ServiceContext, cfg: LockoutConfig, fail_key, lock_key) -> None:  # type: ignore[no-untyped-def]
        self.ctx, self.cfg, self.fail_key, self.lock_key = ctx, cfg, fail_key, lock_key

    async def is_locked(self, identifier: str) -> bool:
        return await self.ctx.cache.get(self.lock_key(identifier)) is not None

    async def remaining_seconds(self, identifier: str) -> int:
        return await self.ctx.cache.remaining_seconds(self.lock_key(identifier))

    async def record_failure(self, identifier: str) -> int:
        """Increment; lock when the threshold is crossed. Returns the post-increment count
        (0 when the cache is unavailable)."""
        window = int(self.cfg.attempt_window_minutes) * 60
        duration = int(self.cfg.lockout_duration_minutes) * 60
        new_value = await self.ctx.cache.seed_and_incr(self.fail_key(identifier), window) or 0
        if new_value >= int(self.cfg.max_failed_attempts):
            await self.ctx.cache.set_with_expiry(self.lock_key(identifier), duration)
        return int(new_value)

    async def clear(self, identifier: str) -> None:
        await self.ctx.cache.delete(self.fail_key(identifier))
        await self.ctx.cache.delete(self.lock_key(identifier))


class Lockout:
    """``login`` (per email / phone), ``otp`` (per destination) and ``mfa`` (per token / per user)."""

    def __init__(self, ctx: ServiceContext) -> None:
        s = ctx.settings
        self.login = _Scope(ctx, s.lockout, k.login_fail_counter_key, k.login_lock_key)
        self.otp = _Scope(ctx, s.otp_lockout, k.otp_fail_counter_key, k.otp_lock_key)
        self.mfa = _Scope(ctx, s.mfa_lockout, k.mfa_fail_counter_key, k.mfa_lock_key)
