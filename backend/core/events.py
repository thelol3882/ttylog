"""In-process event bus. Events are frozen dataclasses; services queue them on an
EventCollector; the collector is drained AFTER the endpoint succeeded (see `core.deps`).

* Handlers match by event type and its base classes (`subscribe(object, h)` sees everything).
* A failing handler is logged and does not stop the others (events fire after commit; the
  write is done). `EventBus(strict=True)` propagates the first error instead.
* `background=True` handlers are handed to a pluggable `BackgroundDispatcher` (default:
  fire-and-forget asyncio task) - swap it for a queue (arq, SQS, ...) in the host.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any, Protocol, Self

logger = logging.getLogger(__name__)

type Handler[E] = Callable[[E], Awaitable[None]]
type BackgroundDispatcher = Callable[[Handler[Any], object], Awaitable[None]]


class EventPublisher(Protocol):
    """What services need: queue an event."""

    def publish(self, event: object) -> None: ...


_tasks: set[asyncio.Task[None]] = set()


async def spawn_background(handler: Handler[Any], event: object) -> None:
    """Default BackgroundDispatcher: run the handler as a detached task, errors logged.
    Not durable (lost on crash/restart); `install_core` drains it at shutdown."""

    async def run() -> None:
        try:
            await handler(event)
        except Exception:
            logger.exception("background event handler failed", extra={"handler": _name(handler)})

    task = asyncio.create_task(run())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def drain_background(timeout: float = 5.0) -> None:
    """Wait for in-flight default-dispatcher tasks (shutdown); cancel what is still running after
    `timeout`. NOT durable: tasks that never finish are lost on restart - use a queue-backed
    BackgroundDispatcher for work that must survive."""
    pending = list(_tasks)
    if not pending:
        return
    _, still = await asyncio.wait(pending, timeout=timeout)
    for t in still:
        t.cancel()
    await asyncio.gather(*still, return_exceptions=True)


def _name(handler: object) -> str:
    return getattr(handler, "__qualname__", repr(handler))


class EventBus:
    def __init__(self, *, strict: bool = False, background: BackgroundDispatcher | None = None) -> None:
        self._handlers: dict[type, list[tuple[Handler[Any], bool]]] = defaultdict(list)
        self.strict = strict
        self.background: BackgroundDispatcher = background or spawn_background

    def subscribe[E](self, event_type: type[E], handler: Handler[E], *, background: bool = False) -> None:
        self._handlers[event_type].append((handler, background))

    def unsubscribe(self, event_type: type, handler: Handler[Any]) -> None:
        entries = self._handlers.get(event_type, [])
        for i, (h, _) in enumerate(entries):
            if h is handler:
                del entries[i]
                return

    async def dispatch(self, event: object) -> None:
        for cls in type(event).__mro__:
            for handler, in_background in list(self._handlers.get(cls, ())):
                try:
                    if in_background:
                        await self.background(handler, event)
                    else:
                        await handler(event)
                except Exception:
                    if self.strict:
                        raise
                    logger.exception(
                        "event handler failed",
                        extra={"event": type(event).__name__, "handler": _name(handler)},
                    )

    def collector(self) -> EventCollector:
        return EventCollector(self)


class EventCollector:
    """Per-request / per-job queue of undelivered events.

    `async with bus.collector() as events:` drains on clean exit and discards on error.
    """

    def __init__(self, bus: EventBus) -> None:
        self._bus = bus
        self._queue: list[object] = []

    def publish(self, event: object) -> None:
        self._queue.append(event)

    @property
    def pending(self) -> list[object]:
        return list(self._queue)

    def discard(self) -> None:
        self._queue.clear()

    async def drain(self) -> None:
        """Deliver in order, including events handlers publish through this collector."""
        while self._queue:
            await self._bus.dispatch(self._queue.pop(0))

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, exc_type: object, *exc: object) -> None:
        if exc_type is None:
            await self.drain()
        else:
            self.discard()
