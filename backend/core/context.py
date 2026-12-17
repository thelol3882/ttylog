"""Request-scoped contextvars: actor, trace id, language, request context for logs."""

from __future__ import annotations

import uuid
from contextvars import ContextVar, Token

_actor_id: ContextVar[uuid.UUID | None] = ContextVar("core_actor_id", default=None)
_actor_email: ContextVar[str | None] = ContextVar("core_actor_email", default=None)
_trace_id: ContextVar[str] = ContextVar("core_trace_id", default="")
_lang: ContextVar[str | None] = ContextVar("core_lang", default=None)
_request_context: ContextVar[dict[str, str] | None] = ContextVar("core_request_context", default=None)


def get_current_actor_id() -> uuid.UUID | None:
    return _actor_id.get()


def set_current_actor_id(value: uuid.UUID | None) -> Token[uuid.UUID | None]:
    return _actor_id.set(value)


def reset_current_actor_id(token: Token[uuid.UUID | None]) -> None:
    try:
        _actor_id.reset(token)
    except ValueError:  # token from another Context (sync deps run in a thread copy)
        _actor_id.set(None)


def get_current_actor_email() -> str | None:
    return _actor_email.get()


def set_current_actor_email(value: str | None) -> Token[str | None]:
    return _actor_email.set(value)


def reset_current_actor_email(token: Token[str | None]) -> None:
    try:
        _actor_email.reset(token)
    except ValueError:
        _actor_email.set(None)


def get_trace_id() -> str:
    return _trace_id.get()


def set_trace_id(trace_id: str | None = None) -> str:
    """Set (or generate) the trace id; returns it."""
    tid = trace_id or uuid.uuid4().hex
    _trace_id.set(tid)
    return tid


def clear_trace_id() -> None:
    _trace_id.set("")


def get_current_lang() -> str | None:
    return _lang.get()


def set_current_lang(value: str | None) -> None:
    _lang.set(value)


def get_request_context() -> dict[str, str]:
    ctx = _request_context.get()
    return dict(ctx) if ctx else {}


def init_request_context(**kwargs: str) -> dict[str, str]:
    """Start a fresh per-request dict (called by TraceMiddleware); returns the live dict."""
    ctx = dict(kwargs)
    _request_context.set(ctx)
    return ctx


def update_request_context(**kwargs: str) -> None:
    """Merge into the current request's dict IN PLACE, so later writers (e.g. the actor
    dependency setting `user_id`) are visible to the middleware's access-log line."""
    ctx = _request_context.get()
    if ctx is None:
        _request_context.set(dict(kwargs))
    else:
        ctx.update(kwargs)


def clear_request_context() -> None:
    _request_context.set(None)
