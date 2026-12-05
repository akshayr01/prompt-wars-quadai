"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    google_cloud_project: str
    google_cloud_location: str
    google_genai_use_enterprise: bool
    gemini_model: str
    app_env: str
    log_level: str
    max_message_chars: int = 4000
    max_selected_signals: int = 8
    max_request_body_bytes: int = 32 * 1024
    semaphore_wait_seconds: float = 8.0
    gemini_timeout_seconds: float = 15.0
    rate_limit_per_minute: int = 3
    translate_rate_limit_per_minute: int = 5
    max_gemini_calls_per_hour: int = 60
    max_translate_calls_per_hour: int = 60
    max_gemini_output_tokens: int = 800
    gemini_temperature: float = 0.1


def get_settings() -> Settings:
    return Settings(
        google_cloud_project=os.getenv("GOOGLE_CLOUD_PROJECT", "").strip(),
        google_cloud_location=os.getenv("GOOGLE_CLOUD_LOCATION", "global").strip() or "global",
        google_genai_use_enterprise=_parse_bool(
            os.getenv("GOOGLE_GENAI_USE_ENTERPRISE"), default=True
        ),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash",
        app_env=os.getenv("APP_ENV", "production").strip() or "production",
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
    )
