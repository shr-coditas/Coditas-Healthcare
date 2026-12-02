"""PHI-safe logging to stdout (M0-AC4).

Rules enforced here, not left to discipline:
- Only allowlisted `extra` keys are written, and only with safe values (numbers, UUIDs, short code-like strings).
- Positional `%s` arguments that are strings are replaced by a type marker; numbers and UUIDs are kept.
  So `logger.info("patient=%s", name)` can never print the name.
- Exceptions are written as type name + stack frames (file, line, function). The exception *message*, which may
  contain document text, is never written.
"""

import json
import logging
import re
import sys
import traceback
import uuid
from datetime import UTC, datetime
from enum import Enum
from types import TracebackType
from typing import Any, TextIO

SAFE_EXTRA_KEYS = frozenset(
    {"run_id", "document_id", "stage", "duration_ms", "error_code", "count", "status_code", "attempt", "method", "path"}
)
CODE_PATTERN = re.compile(r"^[a-z0-9_.:/-]{1,64}$")
REDACTED = "[redacted]"

ExcInfo = tuple[type[BaseException], BaseException, TracebackType | None]


def safe_scalar(value: Any) -> Any:
    """Return `value` if it is a number, bool or UUID; otherwise a marker naming only its type."""
    if isinstance(value, bool | int | float):
        return value
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Enum):
        return safe_scalar(value.value) if not isinstance(value.value, str) else safe_code(value.value)
    return f"[{type(value).__name__}]"


def safe_code(value: Any) -> Any:
    """Allow short lowercase code-like strings (stage names, error codes, paths); redact anything else."""
    if isinstance(value, str):
        return value if CODE_PATTERN.match(value) else REDACTED
    return safe_scalar(value)


def render_message(record: logging.LogRecord) -> str:
    """Render the message template with sanitised positional arguments."""
    template = str(record.msg)
    if not record.args:
        return template
    args = record.args if isinstance(record.args, tuple) else (record.args,)
    try:
        return template % tuple(safe_scalar(a) for a in args)
    except (TypeError, ValueError):
        return template


def safe_extras(record: logging.LogRecord) -> dict[str, Any]:
    """Collect allowlisted `extra` fields with sanitised values."""
    return {key: safe_code(record.__dict__[key]) for key in SAFE_EXTRA_KEYS if key in record.__dict__}


def format_exception_safely(exc_info: ExcInfo) -> dict[str, Any]:
    """Exception type and frames only — never the exception message."""
    exc_type, _exc, tb = exc_info
    frames = [f"{f.filename}:{f.lineno} in {f.name}" for f in traceback.extract_tb(tb)]
    return {"exc_type": exc_type.__name__, "frames": frames}


class SafeJsonFormatter(logging.Formatter):
    """One JSON object per line; contains only sanitised content."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": render_message(record),
            **safe_extras(record),
        }
        if record.exc_info and record.exc_info[0] is not None:
            entry["exception"] = format_exception_safely(record.exc_info)
        return json.dumps(entry, ensure_ascii=True)


def configure_logging(level: str = "INFO", stream: TextIO | None = None) -> None:
    """Install the safe handler (stdout by default) on the root logger and route uvicorn logs through it."""
    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(SafeJsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).handlers = []
        logging.getLogger(name).propagate = True
