"""Structured logging package. Named `logs` (not `logging`) so the vendored directory can never
shadow the stdlib module."""

import logging

from core.context import get_trace_id, set_trace_id
from core.logs.filters import TraceContextFilter
from core.logs.formatters import ColoredConsoleFormatter, JSONFormatter
from core.logs.middleware import TraceMiddleware
from core.logs.setup import setup_logging

__all__ = [
    "ColoredConsoleFormatter",
    "JSONFormatter",
    "TraceContextFilter",
    "TraceMiddleware",
    "get_logger",
    "get_trace_id",
    "set_trace_id",
    "setup_logging",
]


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
