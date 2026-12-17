"""DeliveryService - the transport-side half of the notification spine.

`deliver()` is the entire `deliver_batch` job body, written here (not in `jobs.py`) so it is testable
without any runner.

Seven steps, in order, all inside `_deliver`:

1. Re-check the channel allowlist - `enabled_channels()` is re-read here, not only at dispatch time, so
   decommissioning a channel takes effect on work already queued.
2. Load the rows (`for_delivery` - one query).
3. Re-resolve preferences fresh (`PreferenceResolver.resolve` - one query): a user who changed a setting
   between enqueue and delivery gets the current answer.
4. Resolve addresses (`channel.resolve_addresses` - at most one query).
5. Acquire the per-(channel, notification, address) idempotency guard for every survivor; a duplicate is
   recorded SKIPPED/`duplicate_suppressed` and dropped before `build()` is ever called.
6. `channel.build()` AND `channel.send()`, each inside its own try/except - a bug in either is a contract
   violation for THAT envelope only; it never truncates the rest of the batch. Distinct `detail` values:
   `channel_build_raised` / `channel_send_raised`.
7. Classify the outcome and record it.

The two counters that bound this loop forever are independent: `attempt` (transport retries, capped at
`delivery_max_attempts`) and `hops` (quiet-hours re-deferrals, capped at `deferral_max_hops`). A user who
moved their quiet window must never burn a transport-retry attempt, and a flaky provider must never burn a
deferral hop.

Idempotency guard: acquired BEFORE build and released on build failure, send failure and RETRY. A retry
that could not re-acquire its own guard would never be re-sent - a permanent silent drop. That is why
`core.idempotency.acquire`/`release` are used instead of `run_once`.

At-least-once: a job that dies mid-batch is redelivered by the runner; addresses already DELIVERED hold
their guard (24h by default) and are skipped as duplicates, so redelivery re-sends only the rest.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from core import idempotency
from core.config import get_core_settings
from core.models import utcnow
from notification_service.channels.base import ChannelOutcome, Disposition
from notification_service.retry import BASE_BACKOFF_S, MAX_BACKOFF_S, next_delay_seconds
from notification_service.services.preference import ChannelDecision, Resolution
from notification_service.services.preference_service import PreferenceResolver

if TYPE_CHECKING:
    from collections.abc import Sequence

    from notification_service.runtime import Runtime

__all__ = [
    "BASE_BACKOFF_S",
    "MAX_BACKOFF_S",
    "DeliverResult",
    "DeliveryService",
    "bypass_muted_decisions",
    "next_delay_seconds",
]

logger = logging.getLogger(__name__)


def bypass_muted_decisions(resolutions: dict[UUID, Resolution]) -> dict[UUID, Resolution]:
    """The `respect_preferences=False` transform, shared verbatim by dispatch and delivery so "operator
    override" cannot mean two different things depending on which side computed it.

    Forces every `send=False` channel decision (and the `in_app` row) to visible. An already-resolved
    `defer_until` is passed through untouched - quiet hours still applies to a channel that was going to
    send anyway. The allowlist is untouched too: this only runs on decisions the resolver already
    restricted to `enabled_channels()`.

    **Known asymmetry, preserved verbatim - a cross-copy contract, not a bug to fix silently.** A channel
    the recipient MUTED carries `defer_until=None` and always will, because the resolver computes quiet
    hours only `if send`. So an operator override lands immediately for a muted recipient while a non-muted
    recipient of the *same* broadcast still waits for their window."""
    bypassed: dict[UUID, Resolution] = {}
    for uid, resolution in resolutions.items():
        forced = {
            name: (decision if decision.send else ChannelDecision(channel=name, send=True))
            for name, decision in resolution.decisions.items()
        }
        bypassed[uid] = Resolution(
            user_id=resolution.user_id,
            in_app=True,
            decisions=forced,
            language=resolution.language,
            tzinfo=resolution.tzinfo,
        )
    return bypassed


@dataclass(frozen=True, slots=True)
class DeliverResult:
    """What `DeliveryService.deliver` needs the caller (the `deliver_batch` job) to do next. Deliberately
    runner-free - this is what makes `deliver()` testable without a queue."""

    retry_ids: tuple[UUID, ...] = ()
    retry_delay_seconds: int | None = None
    deferrals: tuple[tuple[datetime, tuple[UUID, ...]], ...] = ()


class DeliveryService:
    """The whole `deliver_batch` job body, minus the enqueue plumbing."""

    def __init__(self, runtime: Runtime) -> None:
        self.rt = runtime

    async def deliver(
        self,
        channel_name: str,
        notification_ids: Sequence[UUID],
        *,
        attempt: int = 1,
        hops: int = 0,
        channel_data: dict[str, Any] | None = None,
        respect_preferences: bool = True,
    ) -> DeliverResult:
        """Public entry point. Wraps the whole pass in `ledger.batch()` so the N `record()` calls flush as
        ONE write instead of N individual INSERTs."""
        async with self.rt.ledger.batch():
            return await self._deliver(
                channel_name,
                notification_ids,
                attempt=attempt,
                hops=hops,
                channel_data=channel_data,
                respect_preferences=respect_preferences,
            )

    async def _deliver(
        self,
        channel_name: str,
        notification_ids: Sequence[UUID],
        *,
        attempt: int,
        hops: int,
        channel_data: dict[str, Any] | None,
        respect_preferences: bool,
    ) -> DeliverResult:
        rt = self.rt
        ids = list(notification_ids)
        if not ids:
            return DeliverResult()

        # -- step 1: the allowlist, re-checked here (not only at dispatch)
        channel = rt.enabled_channels().get(channel_name)
        if channel is None:
            logger.info(
                "notification.channel_disabled_at_delivery",
                extra={"channel": channel_name, "notification_ids": [str(i) for i in ids]},
            )
            return DeliverResult()

        # -- step 2: the rows
        async with rt.uow_factory() as uow:
            rows = await uow.notifications.for_delivery(ids)
        if not rows:
            return DeliverResult()

        recipient_ids = list({row.recipient_id for row in rows})
        # A single deliver_batch chunk is always carved from one dispatch call (or a retry/deferral of that
        # chunk, or a replay grouped by type), so every row shares one `type`.
        type_value = rows[0].type
        now = utcnow()

        # -- step 3: preferences, re-resolved from scratch at send time
        resolutions = await PreferenceResolver(rt).resolve(recipient_ids, type_value, now)
        if not respect_preferences:
            resolutions = bypass_muted_decisions(resolutions)

        # -- step 4: addresses, at most one query
        addresses = await channel.resolve_addresses(recipient_ids)

        max_hops = rt.settings.deferral_max_hops
        idempotency_ttl = rt.settings.idempotency_ttl_seconds
        max_attempts = rt.settings.delivery_max_attempts

        deferral_buckets: dict[datetime, list[UUID]] = defaultdict(list)
        retry_ids: list[UUID] = []
        retry_delays: list[int] = []

        for row in rows:
            resolution = resolutions.get(row.recipient_id)
            decision = resolution.decisions.get(channel_name) if resolution else None

            if resolution is None or decision is None or not decision.send:
                await self._skip(row, channel_name, attempt, "", "preference_muted")
                continue

            if decision.defer_until is not None:
                if hops >= max_hops:
                    await self._skip(row, channel_name, attempt, "", "defer_hops_exhausted")
                else:
                    deferral_buckets[decision.defer_until.replace(second=0, microsecond=0)].append(row.id)
                continue

            recipient_addresses = addresses.get(row.recipient_id) or ()
            if not recipient_addresses:
                await self._skip(row, channel_name, attempt, "", "no_address")
                continue

            lang = resolution.language
            for address in recipient_addresses:
                guard_key = idempotency.dedup_key("notify.deliver", channel_name, str(row.id), address.key)
                if not await idempotency.acquire(rt.cache, guard_key, timeout=idempotency_ttl):
                    await self._skip(row, channel_name, attempt, address.key, "duplicate_suppressed")
                    continue

                try:
                    envelope = channel.build(notification=row, address=address, lang=lang, channel_data=channel_data)
                except Exception:
                    # `build()` is documented pure, but a bad `data` field or a broken deep-link format must
                    # fail THIS envelope, never escape and truncate the rest of the batch.
                    logger.exception(
                        "notification.channel_build_raised",
                        extra={"channel": channel_name, "notification_id": str(row.id)},
                    )
                    await idempotency.release(rt.cache, guard_key)
                    await self._failed(row, channel_name, attempt, address.key, "channel_build_raised")
                    continue

                try:
                    outcome = await channel.send(envelope)
                except Exception:
                    logger.exception(
                        "notification.channel_send_raised",
                        extra={"channel": channel_name, "notification_id": str(row.id)},
                    )
                    await idempotency.release(rt.cache, guard_key)
                    await self._failed(row, channel_name, attempt, address.key, "channel_send_raised")
                    continue
                except asyncio.CancelledError:
                    # The send may still complete in its worker thread, so the guard is KEPT (no duplicate);
                    # a FAILED "cancelled" row makes the attempt visible and replayable (replay releases the
                    # guard), instead of a redelivery recording SKIPPED/duplicate_suppressed forever.
                    await asyncio.shield(self._failed(row, channel_name, attempt, address.key, "cancelled"))
                    raise

                if outcome.disposition is Disposition.RETRY:
                    await idempotency.release(rt.cache, guard_key)
                    delay = next_delay_seconds(outcome, attempt, max_attempts=max_attempts)
                    if delay is None:
                        await self._record(
                            row,
                            channel_name,
                            attempt,
                            address.key,
                            ChannelOutcome(
                                address_key=address.key,
                                disposition=Disposition.FAILED,
                                notification_id=row.id,
                                provider_status=outcome.provider_status,
                                detail="max_attempts",
                            ),
                        )
                    else:
                        await self._record(row, channel_name, attempt, address.key, outcome)
                        retry_ids.append(row.id)
                        retry_delays.append(delay)
                    continue

                if outcome.disposition is Disposition.ADDRESS_GONE:
                    # `Address.key`, never the channel-reported `outcome.address_key`: the guard and the
                    # ledger record both key off `address.key`.
                    await channel.forget_address(address.key, user_id=address.user_id)

                await self._record(row, channel_name, attempt, address.key, outcome)

        deferrals = tuple((eta, tuple(ids_at_eta)) for eta, ids_at_eta in deferral_buckets.items())
        return DeliverResult(
            retry_ids=tuple(retry_ids),
            retry_delay_seconds=max(retry_delays) if retry_delays else None,
            deferrals=deferrals,
        )

    async def deliver_transactional(
        self,
        channel_name: str,
        *,
        recipient: str,
        content: Any,
        lang: str | None = None,
        user_id: UUID | None = None,
    ) -> ChannelOutcome:
        """The transactional-send counterpart to `deliver` - bypasses preferences entirely: there is no
        `Notification` row and no recipient preference to consult. Same allowlist re-check and the same
        outcome recording.

        Raises `LookupError` when the channel is not currently enabled, does not declare
        `supports_transactional`, cannot resolve `recipient` into an address, or declines to build a
        transactional envelope for it. Never raises for a transport condition."""
        rt = self.rt
        if lang is None:
            lang = get_core_settings().default_language

        channel = rt.enabled_channels().get(channel_name)
        if channel is None:
            raise LookupError(
                f"channel {channel_name!r} is not enabled - it is either unregistered, absent from "
                f"NOTIFICATIONS_CHANNELS, or not configured in this deployment"
            )
        if not channel.spec.supports_transactional:
            raise LookupError(f"channel {channel_name!r} does not support transactional sends")

        address = channel.address_for_value(recipient)
        if address is None:
            raise LookupError(f"channel {channel_name!r} could not resolve a transactional address for the given recipient")

        envelope = channel.build_transactional(address=address, content=content, lang=lang)
        if envelope is None:
            raise LookupError(f"channel {channel_name!r} declined to build a transactional envelope")

        async with rt.ledger.batch():
            outcome = await channel.send(envelope)
            await rt.ledger.record(
                notification_id=None,
                recipient_id=user_id if user_id is not None else address.user_id,
                channel=channel_name,
                address_key=address.key,
                attempt=1,
                disposition=outcome.disposition,
                provider_status=outcome.provider_status,
                retry_after_s=outcome.retry_after_s,
                detail=outcome.detail,
            )
        return outcome

    # -- ledger helpers ---------------------------------------------------------------

    async def _skip(self, row: Any, channel: str, attempt: int, address_key: str, detail: str) -> None:
        await self._record(
            row,
            channel,
            attempt,
            address_key,
            ChannelOutcome(address_key=address_key, disposition=Disposition.SKIPPED, notification_id=row.id, detail=detail),
        )

    async def _failed(self, row: Any, channel: str, attempt: int, address_key: str, detail: str) -> None:
        await self._record(
            row,
            channel,
            attempt,
            address_key,
            ChannelOutcome(address_key=address_key, disposition=Disposition.FAILED, notification_id=row.id, detail=detail),
        )

    async def _record(self, row: Any, channel: str, attempt: int, address_key: str, outcome: ChannelOutcome) -> None:
        await self.rt.ledger.record(
            notification_id=row.id,
            recipient_id=row.recipient_id,
            channel=channel,
            address_key=address_key,
            attempt=attempt,
            disposition=outcome.disposition,
            provider_status=outcome.provider_status,
            retry_after_s=outcome.retry_after_s,
            detail=outcome.detail,
        )
