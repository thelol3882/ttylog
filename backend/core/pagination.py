"""Pagination.

Offset pagination keeps the Django `StandardResultsSetPagination` wire shape (web clients
depend on it):

    {"count", "num_pages", "page", "page_size", "next", "previous", "results"}

`next`/`previous` are absolute URLs (or null) with the `page` query param replaced, exactly like
DRF; the first page is linked WITHOUT `page`. `page_size` defaults to 20, max 100 (invalid or
non-positive values fall back to 20, larger ones are clamped). A page past the end -> 404
`{"code": "not_found", "message": "Invalid page."}`; page 1 of an empty list is fine.

Cursor pagination (from control-plane) is separate: `CursorParams`/`CursorPage`.
"""

from __future__ import annotations

import base64
import math
from dataclasses import dataclass
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Annotated, Any
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from fastapi import Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.errors import AppError, NotFoundError

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


@dataclass(frozen=True)
class PageParams:
    page: int | str = 1  # int, or "last"
    page_size: int = DEFAULT_PAGE_SIZE

    @property
    def offset(self) -> int:
        page = self.page if isinstance(self.page, int) else 1
        return (page - 1) * self.page_size


def parse_page_params(page: str | None, page_size: str | None) -> PageParams:
    size = DEFAULT_PAGE_SIZE
    if page_size:
        try:
            parsed = int(page_size)
            if parsed >= 1:
                size = min(parsed, MAX_PAGE_SIZE)
        except ValueError:
            pass
    if page is None or page == "":
        return PageParams(1, size)
    if page == "last":
        return PageParams("last", size)
    try:
        number = int(page)
    except ValueError:
        raise NotFoundError("Invalid page.") from None
    if number < 1:
        raise NotFoundError("Invalid page.")
    return PageParams(number, size)


def get_page_params(
    page: Annotated[str | None, Query(description="Page number, or 'last'")] = None,
    page_size: Annotated[str | None, Query(description="Items per page (max 100)")] = None,
) -> PageParams:
    return parse_page_params(page, page_size)


PageParamsDep = Annotated[PageParams, Depends(get_page_params)]


def _with_page(url: str, page: int | None) -> str:
    """Like DRF's replace_query_param/remove_query_param: params re-encoded SORTED by name."""
    parts = urlsplit(url)
    query = parse_qs(parts.query, keep_blank_values=True)
    query.pop("page", None)
    if page is not None:
        query["page"] = [str(page)]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(sorted(query.items()), doseq=True), parts.fragment))


class Page[T](BaseModel):
    count: int
    num_pages: int
    page: int
    page_size: int
    next: str | None
    previous: str | None
    results: list[T]

    @classmethod
    def build(cls, results: list[T], count: int, params: PageParams, request: Request | str) -> Page[T]:
        """`request` is the Request (its URL anchors next/previous) or an absolute URL string."""
        url = request if isinstance(request, str) else str(request.url)
        num_pages = max(1, math.ceil(count / params.page_size))
        page = num_pages if params.page == "last" else params.page
        assert isinstance(page, int)
        if page > num_pages:
            raise NotFoundError("Invalid page.")
        nxt = _with_page(url, page + 1) if page < num_pages else None
        prev = _with_page(url, page - 1 if page - 1 > 1 else None) if page > 1 else None
        return cls(
            count=count, num_pages=num_pages, page=page, page_size=params.page_size,
            next=nxt, previous=prev, results=results,
        )


async def paginate_select(
    session: AsyncSession, stmt: Select[Any], params: PageParams
) -> tuple[list[Any], int, PageParams]:
    """Run `stmt` with COUNT + LIMIT/OFFSET. Returns (rows, count, resolved_params) where
    `resolved_params.page` is concrete (handles page="last"). Raises NotFoundError past the end."""
    count = int(await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)
    num_pages = max(1, math.ceil(count / params.page_size))
    page = num_pages if params.page == "last" else params.page
    assert isinstance(page, int)
    if page > num_pages:
        raise NotFoundError("Invalid page.")
    resolved = PageParams(page, params.page_size)
    rows = (await session.scalars(stmt.limit(resolved.page_size).offset(resolved.offset))).all()
    return list(rows), count, resolved


# --- ordering (BaseAPIView._apply_ordering + get_list_response) ---------------------


def apply_ordering(
    stmt: Select[Any],
    raw_ordering: str | None,
    allowed: Mapping[str, Any],
    default: Sequence[str] = ("-created_at",),
) -> Select[Any]:
    """Order a SELECT like the Django `BaseAPIView`:

    * `?ordering=a,-b` is honoured ONLY for names in `allowed` (name -> column); unknown terms are
      silently dropped; if nothing valid remains, `default` applies. With an empty `allowed`, client
      ordering is ignored entirely.
    * `default` terms (`"-created_at"`) are resolved against `allowed`, then the statement's entity.
    * the primary key is ALWAYS appended as a tie-breaker (unless already ordered by it) so pages are
      stable.
    """
    entity = stmt.column_descriptions[0]["entity"] if stmt.column_descriptions else None

    def column(name: str) -> Any:
        if name in allowed:
            return allowed[name]
        return getattr(entity, name, None) if entity is not None else None

    terms: list[tuple[Any, bool]] = []
    if raw_ordering and allowed:
        for raw in raw_ordering.split(","):
            term = raw.strip()
            bare = term[1:] if term.startswith("-") else term
            if bare and not bare.startswith("-") and bare in allowed:
                terms.append((allowed[bare], term.startswith("-")))
    if not terms:
        for term in default:
            bare = term[1:] if term.startswith("-") else term
            col = column(bare)
            if col is not None:
                terms.append((col, term.startswith("-")))
    def element(c: Any) -> Any:
        return c.__clause_element__() if hasattr(c, "__clause_element__") else c

    def is_pk(c: Any, pk: Any) -> bool:
        el = element(c)
        el = getattr(el, "element", el)  # unwrap .asc()/.desc() modifiers
        return el is pk or (getattr(el, "key", None) == pk.key and getattr(el, "table", None) is pk.table)

    pk = entity.__mapper__.primary_key[0] if entity is not None else None
    if not terms:  # nothing to apply: keep any ordering the statement already has (Django parity)
        existing = list(getattr(stmt, "_order_by_clauses", ()) or ())
        if pk is not None and not any(is_pk(c, pk) for c in existing):
            return stmt.order_by(pk.asc())
        return stmt
    clauses = [element(c).desc() if desc else element(c).asc() for c, desc in terms]
    if pk is not None and not any(is_pk(c, pk) for c, _ in terms):
        clauses.append(pk.asc())
    return stmt.order_by(None).order_by(*clauses)


# --- cursor pagination (history/feeds) ---------------------------------------------


class InvalidCursorError(AppError):
    default_code = "invalid_cursor"
    default_message = "Invalid pagination cursor."
    default_status = 400

    def __init__(self) -> None:
        super().__init__(field="cursor")


def encode_cursor(created_at: datetime, item_id: str) -> str:
    raw = f"{created_at.isoformat()}|{item_id}"
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.b64decode(padded.encode("ascii"), altchars=b"-_", validate=True).decode()
        created_at_str, item_id = raw.split("|", 1)
        if not item_id:
            raise ValueError("empty id")
        return datetime.fromisoformat(created_at_str), item_id
    except Exception:
        raise InvalidCursorError() from None


class CursorParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cursor: str | None = None
    limit: Annotated[int, Field(ge=1, le=100)] = 20


class CursorPage[T](BaseModel):
    results: list[T]
    next_cursor: str | None
