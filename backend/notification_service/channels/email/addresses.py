"""EmailAddress - the concrete `Address` for `EmailChannel`, plus its bulk resolution."""

from __future__ import annotations

import hashlib
import inspect
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

logger = logging.getLogger(__name__)

type EmailAddressResolver = Callable[[Sequence[UUID]], Awaitable[Mapping[UUID, str]] | Mapping[UUID, str]]


@dataclass(frozen=True, slots=True)
class EmailAddress:
    """One email destination.

    `key` hashes `value` rather than storing the raw address: it is logged (the ledger's structured log
    line) and persisted (`DeliveryAttempt.address_key`). The same invariant holds uniformly across every
    channel rather than carving email out as the one exception."""

    user_id: UUID | None
    key: str
    value: str

    def __repr__(self) -> str:
        return f"EmailAddress(user_id={self.user_id}, key={self.key})"


def hash_address_key(value: str) -> str:
    """Stable, secret-free identity for a raw email address."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:32]


def address_for_value(value: str) -> EmailAddress:
    """Wrap a raw address string for a user-less transactional send (a guest's quote-link email, an invite
    before the invitee has an account, a reset code for an address that may not resolve to a row)."""
    return EmailAddress(user_id=None, key=hash_address_key(value), value=value)


async def resolve_addresses(
    resolver: EmailAddressResolver | None, user_ids: Sequence[UUID]
) -> Mapping[UUID, Sequence[EmailAddress]]:
    """Bulk-resolve every recipient's email through the configured resolver (ONE query / call for any
    recipient count, none for an empty list). A recipient with no address is simply absent from the result:
    `DeliveryService` records that as SKIPPED/no_address, never an error that fails the batch."""
    ids = list(user_ids)
    if not ids:
        return {}
    if resolver is None:
        logger.warning(
            "notification.email_no_address_resolver",
            extra={"hint": "set NotificationHooks.email_address_resolver or NOTIFICATIONS_USER_TABLE"},
        )
        return {}
    result = resolver(ids)
    if inspect.isawaitable(result):
        result = await result
    return {
        uid: (EmailAddress(user_id=uid, key=hash_address_key(email), value=email),)
        for uid, email in dict(result).items()
        if email
    }
