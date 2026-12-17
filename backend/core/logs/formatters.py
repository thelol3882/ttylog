"""JSON (prod) and colored console (dev) formatters."""

from __future__ import annotations

import json
import logging
import traceback
from datetime import UTC, datetime

_RESERVED = frozenset({
    "args", "created", "exc_info", "exc_text", "filename", "funcName", "levelname", "levelno",
    "lineno", "module", "msecs", "message", "msg", "name", "pathname", "process", "processName",
    "relativeCreated", "stack_info", "taskName", "thread", "threadName",
    "trace_id", "user_id", "method", "path", "ip", "user_agent", "event", "status_code", "duration_ms",
})


class JSONFormatter(logging.Formatter):
    """One JSON object per line: timestamp, level, logger, message, trace_id, user_id, method,
    path, ip, user_agent, status_code, duration_ms, event, error, extra{} (empty values dropped).
    Use `logger.info("msg", extra={...})`, never f-strings."""

    def format(self, record: logging.LogRecord) -> str:
        record.message = record.getMessage()
        data: dict[str, object] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.message,
            "trace_id": getattr(record, "trace_id", ""),
            "user_id": getattr(record, "user_id", ""),
            "method": getattr(record, "method", ""),
            "path": getattr(record, "path", ""),
            "ip": getattr(record, "ip", ""),
            "user_agent": getattr(record, "user_agent", ""),
            "status_code": getattr(record, "status_code", None),
            "duration_ms": getattr(record, "duration_ms", None),
            "event": getattr(record, "event", ""),
        }
        data["error"] = (
            "".join(traceback.format_exception(*record.exc_info))
            if record.exc_info and record.exc_info[1] else None
        )
        extra = {k: v for k, v in record.__dict__.items() if k not in _RESERVED and not k.startswith("_")}
        if extra:
            data["extra"] = extra
        data = {k: v for k, v in data.items() if v is not None and v != ""}
        return json.dumps(data, default=str, ensure_ascii=False)


class ColoredConsoleFormatter(logging.Formatter):
    COLORS = {"DEBUG": "\033[36m", "INFO": "\033[32m", "WARNING": "\033[33m",
              "ERROR": "\033[31m", "CRITICAL": "\033[35m"}
    RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelname, self.RESET)
        trace_id = getattr(record, "trace_id", "")
        prefix = f"[{trace_id[:8]}] " if trace_id else ""
        return f"{color}{prefix}{super().format(record)}{self.RESET}"
