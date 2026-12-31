"""Structured JSON logging with automatic secret redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime

_SECRET_FIELD_NAMES = frozenset(
    {
        "api_key",
        "api_keys",
        "gemini_api_key",
        "gemini_api_keys",
        "openai_compat_api_key",
        "x-goog-api-key",
        "authorization",
        "password",
        "secret",
        "token",
    }
)
_BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_AI_KEY_PATTERN = re.compile(
    r"(AIza[0-9A-Za-z\-_]{10,}|AQ\.[0-9A-Za-z\-_]{12,}|sk-[0-9A-Za-z\-_]{12,})"
)


def redact_text(value: str) -> str:
    """Mask inline bearer tokens and provider API key patterns."""
    masked = _BEARER_PATTERN.sub(r"\1XXXX...YYYY", value)
    return _AI_KEY_PATTERN.sub("XXXX...YYYY", masked)


class JsonLogFormatter(logging.Formatter):
    """Emit single-line UTC JSON records suitable for local log piping and audits."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
        }

        request_id = getattr(record, "request_id", None)
        if isinstance(request_id, str) and request_id:
            payload["request_id"] = request_id

        extra_fields = getattr(record, "fields", None)
        if isinstance(extra_fields, dict):
            sanitized: dict[str, object] = {}
            for key, raw_val in extra_fields.items():
                if key.lower() in _SECRET_FIELD_NAMES:
                    sanitized[key] = "XXXX...YYYY"
                elif isinstance(raw_val, str):
                    sanitized[key] = redact_text(raw_val)
                else:
                    sanitized[key] = raw_val
            payload["fields"] = sanitized

        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))

        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    """Configure root stdout logger with structured JSON formatting."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter())

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))
