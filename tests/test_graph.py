"""Tests for the LangGraph StateGraph orchestration and fallbacks."""

from __future__ import annotations

import asyncio

from app.config import Settings
from app.graph import build_pause_graph
from app.schemas import GeminiAssessment, GeminiSignal
from app.services.gemini import GeminiCallResult


class _CountingGeminiStub:
    def __init__(self, result: GeminiCallResult) -> None:
        self.calls = 0
        self._result = result

    async def assess_hook(self, **_kwargs) -> GeminiCallResult:
        self.calls += 1
        return self._result


def test_no_text_emergency_skips_gemini():
    stub = _CountingGeminiStub(
        GeminiCallResult(
            assessment=None, model_status="used", retry_count=0, token_usage=None, error_code=None
        )
    )
    graph = build_pause_graph(stub)  # type: ignore[arg-type]
    out = asyncio.run(
        graph.ainvoke(
            {
                "request_id": "g1",
                "scenario": "active_call",
                "raw_message_text": "",
                "selected_signals": ["on_call_now", "secrecy"],
                "active_pressure": True,
                "money_already_sent": False,
                "data_already_shared": False,
                "analyse_text": False,
            }
        )
    )
    assert stub.calls == 0
    resp = out["response"]
    assert resp.model_status == "skipped"
    assert resp.immediate_pause is True
    assert resp.risk_level == "high"


def test_money_already_sent_skips_gemini_and_returns_1930():
    stub = _CountingGeminiStub(
        GeminiCallResult(
            assessment=None, model_status="used", retry_count=0, token_usage=None, error_code=None
        )
    )
    graph = build_pause_graph(stub)  # type: ignore[arg-type]
    out = asyncio.run(
        graph.ainvoke(
            {
                "request_id": "g2",
                "scenario": "active_call",
                "raw_message_text": "I just transferred 20000 to them",
                "selected_signals": [],
                "active_pressure": True,
                "money_already_sent": True,
                "data_already_shared": False,
                "analyse_text": True,
            }
        )
    )
    assert stub.calls == 0
    resp = out["response"]
    assert resp.risk_level == "critical"
    assert any(r.id == "cybercrime_1930" for r in resp.reporting_routes)


def test_text_assessment_calls_gemini_once_and_enforces_floor():
    stub = _CountingGeminiStub(
        GeminiCallResult(
            assessment=GeminiAssessment(
                risk_level="caution",  # lower than deterministic critical floor
                signals=[
                    GeminiSignal(
                        signal="emotional_coercion",
                        evidence="stay on the video call",
                        evidence_source="quoted_text",
                        why_it_matters="They are keeping you isolated.",
                    )
                ],
                plain_summary="They are pressuring you with a fake arrest story.",
                next_actions=["Hang up"],
                verification_steps=["Check independently"],
                uncertainty=["Cannot verify identity from text."],
            ),
            model_status="used",
            retry_count=0,
            token_usage={"total_token_count": 120},
            error_code=None,
        )
    )
    graph = build_pause_graph(stub)  # type: ignore[arg-type]
    out = asyncio.run(
        graph.ainvoke(
            {
                "request_id": "g3",
                "scenario": "video_call",
                "raw_message_text": (
                    "They say they are from CBI, stay on the video call, do not tell family, "
                    "and transfer money now or be arrested."
                ),
                "selected_signals": ["on_call_now"],
                "active_pressure": True,
                "money_already_sent": False,
                "data_already_shared": False,
                "analyse_text": True,
            }
        )
    )
    assert stub.calls == 1
    resp = out["response"]
    assert resp.model_status == "used"
    assert resp.risk_level == "critical"  # deterministic floor preserved


def test_model_unavailable_falls_back_gracefully():
    stub = _CountingGeminiStub(
        GeminiCallResult(
            assessment=None,
            model_status="unavailable",
            retry_count=1,
            token_usage=None,
            error_code="API_ERROR_503",
        )
    )
    graph = build_pause_graph(stub)  # type: ignore[arg-type]
    out = asyncio.run(
        graph.ainvoke(
            {
                "request_id": "g4",
                "scenario": "active_call",
                "raw_message_text": "Read me the OTP within 5 minutes or your bank account will be frozen.",
                "selected_signals": [],
                "active_pressure": True,
                "money_already_sent": False,
                "data_already_shared": False,
                "analyse_text": True,
            }
        )
    )
    assert stub.calls == 1
    resp = out["response"]
    assert resp.model_status == "unavailable"
    assert resp.risk_level == "critical"
    assert len(resp.do_now) >= 2
