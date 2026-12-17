"""`python -m notification_service.cli <command>` - the Django management commands, plus job runners.

    generate-vapid-keys                         print a fresh VAPID pair (stdout only, never a file or a log)
    replay-dead-letters [--channel C] [--since ISO] [--limit N] [--dry-run] [--attempt-ids UUID ...]
    prune-ledger                                the `prune_delivery_attempts` job (schedule daily)
    run-job NAME [--kwargs JSON]                run any job (`deliver_batch`, `push_batch`, `prune_delivery_attempts`)
    check                                       configuration checks (exit 1 on any error)

Database from `CORE_DATABASE_URL` / `DATABASE_URL`; settings from `NOTIFICATIONS_*` / `VAPID_*`. With
`CORE_REDIS_URL` the idempotency guards and rate-limit counters are shared with the web processes (needed
for `replay-dead-letters` to release guards held by another process); without it a process-local cache is
used and a warning is printed.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from core.cache import Cache, MemoryCache, RedisCache
from core.cli import open_session_factory, run_async
from core.config import get_core_settings
from notification_service.keys import generate_keypair
from notification_service.runtime import Runtime, build_runtime
from notification_service.settings import NotificationsSettings

#: Placeholder `sub` claim contact - RFC 8292 requires a `mailto:` URI or an `https:` URL a push service
#: operator can reach. It has no cryptographic relationship to the keypair, so the operator must replace it.
_PLACEHOLDER_SUBJECT = "mailto:ops@example.com"


@asynccontextmanager
async def open_runtime(settings: NotificationsSettings | None = None) -> AsyncIterator[Runtime]:
    core = get_core_settings()
    cache: Cache
    redis_cache: RedisCache | None = None
    if core.redis_url:
        redis_cache = RedisCache.from_url(core.redis_url)
        cache = redis_cache
    else:
        print("warning: CORE_REDIS_URL not set - using a process-local cache (guards are not shared)", file=sys.stderr)
        cache = MemoryCache()
    try:
        async with open_session_factory() as factory:
            rt = build_runtime(factory, settings or NotificationsSettings(), cache=cache)
            try:
                yield rt
            finally:
                closer = getattr(rt.enqueuer, "aclose", None)
                if closer is not None:
                    await closer()
    finally:
        if redis_cache is not None:
            await redis_cache.aclose()


def _parse_since(raw: str | None) -> datetime | None:
    if not raw:
        return None
    parsed = datetime.fromisoformat(raw)
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


async def _replay(args: argparse.Namespace) -> int:
    from notification_service.services.ledger import LedgerService

    attempt_ids = [uuid.UUID(raw) for raw in args.attempt_ids] if args.attempt_ids else None
    async with open_runtime() as rt:
        report = await LedgerService(rt).replay(
            attempt_ids=attempt_ids, channel=args.channel, since=_parse_since(args.since), limit=args.limit, dry_run=args.dry_run
        )
        if not args.dry_run:
            # The in-process enqueuer runs the re-enqueued delivery jobs; wait for them before exiting.
            drain = getattr(rt.enqueuer, "drain", None)
            if drain is not None:
                await drain(60.0)
    print(f"considered: {report.considered}")
    print(f"replayable: {report.replayable}")
    print(f"skipped_no_notification: {report.skipped_no_notification}")
    print(f"skipped_unregistered_channel: {report.skipped_unregistered_channel}")
    print(f"skipped_missing_notification: {report.skipped_missing_notification}")
    print("dry run - nothing was enqueued" if report.dry_run else "done")
    return 0


async def _prune(args: argparse.Namespace) -> int:
    from notification_service.jobs import prune_delivery_attempts

    async with open_runtime() as rt:
        ordinary, dead = await prune_delivery_attempts(rt)
    print(f"ordinary_deleted: {ordinary}")
    print(f"deadletter_deleted: {dead}")
    return 0


async def _run_job(args: argparse.Namespace) -> int:
    from notification_service.jobs import run_job

    kwargs: dict[str, Any] = json.loads(args.kwargs) if args.kwargs else {}
    async with open_runtime() as rt:
        await run_job(rt, args.name, kwargs)
        drain = getattr(rt.enqueuer, "drain", None)
        if drain is not None:
            await drain(60.0)
    return 0


async def _check(args: argparse.Namespace) -> int:
    from notification_service.channels.registry import ChannelRegistry
    from notification_service.checks import check_notification_channels

    async with open_runtime() as rt:
        messages = check_notification_channels(rt.settings, rt.channels if isinstance(rt.channels, ChannelRegistry) else ChannelRegistry())
    for message in messages:
        print(message)
    errors = [m for m in messages if m.level == "error"]
    print(f"{len(errors)} error(s), {len(messages) - len(errors)} warning(s)")
    return 1 if errors else 0


def _generate(args: argparse.Namespace) -> int:
    private, public = generate_keypair()
    print(f"VAPID_PRIVATE_KEY={private}")
    print(f"VAPID_PUBLIC_KEY={public}")
    print(f"VAPID_SUBJECT={_PLACEHOLDER_SUBJECT}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="notification_service")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("generate-vapid-keys", help="Print a fresh VAPID keypair (stdout only).")

    p = sub.add_parser("replay-dead-letters", help="Selectively replay delivery-ledger dead letters.")
    p.add_argument("--channel", default=None)
    p.add_argument("--since", default=None, help="ISO date, e.g. 2026-08-01")
    p.add_argument("--limit", type=int, default=100)
    p.add_argument("--dry-run", action="store_true", default=False)
    p.add_argument("--attempt-ids", nargs="+", default=None, metavar="UUID", help="Replay these ids, regardless of --limit.")

    sub.add_parser("prune-ledger", help="Run the ledger retention sweep.")

    p = sub.add_parser("run-job", help="Run a job by name.")
    p.add_argument("name")
    p.add_argument("--kwargs", default=None, help="JSON object of job kwargs")

    sub.add_parser("check", help="Run the configuration checks (exit 1 on any error).")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "generate-vapid-keys":
        return _generate(args)
    handlers = {
        "replay-dead-letters": _replay,
        "prune-ledger": _prune,
        "run-job": _run_job,
        "check": _check,
    }
    handler = handlers[args.cmd]
    return run_async(lambda: handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
