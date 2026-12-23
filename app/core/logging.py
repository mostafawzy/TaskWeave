"""Centralized structured JSON logging with secret redaction."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

_SECRET_PATTERNS = [
    re.compile(r"(nvapi-[A-Za-z0-9\-_]{6,})"),
    re.compile(r"(sk-[A-Za-z0-9\-_]{6,})"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9\-_\.=]+", re.IGNORECASE),
    re.compile(
        r"((?:api[_-]?key|password|token|secret)\s*[:=]\s*['\"]?)([^'\"\s,;]+)",
        re.IGNORECASE,
    ),
]


def redact_secrets(value: str) -> str:
    """Redact common API key, token, and credential patterns from text."""
    redacted = value
    redacted = _SECRET_PATTERNS[0].sub("***REDACTED***", redacted)
    redacted = _SECRET_PATTERNS[1].sub("***REDACTED***", redacted)
    redacted = _SECRET_PATTERNS[2].sub(r"\1***REDACTED***", redacted)
    redacted = _SECRET_PATTERNS[3].sub(r"\1***REDACTED***", redacted)
    return redacted


class StructuredJsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON objects with secret redaction."""

    def format(self, record: logging.LogRecord) -> str:
        message = redact_secrets(record.getMessage())
        raw_event = getattr(record, "event", message)
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "severity": record.levelname,
            "component": record.name,
            "event": redact_secrets(str(raw_event)),
            "message": message,
        }

        request_id = getattr(record, "request_id", None)
        if request_id is not None:
            payload["request_id"] = request_id

        execution_id = getattr(record, "execution_id", None)
        if execution_id is not None:
            payload["execution_id"] = execution_id

        error_category = getattr(record, "error_category", None)
        if error_category is not None:
            payload["error_category"] = error_category

        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))

        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root application logger with structured JSON output."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    root_logger = logging.getLogger("app")
    root_logger.setLevel(numeric_level)

    if not root_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(StructuredJsonFormatter())
        root_logger.addHandler(handler)
    else:
        for handler in root_logger.handlers:
            handler.setLevel(numeric_level)

    root_logger.propagate = False


def get_logger(name: str) -> logging.Logger:
    """Return a namespaced logger under the `app` hierarchy."""
    if not name.startswith("app.") and name != "app":
        name = f"app.{name}"
    return logging.getLogger(name)
