"""Inject trace id + request context into every LogRecord."""

from __future__ import annotations

import logging

from core.context import get_request_context, get_trace_id


class TraceContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "trace_id", ""):  # an explicit extra={"trace_id":...} wins
            record.trace_id = get_trace_id()
        for key, value in get_request_context().items():
            if not hasattr(record, key):
                setattr(record, key, value)
        return True
