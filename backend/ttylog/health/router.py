"""Liveness (/health) and readiness (/ready) HTTP routes."""

from __future__ import annotations

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import text

router = APIRouter(tags=["health"])


@router.get("/health")
@router.get("/health/")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
@router.get("/ready/")
async def ready(request: Request) -> JSONResponse:
    checks: dict[str, str] = {}
    ok = True

    session_factory = getattr(request.app.state, "session_factory", None)
    if session_factory is None:
        checks["db"] = "missing"
        ok = False
    else:
        try:
            async with session_factory() as session:
                await session.execute(text("SELECT 1"))
            checks["db"] = "ok"
        except Exception:
            checks["db"] = "error"
            ok = False

    cache = getattr(request.app.state, "cache", None)
    redis_client = getattr(cache, "_client", None)
    if redis_client is not None:
        try:
            await redis_client.ping()
            checks["redis"] = "ok"
        except Exception:
            checks["redis"] = "error"
            ok = False
    else:
        checks["redis"] = "memory"

    code = status.HTTP_200_OK if ok else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse({"status": "ok" if ok else "degraded", "checks": checks}, status_code=code)
