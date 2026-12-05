"""Tests for FastAPI endpoints, accessibility HTML, error codes, and throttling."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.services.gemini import GeminiBusyError, GeminiCallResult, GeminiHookService
from main import SessionRateLimiter, create_app


class _StubGemini(GeminiHookService):
    def __init__(self, settings: Settings, busy: bool = False) -> None:
        super().__init__(settings)
        self._busy = busy

    async def assess_hook(self, **_kwargs) -> GeminiCallResult:
        if self._busy:
            raise GeminiBusyError("Busy")
        return GeminiCallResult(
            assessment=None,
            model_status="unavailable",
            retry_count=0,
            token_usage=None,
            error_code="STUB_UNAVAILABLE",
        )


def _make_client(*, busy: bool = False, rate_limit: int = 3) -> TestClient:
    cfg = Settings(
        google_cloud_project="",
        google_cloud_location="global",
        google_genai_use_enterprise=True,
        gemini_model="gemini-3.8-flash",
        app_env="test",
        log_level="INFO",
        rate_limit_per_minute=rate_limit,
    )
    app = create_app(
        settings=cfg,
        gemini_service=_StubGemini(cfg, busy=busy),
        rate_limiter=SessionRateLimiter(max_requests=rate_limit, window_seconds=60.0),
    )
    return TestClient(app)


def test_home_and_healthz():
    client = _make_client()
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    health_alias = client.get("/health")
    assert health_alias.status_code == 200
    assert health_alias.json() == {"status": "ok"}

    home = client.get("/")
    assert home.status_code == 200
    assert "Help me pause" in home.text
    assert 'aria-live="polite"' in home.text
    assert "pause_session" in home.cookies


def test_no_text_emergency_assess_path():
    client = _make_client()
    resp = client.post(
        "/api/assess",
        json={
            "scenario": "active_call",
            "message_text": "",
            "selected_signals": ["on_call_now", "stay_on_line"],
            "active_pressure": True,
            "analyse_text": False,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["model_status"] == "skipped"
    assert body["immediate_pause"] is True
    assert body["risk_level"] == "high"
    assert len(body["do_now"]) >= 2


def test_validation_and_size_limits():
    client = _make_client()

    wrong_ct = client.post("/api/assess", content="hello", headers={"Content-Type": "text/plain"})
    assert wrong_ct.status_code == 415

    malformed = client.post("/api/assess", content="{bad", headers={"Content-Type": "application/json"})
    assert malformed.status_code == 400

    invalid_enum = client.post("/api/assess", json={"scenario": "telepathy"})
    assert invalid_enum.status_code == 422

    oversized = client.post(
        "/api/assess",
        json={"scenario": "message", "message_text": "x" * 35000},
    )
    assert oversized.status_code == 413


def test_rate_limit_429_still_returns_safety_guidance():
    client = _make_client(rate_limit=2)
    client.get("/")  # sets session cookie
    payload = {
        "scenario": "message",
        "message_text": "Send money within 10 minutes or your account is blocked.",
        "analyse_text": True,
    }
    assert client.post("/api/assess", json=payload).status_code == 200
    assert client.post("/api/assess", json=payload).status_code == 200
    throttled = client.post("/api/assess", json=payload)
    assert throttled.status_code == 429
    data = throttled.json()
    assert "detail" in data
    assert len(data["do_now"]) >= 2


def test_busy_semaphore_503_still_returns_safety_guidance():
    client = _make_client(busy=True)
    resp = client.post(
        "/api/assess",
        json={
            "scenario": "active_call",
            "message_text": "Transfer money to safe account immediately.",
            "analyse_text": True,
        },
    )
    assert resp.status_code == 503
    data = resp.json()
    assert "busy" in data["detail"].lower()
    assert len(data["do_now"]) >= 2
