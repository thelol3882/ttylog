"""Exceptions -> the wire envelope `{code, message, details, trace_id}`.

Decision: the Django envelope (`{code, message, details}`) is kept so the `*/web` clients work
against either backend; `trace_id` is an additive field (also sent as the `X-Trace-ID` header).

* AppError                      -> its own status/code/message/details
* request validation (pydantic) -> 400, code "invalid", message "Invalid input.", details in the
                                   DRF ValidationError shape: {"name": ["This field is required."],
                                   "items": [{"qty": ["..."]}, {}], "tags": {"1": ["..."]},
                                   "non_field_errors": [...]}; common pydantic errors use DRF wording.
                                   An invalid path parameter (bad uuid/int) -> 404 not_found (Django URL
                                   converters never match).
* stray pydantic.ValidationError -> 500 (a bug); use core.schemas.parse_input() for intentional
                                   service-side validation (-> core ValidationError, 400 "invalid")
* sqlalchemy NoResultFound      -> 404 not_found
* malformed JSON                -> 400, code "parse_error"
* Starlette HTTPException       -> status kept; 404 not_found, 405 method_not_allowed, 401
                                   not_authenticated, 403 permission_denied, 429 throttled, else api_error
* sqlalchemy IntegrityError     -> 409 conflict "This record conflicts with an existing one."
* anything else                 -> 500 internal_server_error "An unexpected error occurred" (logged)
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.exc import IntegrityError, NoResultFound
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect

from core.context import get_trace_id
from core.error_codes import CoreErrorCode as Code
from core.errors import AppError

logger = logging.getLogger(__name__)

TRACE_HEADER = "X-Trace-ID"
_REQUEST_PARTS = {"body", "query", "path", "header", "cookie"}


def _trace_id(request: Request) -> str:
    return getattr(request.state, "trace_id", "") or get_trace_id() or uuid.uuid4().hex


def envelope(request: Request, status: int, code: str, message: str, details: Any = None,
             headers: dict[str, str] | None = None) -> JSONResponse:
    trace_id = _trace_id(request)
    return JSONResponse(
        status_code=status,
        content={"code": code, "message": message, "details": details, "trace_id": trace_id},
        headers={**(headers or {}), TRACE_HEADER: trace_id},
    )


def _clean(msg: str) -> str:
    return msg.removeprefix("Value error, ")


_UNION_TAGS = {"str", "int", "float", "bool", "dict", "list", "tuple", "set", "none", "bytes",
               "date", "datetime", "uuid", "decimal"}


def _path(error: Any, strip_request_part: bool = True) -> list[str | int]:
    """Error location without the request part (FastAPI's `body`/`query`/... prefix) and without
    pydantic's union-member segments."""
    loc = list(error.get("loc", ()))
    if strip_request_part and loc and loc[0] in _REQUEST_PARTS:
        loc = loc[1:]
    out: list[str | int] = []
    for seg in loc:
        if isinstance(seg, str) and out and (
            seg in _UNION_TAGS or "[" in seg or seg.startswith(("function-", "lax-or-strict", "json-or-python"))
        ):
            continue
        out.append(seg)
    return out


def drf_message(error: Any) -> str:
    """Pydantic error -> DRF's wording for the common cases (custom validator text passes through)."""
    t, ctx = error.get("type", ""), error.get("ctx") or {}
    value = error.get("input")
    if t == "missing":
        return "This field is required."
    if value is None and (t.endswith("_type") or t.endswith("_parsing")):
        return "This field may not be null."
    if t == "string_type":
        return "Not a valid string."
    if t in ("int_parsing", "int_type", "int_from_float"):
        return "A valid integer is required."
    if t in ("float_parsing", "float_type"):
        return "A valid number is required."
    if t in ("bool_parsing", "bool_type"):
        return "Must be a valid boolean."
    if t == "uuid_parsing" or t == "uuid_type":
        return "Must be a valid UUID."
    if t in ("string_too_short",):
        n = ctx.get("min_length", 1)
        return "This field may not be blank." if n == 1 else f"Ensure this field has at least {n} characters."
    if t == "string_too_long":
        return f"Ensure this field has no more than {ctx.get('max_length')} characters."
    if t == "too_short":
        return f"Ensure this field has at least {ctx.get('min_length')} elements."
    if t == "too_long":
        return f"Ensure this field has no more than {ctx.get('max_length')} elements."
    if t == "greater_than_equal":
        return f"Ensure this value is greater than or equal to {ctx.get('ge')}."
    if t == "less_than_equal":
        return f"Ensure this value is less than or equal to {ctx.get('le')}."
    if t == "greater_than":
        return f"Ensure this value is greater than {ctx.get('gt')}."
    if t == "less_than":
        return f"Ensure this value is less than {ctx.get('lt')}."
    if t in ("date_parsing", "date_type", "date_from_datetime_parsing"):
        return "Date has wrong format. Use one of these formats instead: YYYY-MM-DD."
    if t in ("datetime_parsing", "datetime_type", "datetime_from_date_parsing"):
        return "Datetime has wrong format. Use one of these formats instead: YYYY-MM-DDThh:mm[:ss[.uuuuuu]][+HH:MM|-HH:MM|Z]."
    if t in ("enum", "literal_error"):
        return f'"{value}" is not a valid choice.'
    if t == "dict_type":
        return f'Expected a dictionary of items but got type "{type(value).__name__}".'
    if t in ("list_type", "set_type", "tuple_type"):
        return f'Expected a list of items but got type "{type(value).__name__}".'
    if t == "string_pattern_mismatch":
        return "This value does not match the required pattern."
    if t in ("url_parsing", "url_scheme"):
        return "Enter a valid URL."
    return _clean(str(error.get("msg", "Invalid")))


NON_FIELD = "non_field_errors"


def _add_message(container: dict[str, Any], key: str, msg: str) -> None:
    existing = container.get(key)
    if existing is None:
        container[key] = [msg]
    elif isinstance(existing, list) and all(isinstance(x, str) for x in existing):
        existing.append(msg)
    elif isinstance(existing, dict):  # field already holds nested errors: keep the message under it
        _add_message(existing, NON_FIELD, msg)
    else:  # a list of per-item dicts already lives here: file the message one level up
        _add_message(container, NON_FIELD, msg)


def _insert(container: dict[str, Any], path: list[str | int], msg: str, ends_on_object: bool = False) -> None:
    """Build DRF's nested shape; a message that cannot be placed is filed under non_field_errors,
    never dropped (so the result does not depend on error order)."""
    key, rest = str(path[0]), path[1:]
    if not rest:
        if ends_on_object:
            sub = container.get(key)
            if sub is None:
                container[key] = {NON_FIELD: [msg]}
            elif isinstance(sub, dict):
                _add_message(sub, NON_FIELD, msg)
            else:
                _add_message(container, NON_FIELD, msg)
            return
        _add_message(container, key, msg)
        return
    nxt = rest[0]
    if isinstance(nxt, int):
        after = rest[1:]
        if after or ends_on_object:  # list of objects -> list of dicts, {} for valid items (DRF ListSerializer)
            lst = container.setdefault(key, [])
            if not isinstance(lst, list) or (lst and not all(isinstance(x, dict) for x in lst)):
                _add_message(container, NON_FIELD, msg)
                return
            while len(lst) <= nxt:
                lst.append({})
            if after:
                _insert(lst[nxt], after, msg, ends_on_object)
            else:
                _add_message(lst[nxt], NON_FIELD, msg)
        else:  # list of scalars -> {index: [msgs]} (DRF ListField)
            sub = container.setdefault(key, {})
            if isinstance(sub, dict):
                _add_message(sub, str(nxt), msg)
            else:
                _add_message(container, NON_FIELD, msg)
    else:
        sub = container.setdefault(key, {})
        if isinstance(sub, dict):
            _insert(sub, rest, msg, ends_on_object)
        else:
            _add_message(container, NON_FIELD, msg)


def field_errors(errors: list[Any], *, strip_request_part: bool = True) -> dict[str, Any]:
    """DRF-shaped details: `{"name": ["..."], "items": [{"qty": ["..."]}, {}], "non_field_errors": [...]}`.

    `strip_request_part` drops FastAPI's leading `body`/`query`/`path`/`header`/`cookie` location
    segment. Pass False for errors from a plain `model_validate` (no request part), otherwise a model
    field literally named `body` (or `query`, ...) would lose its name."""
    out: dict[str, Any] = {}
    for error in errors:
        path = _path(error, strip_request_part)
        ends_on_object = bool(path) and isinstance(path[-1], int) and isinstance(error.get("input"), dict)
        _insert(out, path or [NON_FIELD], drf_message(error), ends_on_object)
    return out


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    log = logger.error if exc.status >= 500 else logger.warning
    log("AppError raised", extra={"code": exc.code, "error_message": exc.message, "status_code": exc.status})
    return envelope(request, exc.status, exc.code, exc.message, exc.details, exc.headers)


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    if any(e.get("type") == "json_invalid" for e in errors):
        return envelope(request, 400, Code.PARSE_ERROR, "JSON parse error")
    if any((e.get("loc") or ("",))[0] == "path" for e in errors):  # bad uuid/int in the URL = no such route (Django)
        return envelope(request, 404, Code.NOT_FOUND, "Not found.")
    return envelope(request, 400, Code.INVALID, "Invalid input.", field_errors(errors))


async def pydantic_error_handler(request: Request, exc: PydanticValidationError) -> JSONResponse:
    """A stray pydantic.ValidationError reaching the edge is a BUG (e.g. an ORM->model conversion
    failing), not bad client input -> 500 + error log. Intentional service-side validation must go
    through `core.schemas.parse_input(Model, data)`, which raises core ValidationError (400 `invalid`)."""
    return await unhandled_error_handler(request, exc)


async def no_result_handler(request: Request, exc: NoResultFound) -> JSONResponse:
    return envelope(request, 404, Code.NOT_FOUND, "Resource not found")


_HTTP_CODES = {
    401: Code.NOT_AUTHENTICATED,
    403: Code.PERMISSION_DENIED,
    404: Code.NOT_FOUND,
    405: Code.METHOD_NOT_ALLOWED,
    429: Code.THROTTLED,
}


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = _HTTP_CODES.get(exc.status_code, Code.API_ERROR)
    detail = str(exc.detail) if exc.detail else ""
    if exc.status_code == 404 and detail in ("", "Not Found"):
        message = "Not found."
    elif exc.status_code == 405 and detail in ("", "Method Not Allowed"):
        message = f'Method "{request.method}" not allowed.'
    else:
        message = detail or "Error"
    return envelope(request, exc.status_code, code, message, None, dict(exc.headers or {}))


async def integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    logger.warning("Database integrity conflict", extra={"exception_type": type(exc.orig).__name__})
    return envelope(request, 409, Code.CONFLICT, "This record conflicts with an existing one.")


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Fallback when TraceMiddleware is not installed or the path is excluded from it. With the
    middleware (the normal case) unhandled errors are logged and answered THERE, while the trace
    context is still set; this handler is then never reached."""
    ctx = dict(getattr(request.state, "request_context", None) or {})
    extra = {**ctx, "trace_id": _trace_id(request), "event": "http.request.unhandled"}
    if isinstance(exc, ClientDisconnect):  # the client went away: not our bug
        logger.info("Client disconnected on %s %s", request.method, request.url.path, extra=extra)
    else:
        logger.error("Unhandled exception on %s %s", request.method, request.url.path, exc_info=exc, extra=extra)
    return envelope(request, 500, Code.INTERNAL_SERVER_ERROR, "An unexpected error occurred")


def register(app: FastAPI) -> None:
    app.add_exception_handler(AppError, app_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(PydanticValidationError, pydantic_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(NoResultFound, no_result_handler)  # type: ignore[arg-type]
    app.add_exception_handler(IntegrityError, integrity_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, unhandled_error_handler)
