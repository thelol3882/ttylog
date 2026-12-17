"""Where the Celery `apply_async(eta=..., countdown=..., queue=...)` calls went.

The delivery spine needs three things from a task queue: enqueue now, enqueue at an ETA (quiet-hours
deferral) and re-enqueue after a delay (transport retry). `Enqueuer` is that seam. Job kwargs are always
JSON-safe (ids as strings), so a queue-backed enqueuer can serialize them.

`InProcessEnqueuer` is the default: asyncio tasks that sleep until the ETA. It is NOT durable: queued and
deferred work is lost on crash/restart (a deferral can be hours away). Production hosts that need
at-least-once across restarts plug a queue (arq, Dramatiq, SQS ...) whose worker calls
`notification_service.jobs.run_job(runtime, name, kwargs)`. `testing.RecordingEnqueuer` / `InlineEnqueuer`
are the test doubles.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, Protocol

logger = logging.getLogger(__name__)

type JobRunner = Callable[[str, dict[str, Any]], Awaitable[object]]


class Enqueuer(Protocol):
    async def enqueue(
        self,
        job: str,
        kwargs: dict[str, Any],
        *,
        eta: datetime | None = None,
        countdown: float | None = None,
        queue: str | None = None,
    ) -> None: ...


def delay_seconds(eta: datetime | None, countdown: float | None, now: datetime | None = None) -> float:
    if eta is not None:
        current = now or datetime.now(UTC)
        return max(0.0, (eta - current).total_seconds())
    return max(0.0, float(countdown or 0.0))


class InProcessEnqueuer:
    """Run jobs as detached asyncio tasks in this process (errors logged). `bind(runner)` is called by the
    runtime builder; `aclose()` cancels what is still pending (shutdown)."""

    def __init__(self, runner: JobRunner | None = None) -> None:
        self._runner = runner
        self._tasks: set[asyncio.Task[None]] = set()
        self._delayed: set[asyncio.Task[None]] = set()

    def bind(self, runner: JobRunner) -> None:
        self._runner = runner

    async def enqueue(
        self,
        job: str,
        kwargs: dict[str, Any],
        *,
        eta: datetime | None = None,
        countdown: float | None = None,
        queue: str | None = None,
    ) -> None:
        if self._runner is None:
            raise RuntimeError("InProcessEnqueuer has no runner; call bind(runner)")
        delay = delay_seconds(eta, countdown)
        task = asyncio.create_task(self._run(job, kwargs, delay), name=f"notifications:{job}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        if delay > 0:
            self._delayed.add(task)
            task.add_done_callback(self._delayed.discard)

    async def _run(self, job: str, kwargs: dict[str, Any], delay: float) -> None:
        assert self._runner is not None
        try:
            if delay > 0:
                await asyncio.sleep(delay)
            await self._runner(job, kwargs)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("notification.job_failed", extra={"job": job})

    @property
    def pending(self) -> int:
        return len(self._tasks)

    async def drain(self, timeout: float = 5.0) -> None:
        """Wait up to `timeout` for in-flight tasks that are not parked on a future ETA (tests, shutdown)."""
        pending = [t for t in self._tasks if t not in self._delayed]
        if pending:
            await asyncio.wait(pending, timeout=timeout)

    async def aclose(self, timeout: float = 5.0) -> None:
        """Cancel tasks parked on a future ETA (they are lost: NOT durable), let running ones finish, then
        cancel whatever is still alive."""
        for task in list(self._delayed):
            task.cancel()
        await self.drain(timeout)
        still = list(self._tasks)
        for task in still:
            task.cancel()
        if still:
            await asyncio.gather(*still, return_exceptions=True)
