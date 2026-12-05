"""Tests for optional Google Cloud Translation v3 guidance translation."""

from __future__ import annotations

import asyncio
import io
import logging
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.config import Settings
from app.schemas import TranslateRequest, TranslateSignalIn
from app.services.gemini import GeminiCallResult, GeminiHookService
from app.services.translate import CloudTranslationService
from main import create_app


class _EchoSafeGemini(GeminiHookService):
    async def assess_hook(self, **_kwargs) -> GeminiCallResult:
        return GeminiCallResult(
            assessment=None,
            model_status="unavailable",
            retry_count=0,
            token_usage=None,
            error_code=None,
        )


def test_cloud_translation_service_success():
    def fake_post(url, json, timeout):
        assert "/locations/global:translateText" in url
        assert json["targetLanguageCode"] == "kn"
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {
                "translations": [{"translatedText": f"[kn] {t}"} for t in json["contents"]]
            },
        )

    cfg = Settings(
        google_cloud_project="demo-project",
        google_cloud_location="global",
        google_genai_use_enterprise=True,
        gemini_model="gemini-3.8-flash",
        app_env="test",
        log_level="INFO",
    )
    svc = CloudTranslationService(cfg, http_post=fake_post)
    req = TranslateRequest(
        target_language="kn",
        headline="Pause before you act",
        plain_summary="Urgency detected.",
        do_now=["Do not pay."],
        verify_safely=["Call saved number."],
        limitations=["Text only."],
        signals=[
            TranslateSignalIn(
                label="Urgency",
                why_it_matters="Pressures you.",
                protective_action="Stop and verify.",
            )
        ],
    )
    res = asyncio.run(svc.translate_guidance(req))
    assert res.status == "used"
    assert res.headline == "[kn] Pause before you act"
    assert res.signals[0].label == "[kn] Urgency"


def test_cloud_translation_missing_project_falls_back_to_english():
    cfg = Settings(
        google_cloud_project="",
        google_cloud_location="global",
        google_genai_use_enterprise=True,
        gemini_model="gemini-3.8-flash",
        app_env="test",
        log_level="INFO",
    )
    svc = CloudTranslationService(cfg)
    req = TranslateRequest(
        target_language="hi",
        headline="Pause before you act",
        plain_summary="Urgency detected.",
        do_now=["Do not pay."],
    )
    res = asyncio.run(svc.translate_guidance(req))
    assert res.status == "unavailable"
    assert res.error_code == "MISSING_GCP_PROJECT"
    assert res.headline == "Pause before you act"


def test_translate_endpoint_validation_rate_limit_and_safe_logging():
    def fake_post(_url, json, timeout):
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {
                "translations": [{"translatedText": f"[hi] {t}"} for t in json["contents"]]
            },
        )

    cfg = Settings(
        google_cloud_project="demo-project",
        google_cloud_location="global",
        google_genai_use_enterprise=True,
        gemini_model="gemini-3.8-flash",
        app_env="test",
        log_level="INFO",
        translate_rate_limit_per_minute=2,
    )
    app = create_app(
        settings=cfg,
        gemini_service=_EchoSafeGemini(cfg),
        translate_service=CloudTranslationService(cfg, http_post=fake_post),
    )

    stream = io.StringIO()
    for handler in logging.getLogger("pause").handlers:
        if isinstance(handler, logging.StreamHandler):
            handler.setStream(stream)

    client = TestClient(app)
    client.get("/")

    bad_lang = client.post(
        "/api/translate",
        json={
            "target_language": "xx",
            "headline": "Pause",
            "plain_summary": "Summary",
        },
    )
    assert bad_lang.status_code == 422

    secret_marker = "DO_NOT_LOG_TRANSLATE_TEXT"
    ok_payload = {
        "target_language": "hi",
        "headline": secret_marker,
        "plain_summary": "Urgency detected.",
        "do_now": ["Do not transfer money."],
    }
    r1 = client.post("/api/translate", json=ok_payload)
    assert r1.status_code == 200
    assert r1.json()["translation_status"] == "used"
    assert r1.json()["headline"] == f"[hi] {secret_marker}"

    r2 = client.post("/api/translate", json=ok_payload)
    assert r2.status_code == 200

    r3 = client.post("/api/translate", json=ok_payload)
    assert r3.status_code == 429

    log_out = stream.getvalue()
    assert "translation_completed" in log_out
    assert secret_marker not in log_out
