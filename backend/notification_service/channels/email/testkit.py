"""EmailChannel's ChannelTestKit - every registered channel must ship one (see channels/README.md)."""

from __future__ import annotations

import smtplib
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import AsyncMock, patch

from notification_service.channels.base import Disposition
from notification_service.channels.email.addresses import EmailAddress, hash_address_key


@dataclass
class EmailTestKit:
    """`make_test_address` / `scripted_transport_failures` / `induce` for `EmailChannel`. The scripted
    failures mirror `channels/email/send.py`'s documented SMTP-exception mapping: RETRY for transient
    connectivity, FAILED for a hard rejection. ADDRESS_GONE never appears because
    `EmailChannel.spec.prunes_dead_addresses` is False (no bounce feedback loop to justify retiring an
    address off a single refusal)."""

    channel: Any = None
    failures: tuple[tuple[BaseException | None, Disposition], ...] = field(
        default_factory=lambda: (
            (smtplib.SMTPServerDisconnected("connection lost"), Disposition.RETRY),
            (smtplib.SMTPRecipientsRefused({"recipient@example.com": (550, b"no such user")}), Disposition.FAILED),
            (None, Disposition.DELIVERED),
        )
    )

    def make_test_address(self, user: Any) -> EmailAddress:
        uid = getattr(user, "id", None)
        email = getattr(user, "email", None) or f"{uuid.uuid4().hex[:8]}@example.com"
        return EmailAddress(user_id=uid, key=hash_address_key(email), value=email)

    def scripted_transport_failures(self) -> Sequence[tuple[BaseException | None, Disposition]]:
        return self.failures

    @contextmanager
    def induce(self, failure: BaseException | None) -> Iterator[None]:
        """Patch the channel's `resolve_transport()` so the (async) transport callable it returns raises
        `failure` (or, for None, succeeds). `side_effect=` is what makes the mock actually raise: a bare
        auto-mock would classify everything DELIVERED and prove nothing."""
        transport = AsyncMock(side_effect=failure)
        with patch.object(self.channel, "resolve_transport", return_value=transport):
            yield
