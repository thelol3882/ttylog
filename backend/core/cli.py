"""Helpers for package CLIs (`python -m <name>_service.cli <command>`, argparse).

    def main(argv=None) -> int:
        parser = argparse.ArgumentParser(prog="auth_service")
        sub = parser.add_subparsers(dest="cmd", required=True)
        sub.add_parser("purge-sessions")
        args = parser.parse_args(argv)
        return run_async(_purge)          # async body below

    async def _purge() -> int:
        async with open_session_factory() as factory:
            ...
            return 0
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from core.config import CoreSettings, get_core_settings
from core.db import SessionFactory, create_engine, create_session_factory


def run_async(fn: Callable[[], Awaitable[int | None]]) -> int:
    """Run an async command body; its int result is the process exit code (None -> 0)."""
    return int(asyncio.run(_wrap(fn)) or 0)


async def _wrap(fn: Callable[[], Awaitable[int | None]]) -> int | None:
    return await fn()


@asynccontextmanager
async def open_session_factory(settings: CoreSettings | None = None) -> AsyncIterator[SessionFactory]:
    """Engine + session factory from `CORE_DATABASE_URL`/`DATABASE_URL`, disposed on exit."""
    s = settings or get_core_settings()
    if not s.database_url:
        raise RuntimeError("Set CORE_DATABASE_URL (or DATABASE_URL)")
    engine = create_engine(s.database_url)
    try:
        yield create_session_factory(engine)
    finally:
        await engine.dispose()
