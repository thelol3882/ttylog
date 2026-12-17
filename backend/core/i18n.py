"""i18n helpers: `{lang: text}` dicts, language resolution, a Pydantic type, a JSON column."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BeforeValidator
from sqlalchemy.orm import MappedColumn, mapped_column

from core.config import CoreSettings, get_core_settings
from core.db import JSONType


def localize(i18n_dict: dict[str, str] | None, lang: str | None = None, default: str = "",
             *, settings: CoreSettings | None = None) -> str:
    """requested lang -> default language -> any non-empty translation -> `default`.
    Empty strings are skipped."""
    if not i18n_dict:
        return default
    default_lang = (settings or get_core_settings()).default_language
    lang = lang or default_lang
    for key in (lang, default_lang):
        text = i18n_dict.get(key)
        if text:
            return text
    for text in i18n_dict.values():
        if text:
            return text
    return default


def _parse_accept_language(header: str) -> list[str]:
    tags: list[tuple[float, int, str]] = []
    for i, part in enumerate(header.split(",")):
        tag, _, params = part.strip().partition(";")
        tag = tag.strip().lower()
        if not tag or tag == "*":
            continue
        q = 1.0
        params = params.strip()
        if params.startswith("q="):
            try:
                q = float(params[2:])
            except ValueError:
                q = 0.0
        if q > 0:
            tags.append((-q, i, tag))
    return [t for _, _, t in sorted(tags)]


def resolve_lang(request: Any, *, settings: CoreSettings | None = None) -> str:
    """`?lang=` first, then Accept-Language (q-ordered; `en-US` falls back to `en`), then the
    default. Only supported languages are honoured. `request` may be None."""
    s = settings or get_core_settings()
    if request is None:
        return s.default_language
    raw = request.query_params.get("lang") if getattr(request, "query_params", None) else None
    if raw:
        raw = raw.strip().lower()
        if raw in s.supported_languages:
            return raw
    header = (getattr(request, "headers", None) or {}).get("accept-language", "")
    for tag in _parse_accept_language(header):
        if tag in s.supported_languages:
            return tag
        primary = tag.split("-", 1)[0]
        if primary in s.supported_languages:
            return primary
    return s.default_language


def coerce_i18n(value: dict[str, str] | str | None, *, settings: CoreSettings | None = None) -> dict[str, str]:
    """Normalise input: strip, drop blanks and unsupported languages; a plain string fills the
    default language only. `None`/`""`/`{}` -> `{}`."""
    s = settings or get_core_settings()
    if value is None:
        return {}
    if isinstance(value, str):
        text = value.strip()
        return {s.default_language: text} if text else {}
    return {
        k: t.strip()
        for k, t in value.items()
        if k in s.supported_languages and isinstance(t, str) and t.strip()
    }


def _coerce_input(value: Any) -> Any:
    if value is None or isinstance(value, (dict, str)):
        return coerce_i18n(value)
    raise ValueError("Expected an object mapping each language code to text.")


# Pydantic type for request bodies: accepts a dict or a plain string, stores a clean dict.
I18n = Annotated[dict[str, str], BeforeValidator(_coerce_input)]


def i18n_column(*, nullable: bool = False) -> MappedColumn[dict[str, str]]:
    """`title: Mapped[dict[str, str]] = i18n_column()` - JSON column defaulting to `{}`.
    Reassign the dict on change (in-place mutation is not tracked)."""
    return mapped_column(JSONType, nullable=nullable, default=dict)
