"""One-call logging setup."""

from __future__ import annotations

import logging
import sys

from core.config import CoreSettings, get_core_settings
from core.logs.filters import TraceContextFilter
from core.logs.formatters import ColoredConsoleFormatter, JSONFormatter

_MARK = "_core_logging_handler"


def setup_logging(settings: CoreSettings | None = None, *, json_logs: bool | None = None,
                  level: str | None = None) -> None:
    """Root logger -> one stderr handler (JSON if `log_json` else colored) + TraceContextFilter.
    Idempotent: replaces the handler it installed earlier."""
    s = settings or get_core_settings()
    root = logging.getLogger()
    for h in list(root.handlers):
        if getattr(h, _MARK, False):
            root.removeHandler(h)
    handler = logging.StreamHandler(sys.stderr)
    setattr(handler, _MARK, True)
    handler.addFilter(TraceContextFilter())
    use_json = s.log_json if json_logs is None else json_logs
    handler.setFormatter(
        JSONFormatter() if use_json
        else ColoredConsoleFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    root.addHandler(handler)
    root.setLevel((level or s.log_level).upper())
