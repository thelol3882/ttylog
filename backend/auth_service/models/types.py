"""Column types."""

from __future__ import annotations

import ipaddress
from typing import Any

from sqlalchemy import String
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator, TypeEngine


class IPAddress(TypeDecorator[str]):
    """``inet`` on PostgreSQL (Django's ``GenericIPAddressField``), ``VARCHAR(45)`` elsewhere.
    Python side is always a plain ``str`` (or ``None``); an unparsable value is stored as NULL."""

    impl = String(45)
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(INET())
        return dialect.type_descriptor(String(45))

    def process_bind_param(self, value: str | None, dialect: Dialect) -> Any:
        if value is None or value == "":
            return None
        try:
            parsed = ipaddress.ip_address(str(value).strip())
        except ValueError:
            return None
        return parsed if dialect.name == "postgresql" else str(parsed)

    def process_result_value(self, value: Any, dialect: Dialect) -> str | None:
        return None if value is None else str(value)
