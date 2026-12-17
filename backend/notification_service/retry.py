"""The delivery spine's retry policy - model-free and settings-object driven."""

from __future__ import annotations

import random
from typing import Final

from notification_service.channels.base import ChannelOutcome, Disposition

#: Named module constants (not inlined) so a test can assert against them directly.
BASE_BACKOFF_S: Final[int] = 15
MAX_BACKOFF_S: Final[int] = 3600


def next_delay_seconds(outcome: ChannelOutcome, attempt: int, *, max_attempts: int) -> int | None:
    """Spine-owned retry policy. `None` means "stop retrying".

    Provider `Retry-After` is honoured and clamped to `MAX_BACKOFF_S`; otherwise exponential backoff with
    EQUAL jitter (`randint(ceiling // 2, ceiling)`: half the ceiling plus a random half, never full jitter)
    so a 429'd batch de-synchronises on retry. `max_attempts` is `settings.delivery_max_attempts`, read by
    the caller on every call (never frozen at import).
    """
    if outcome.disposition is not Disposition.RETRY or attempt >= max_attempts:
        return None
    if outcome.retry_after_s:
        return min(outcome.retry_after_s, MAX_BACKOFF_S)
    ceiling = min(BASE_BACKOFF_S * (2 ** (attempt - 1)), MAX_BACKOFF_S)
    return random.randint(ceiling // 2, ceiling)
