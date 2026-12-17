"""TraceMiddleware - pure ASGI (no BaseHTTPMiddleware: it breaks contextvars and streaming).

Per HTTP request: sanitised trace id (from X-Trace-ID / X-Request-ID, else generated), stored in
`scope["state"]["trace_id"]` and the contextvar; request context (method, path, ip, user agent;
`user_id` is filled by the actor dependency); timing; one access-log line; the id is echoed in
`X-Trace-ID` and `X-Request-ID` response headers. Excluded paths (health probes) are skipped.
"""

from __future__ import annotations

import logging
import re
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from core.config import CoreSettings, get_core_settings
from core.context import clear_request_context, clear_trace_id, init_request_context, set_trace_id
from core.net import lower_headers, resolve_client_ip_from

logger = logging.getLogger("core.trace")

# A client-supplied id ends up in logs: short and boring only.
_SAFE_ID = re.compile(r"[\w.\-]{1,64}")


def sanitize_trace_id(incoming: str) -> str:
    return incoming if _SAFE_ID.fullmatch(incoming) else uuid.uuid4().hex


class TraceMiddleware:
    def __init__(self, app: ASGIApp, settings: CoreSettings | None = None) -> None:
        self.app = app
        self._settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        s = self._settings or get_core_settings()
        path = scope.get("path", "")
        if path in s.log_excluded_paths:
            await self.app(scope, receive, send)
            return

        headers = lower_headers((k.decode("latin-1"), v.decode("latin-1")) for k, v in scope["headers"])
        incoming = headers.get("x-trace-id") or headers.get("x-request-id") or ""
        trace_id = sanitize_trace_id(incoming) if incoming else uuid.uuid4().hex
        scope.setdefault("state", {})["trace_id"] = trace_id
        set_trace_id(trace_id)
        client = scope.get("client")
        ip = resolve_client_ip_from(
            client[0] if client else None, headers, trusted_proxies=s.trusted_proxies, debug=s.debug
        ) or ""
        scope["state"]["request_context"] = init_request_context(
            method=scope.get("method", ""), path=path, ip=ip, user_agent=headers.get("user-agent", ""),
        )
        status = {"code": 500}
        start = time.perf_counter()

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                h = MutableHeaders(scope=message)
                h["X-Trace-ID"] = trace_id
                h["X-Request-ID"] = trace_id
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            # Exceptions propagate untouched (host handlers and Sentry/APM wrappers see them); the
            # unhandled-error handler logs them using scope["state"] (our contextvars are cleared
            # by the time ServerErrorMiddleware, which sits outside us, runs).
            duration_ms = round((time.perf_counter() - start) * 1000, 1)
            code = status["code"]
            level = logging.ERROR if code >= 500 else logging.WARNING if code >= 400 else logging.INFO
            logger.log(
                level, "%s %s %s (%.1fms)", scope.get("method", ""), path, code, duration_ms,
                extra={"event": "http.request.completed", "status_code": code, "duration_ms": duration_ms},
            )
            clear_request_context()
            clear_trace_id()
