"""Structured JSON logging without user transcripts, evidence quotes, or PII."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any


class JsonFormatter(logging.Formatter):
    """Formats structured log records as single-line JSON for Cloud Logging."""

    ALLOWED_FIELDS = {
        "request_id",
        "route",
        "status_code",
        "risk_level",
        "detected_signals",
        "model_status",
        "target_language",
        "translation_status",
        "latency_ms",
        "retry_count",
        "token_usage",
        "error_code",
    }

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra = getattr(record, "safe_fields", None)
        if isinstance(extra, dict):
            for key, value in extra.items():
                if key in self.ALLOWED_FIELDS:
                    payload[key] = value
        return json.dumps(payload, ensure_ascii=True)


def configure_logging(level: str = "INFO") -> logging.Logger:
    logger = logging.getLogger("pause")
    logger.setLevel(getattr(logging, level, logging.INFO))
    logger.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def log_assessment_event(
    logger: logging.Logger,
    *,
    request_id: str,
    route: str,
    status_code: int,
    risk_level: str,
    detected_signals: list[str],
    model_status: str,
    latency_ms: int,
    retry_count: int = 0,
    token_usage: dict[str, int] | None = None,
    error_code: str | None = None,
) -> None:
    """Emit a privacy-safe assessment log entry containing zero user text or PII."""
    safe_fields: dict[str, Any] = {
        "request_id": request_id,
        "route": route,
        "status_code": status_code,
        "risk_level": risk_level,
        "detected_signals": list(detected_signals),
        "model_status": model_status,
        "latency_ms": latency_ms,
        "retry_count": retry_count,
    }
    if token_usage is not None:
        safe_fields["token_usage"] = token_usage
    if error_code is not None:
        safe_fields["error_code"] = error_code

    logger.info("assessment_completed", extra={"safe_fields": safe_fields})
