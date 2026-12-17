"""Background jobs (replacement for the Celery tasks): plain async functions taking the explicit `Runtime`.

    deliver_batch            one (channel, chunk) delivery pass; re-enqueues deferrals and transport retries
    push_batch               best-effort realtime push for a chunk of committed rows
    prune_delivery_attempts  ledger retention sweep (schedule it daily; see README)

The host picks the runner: the default `InProcessEnqueuer` (asyncio tasks, NOT durable), a CLI / CronJob
(`python -m notification_service.cli run-job prune_delivery_attempts`), or a queue worker (arq, Dramatiq,
SQS ...) that calls `run_job(runtime, name, kwargs)` with the kwargs it received. Every job kwarg is
JSON-safe. Jobs are idempotent / at-least-once safe: `deliver_batch` re-acquires per-address idempotency
guards, so a redelivered job re-sends only what was not already DELIVERED.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any
from uuid import UUID

if TYPE_CHECKING:
    from notification_service.runtime import Runtime
    from notification_service.services.delivery import DeliverResult

logger = logging.getLogger(__name__)

JOB_DELIVER_BATCH = "deliver_batch"
JOB_PUSH_BATCH = "push_batch"
JOB_PRUNE = "prune_delivery_attempts"


async def push_batch(runtime: Runtime, *, notification_ids: list[str]) -> None:
    """Best-effort realtime push for a chunk of already-committed rows. Enqueued from
    `NotificationService._after_commit`, never inline from the request path. A thin wrapper: the envelope
    building and ledger recording live in `InAppService`."""
    from notification_service.services.inapp import InAppService

    await InAppService(runtime).push_batch([UUID(nid) for nid in notification_ids])


async def deliver_batch(
    runtime: Runtime,
    *,
    channel: str,
    notification_ids: list[str],
    attempt: int = 1,
    hops: int = 0,
    channel_data: dict[str, Any] | None = None,
    respect_preferences: bool = True,
) -> DeliverResult:
    """One (channel, chunk) delivery pass. The retry decision is a function of the `Disposition`
    `DeliveryService.deliver` returns, not of a raised exception.

    `respect_preferences` is the JSON-safe passthrough of the flag dispatch resolved: an operator broadcast
    must bypass a muted channel decision at DELIVERY time too, since `deliver()` re-resolves preferences
    fresh. Both re-enqueue paths carry it forward UNCHANGED.

    Two independent re-enqueue paths:

    * Deferrals go out as one enqueue per ETA bucket with `hops + 1` and `attempt` UNCHANGED - several can
      fire from one execution.
    * A transport retry re-enqueues ONLY the still-RETRY ids with `attempt + 1` after the backoff delay - at
      most once per execution.

    Every re-enqueue goes through `runtime.enqueue`, which reads `settings.queue` (never a hardcoded queue)."""
    from notification_service.services.delivery import DeliveryService

    result = await DeliveryService(runtime).deliver(
        channel,
        [UUID(nid) for nid in notification_ids],
        attempt=attempt,
        hops=hops,
        channel_data=channel_data,
        respect_preferences=respect_preferences,
    )

    for eta, deferred_ids in result.deferrals:
        await runtime.enqueue(
            JOB_DELIVER_BATCH,
            {
                "channel": channel,
                "notification_ids": [str(nid) for nid in deferred_ids],
                "attempt": attempt,
                "hops": hops + 1,
                "channel_data": channel_data,
                "respect_preferences": respect_preferences,
            },
            eta=eta,
        )

    if result.retry_ids:
        await runtime.enqueue(
            JOB_DELIVER_BATCH,
            {
                "channel": channel,
                "notification_ids": [str(nid) for nid in result.retry_ids],
                "attempt": attempt + 1,
                "hops": hops,
                "channel_data": channel_data,
                "respect_preferences": respect_preferences,
            },
            countdown=result.retry_delay_seconds,
        )
    return result


async def prune_delivery_attempts(runtime: Runtime) -> tuple[int, int]:
    """Retention sweep for the delivery ledger - two horizons (ordinary rows vs un-replayed dead letters),
    see `LedgerService.prune`. Schedule daily."""
    from notification_service.services.ledger import LedgerService

    return await LedgerService(runtime).prune()


JOBS = {
    JOB_DELIVER_BATCH: deliver_batch,
    JOB_PUSH_BATCH: push_batch,
    JOB_PRUNE: prune_delivery_attempts,
}


async def run_job(runtime: Runtime, name: str, kwargs: dict[str, Any] | None = None) -> object:
    """Dispatch a job by name (what a queue worker or the CLI calls)."""
    try:
        fn = JOBS[name]
    except KeyError:
        raise LookupError(f"unknown notification job {name!r}; known: {sorted(JOBS)}") from None
    return await fn(runtime, **(kwargs or {}))  # type: ignore[operator]
