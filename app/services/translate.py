"""Optional Google Cloud Translation v3 client using Application Default Credentials."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

import google.auth
import requests
from google.auth.transport.requests import Request as GoogleAuthRequest

from app.config import Settings
from app.schemas import TargetLanguage, TranslateRequest, TranslateSignalIn


@dataclass(frozen=True)
class TranslationCallResult:
    status: str  # "used" | "unavailable"
    headline: str
    plain_summary: str
    do_now: list[str]
    verify_safely: list[str]
    limitations: list[str]
    signals: list[TranslateSignalIn]
    error_code: str | None = None


class CloudTranslationService:
    """Bounded Cloud Translation v3 wrapper using ADC (no API keys)."""

    def __init__(self, settings: Settings, http_post: Any | None = None) -> None:
        self._settings = settings
        self._http_post = http_post
        self._hourly_calls: deque[float] = deque()
        self._credentials: Any | None = None

    def _within_hourly_budget(self) -> bool:
        now = time.monotonic()
        cutoff = now - 3600.0
        while self._hourly_calls and self._hourly_calls[0] <= cutoff:
            self._hourly_calls.popleft()
        if len(self._hourly_calls) >= self._settings.max_translate_calls_per_hour:
            return False
        self._hourly_calls.append(now)
        return True

    def _get_access_token(self) -> str:
        if self._credentials is None:
            creds, _ = google.auth.default(
                scopes=["https://www.googleapis.com/auth/cloud-platform"]
            )
            self._credentials = creds
        if not self._credentials.valid:
            self._credentials.refresh(GoogleAuthRequest())
        return str(self._credentials.token)

    def _call_translate_sync(
        self, *, texts: list[str], target_language: TargetLanguage
    ) -> list[str]:
        project_id = self._settings.google_cloud_project
        url = (
            f"https://translation.googleapis.com/v3/projects/{project_id}"
            "/locations/global:translateText"
        )
        payload = {
            "contents": texts,
            "mimeType": "text/plain",
            "sourceLanguageCode": "en",
            "targetLanguageCode": target_language,
        }
        if self._http_post is not None:
            resp = self._http_post(url, json=payload, timeout=10)
        else:
            token = self._get_access_token()
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            }
            resp = requests.post(url, headers=headers, json=payload, timeout=10)

        resp.raise_for_status()
        body = resp.json()
        translations = body.get("translations", [])
        out = [str(item.get("translatedText", "")) for item in translations]
        if len(out) != len(texts) or any(not t.strip() for t in out):
            raise ValueError("TRANSLATION_COUNT_MISMATCH")
        return out

    async def translate_guidance(self, req: TranslateRequest) -> TranslationCallResult:
        if not self._settings.google_cloud_project and self._http_post is None:
            return self._fallback(req, "MISSING_GCP_PROJECT")

        if not self._within_hourly_budget():
            return self._fallback(req, "HOURLY_TRANSLATE_CAP")

        # Flatten safe guidance strings only (never user transcript text)
        flat: list[str] = [req.headline, req.plain_summary]
        flat.extend(req.do_now)
        flat.extend(req.verify_safely)
        flat.extend(req.limitations)
        for sig in req.signals:
            flat.extend([sig.label, sig.why_it_matters, sig.protective_action])

        # Enforce total character guardrail per call
        if sum(len(s) for s in flat) > 4000:
            return self._fallback(req, "TRANSLATE_PAYLOAD_TOO_LARGE")

        try:
            translated = await asyncio.wait_for(
                asyncio.to_thread(
                    self._call_translate_sync,
                    texts=flat,
                    target_language=req.target_language,
                ),
                timeout=12.0,
            )
        except Exception as exc:
            return self._fallback(req, type(exc).__name__.upper())

        idx = 0
        headline = translated[idx][:300]
        idx += 1
        plain_summary = translated[idx][:700]
        idx += 1

        do_now = [t[:300] for t in translated[idx : idx + len(req.do_now)]]
        idx += len(req.do_now)

        verify_safely = [t[:300] for t in translated[idx : idx + len(req.verify_safely)]]
        idx += len(req.verify_safely)

        limitations = [t[:300] for t in translated[idx : idx + len(req.limitations)]]
        idx += len(req.limitations)

        signals_out: list[TranslateSignalIn] = []
        for _ in req.signals:
            signals_out.append(
                TranslateSignalIn(
                    label=translated[idx][:60],
                    why_it_matters=translated[idx + 1][:240],
                    protective_action=translated[idx + 2][:240],
                )
            )
            idx += 3

        return TranslationCallResult(
            status="used",
            headline=headline,
            plain_summary=plain_summary,
            do_now=do_now,
            verify_safely=verify_safely,
            limitations=limitations,
            signals=signals_out,
        )

    @staticmethod
    def _fallback(req: TranslateRequest, error_code: str) -> TranslationCallResult:
        return TranslationCallResult(
            status="unavailable",
            headline=req.headline,
            plain_summary=req.plain_summary,
            do_now=list(req.do_now),
            verify_safely=list(req.verify_safely),
            limitations=list(req.limitations),
            signals=list(req.signals),
            error_code=error_code,
        )
