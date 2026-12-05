"""Tests for bounded Vertex AI Gemini service (retries, permanent errors, semaphore)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from google.genai.errors import APIError

from app.config import Settings
from app.services.gemini import GeminiBusyError, GeminiHookService, _GEMINI_SEMAPHORE


def _test_settings() -> Settings:
    return Settings(
        google_cloud_project="demo-project",
        google_cloud_location="global",
        google_genai_use_enterprise=True,
        gemini_model="gemini-3.8-flash",
        app_env="test",
        log_level="INFO",
        semaphore_wait_seconds=0.1,
        gemini_timeout_seconds=1.0,
    )


class _FakeModels:
    def __init__(self, outcomes):
        self._outcomes = list(outcomes)
        self.calls = 0

    def generate_content(self, **_kwargs):
        self.calls += 1
        item = self._outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class _FakeClient:
    def __init__(self, outcomes):
        self.models = _FakeModels(outcomes)


def test_missing_project_returns_unavailable_without_call():
    cfg = Settings(
        google_cloud_project="",
        google_cloud_location="global",
        google_genai_use_enterprise=True,
        gemini_model="gemini-3.8-flash",
        app_env="test",
        log_level="INFO",
    )
    svc = GeminiHookService(cfg)
    res = asyncio.run(svc.assess_hook(scenario="message", clean_text="hi", selected_signals=[]))
    assert res.model_status == "unavailable"
    assert res.error_code == "MISSING_GCP_PROJECT"


def test_transient_429_retries_once_then_succeeds():
    valid_json = (
        '{"risk_level":"high","signals":[],"plain_summary":"Urgency detected.",'
        '"next_actions":["Pause"],"verification_steps":["Call saved number"],'
        '"uncertainty":["Text check only."]}'
    )
    fake_resp = SimpleNamespace(
        parsed=None,
        text=valid_json,
        usage_metadata=SimpleNamespace(prompt_token_count=50, candidates_token_count=40, total_token_count=90),
    )
    err_429 = APIError(429, {"error": {"message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}})
    fake_client = _FakeClient([err_429, fake_resp])
    svc = GeminiHookService(_test_settings(), client=fake_client)

    res = asyncio.run(
        svc.assess_hook(scenario="active_call", clean_text="Pay right now", selected_signals=[])
    )
    assert fake_client.models.calls == 2
    assert res.model_status == "used"
    assert res.retry_count == 1
    assert res.token_usage == {"prompt_token_count": 50, "candidates_token_count": 40, "total_token_count": 90}


def test_permanent_403_does_not_retry():
    err_403 = APIError(403, {"error": {"message": "Permission denied", "status": "PERMISSION_DENIED"}})
    fake_client = _FakeClient([err_403])
    svc = GeminiHookService(_test_settings(), client=fake_client)

    res = asyncio.run(
        svc.assess_hook(scenario="message", clean_text="Pay now", selected_signals=[])
    )
    assert fake_client.models.calls == 1
    assert res.model_status == "unavailable"
    assert res.retry_count == 0


def test_malformed_json_falls_back_cleanly():
    fake_resp = SimpleNamespace(parsed=None, text="{not-json", usage_metadata=None)
    fake_client = _FakeClient([fake_resp])
    svc = GeminiHookService(_test_settings(), client=fake_client)

    res = asyncio.run(
        svc.assess_hook(scenario="message", clean_text="Pay now", selected_signals=[])
    )
    assert fake_client.models.calls == 1
    assert res.model_status == "unavailable"


def test_fenced_json_is_parsed_cleanly():
    fenced = (
        "```json\n"
        '{"risk_level":"high","signals":[],"plain_summary":"Urgency detected.",'
        '"next_actions":["Pause"],"verification_steps":["Call saved number"],'
        '"uncertainty":["Text check only."]}\n'
        "```"
    )
    fake_resp = SimpleNamespace(parsed=None, text=fenced, usage_metadata=None)
    svc = GeminiHookService(_test_settings(), client=_FakeClient([fake_resp]))
    res = asyncio.run(svc.assess_hook(scenario="message", clean_text="Pay now", selected_signals=[]))
    assert res.model_status == "used"
    assert res.assessment is not None
    assert res.assessment.risk_level == "high"


def test_semaphore_busy_raises_gemini_busy_error():
    svc = GeminiHookService(_test_settings(), client=_FakeClient([]))

    async def _run():
        await _GEMINI_SEMAPHORE.acquire()
        try:
            with pytest.raises(GeminiBusyError):
                await svc.assess_hook(scenario="message", clean_text="Pay now", selected_signals=[])
        finally:
            _GEMINI_SEMAPHORE.release()

    asyncio.run(_run())


def test_hourly_budget_cap_stops_extra_model_calls():
    cfg = Settings(
        google_cloud_project="demo-project",
        google_cloud_location="global",
        google_genai_use_enterprise=True,
        gemini_model="gemini-3.8-flash",
        app_env="test",
        log_level="INFO",
        max_gemini_calls_per_hour=1,
    )
    valid_json = (
        '{"risk_level":"high","signals":[],"plain_summary":"Urgency detected.",'
        '"next_actions":["Pause"],"verification_steps":["Call saved number"],'
        '"uncertainty":["Text check only."]}'
    )
    fake_resp = SimpleNamespace(parsed=None, text=valid_json, usage_metadata=None)
    fake_client = _FakeClient([fake_resp, fake_resp])
    svc = GeminiHookService(cfg, client=fake_client)

    first = asyncio.run(svc.assess_hook(scenario="message", clean_text="Pay right now", selected_signals=[]))
    second = asyncio.run(svc.assess_hook(scenario="message", clean_text="Pay right now", selected_signals=[]))
    assert first.model_status == "used"
    assert second.model_status == "unavailable"
    assert second.error_code == "HOURLY_BUDGET_CAP"
    assert fake_client.models.calls == 1


def test_fenced_json_is_parsed_cleanly():
    fenced = (
        "```json\n"
        '{"risk_level":"high","signals":[],"plain_summary":"Urgency detected.",'
        '"next_actions":["Pause"],"verification_steps":["Call saved number"],'
        '"uncertainty":["Text check only."]}\n'
        "```"
    )
    fake_resp = SimpleNamespace(parsed=None, text=fenced, usage_metadata=None)
    svc = GeminiHookService(_test_settings(), client=_FakeClient([fake_resp]))
    res = asyncio.run(svc.assess_hook(scenario="message", clean_text="Pay now", selected_signals=[]))
    assert res.model_status == "used"
    assert res.assessment is not None
    assert res.assessment.risk_level == "high"
