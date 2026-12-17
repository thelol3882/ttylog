"""Background jobs (replacement for Celery tasks).

A job is a plain `async def` taking explicit dependencies (session factory, settings, clock...)
and returning a result; it imports nothing from FastAPI. The HOST decides how it runs:
  * once, from a CLI / Kubernetes CronJob / system cron  (`python -m pkg.cli run-job NAME`),
  * periodically in-process: `PeriodicTask` started from the app lifespan,
  * from a queue worker (arq, Dramatiq, SQS ...) that calls the same function.
Jobs must be idempotent (use `core.idempotency.run_once` for non-idempotent side effects).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from core.cache import Cache
from core.idempotency import acquire

logger = logging.getLogger(__name__)


class PeriodicTask:
    """Run `fn` every `interval` seconds until stopped; errors are logged, never end the loop.

        task = PeriodicTask("purge", lambda: purge(factory), interval=3600)
        task.start()          # in lifespan startup
        await task.stop()     # in lifespan shutdown
    """

    def __init__(self, name: str, fn: Callable[[], Awaitable[object]], *, interval: float,
                 initial_delay: float = 0.0, lock: Cache | None = None) -> None:
        """`lock`: with several workers/replicas every process runs its own PeriodicTask. Pass a shared
        `Cache` (Redis) and only the process that wins `cache.add("periodic:<name>", ttl<interval)`
        runs each tick (fail-open: if the cache is down every process runs - jobs must be idempotent).
        Without `lock`, run the loop in ONE process only (or use a CronJob)."""
        self.name, self.fn, self.interval, self.initial_delay = name, fn, interval, initial_delay
        self.lock = lock
        self.skipped = 0
        self.runs = 0
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop(), name=f"periodic:{self.name}")

    async def _loop(self) -> None:
        await asyncio.sleep(self.initial_delay)
        while True:
            try:
                if self.lock is not None and not await acquire(
                    self.lock, f"periodic:{self.name}", timeout=max(1, int(self.interval * 0.8))
                ):
                    self.skipped += 1
                    await asyncio.sleep(self.interval)
                    continue
                await self.fn()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("periodic task failed", extra={"task": self.name})
            self.runs += 1
            await asyncio.sleep(self.interval)

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
