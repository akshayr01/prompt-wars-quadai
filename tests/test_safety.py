"""Tests for fixed safety guidance, reporting routes, and policy overrides."""

from __future__ import annotations

from app.rules import run_deterministic_triage
from app.safety import MEDIA_LIMITATION, enforce_safety_policy
from app.schemas import GeminiAssessment, GeminiSignal


def test_money_already_sent_shows_1930_and_portal():
    triage = run_deterministic_triage(
        clean_text="",
        selected_signals=[],
        scenario="active_call",
        active_pressure=True,
        money_already_sent=True,
        data_already_shared=False,
    )
    resp = enforce_safety_policy(
        request_id="req1",
        scenario="active_call",
        clean_text="",
        deterministic_signals=triage.signals,
        risk_floor=triage.risk_floor,
        needs_immediate_pause=triage.needs_immediate_pause,
        mentions_voice_or_video=triage.mentions_voice_or_video,
        money_already_sent=True,
        data_already_shared=False,
        model_assessment=None,
        model_status="skipped",
    )
    assert resp.risk_level == "critical"
    assert any("1930" in action for action in resp.do_now)
    route_ids = {r.id for r in resp.reporting_routes}
    assert "cybercrime_1930" in route_ids
    assert "sanchar_saathi" not in route_ids


def test_suspicious_call_without_loss_does_not_replace_with_1930():
    text = "They say stay on the call and keep this secret or your SIM will be blocked."
    triage = run_deterministic_triage(
        clean_text=text,
        selected_signals=[],
        scenario="active_call",
        active_pressure=True,
        money_already_sent=False,
        data_already_shared=False,
    )
    resp = enforce_safety_policy(
        request_id="req2",
        scenario="active_call",
        clean_text=text,
        deterministic_signals=triage.signals,
        risk_floor=triage.risk_floor,
        needs_immediate_pause=triage.needs_immediate_pause,
        mentions_voice_or_video=triage.mentions_voice_or_video,
        money_already_sent=False,
        data_already_shared=False,
        model_assessment=None,
        model_status="skipped",
    )
    route_ids = {r.id for r in resp.reporting_routes}
    assert "sanchar_saathi" in route_ids
    assert "cybercrime_1930" not in route_ids
    assert MEDIA_LIMITATION in resp.limitations


def test_policy_override_prevents_downgrade_and_strips_invented_data():
    text = "They told me not to tell anyone and transfer money within 10 minutes."
    triage = run_deterministic_triage(
        clean_text=text,
        selected_signals=["money_request"],
        scenario="active_call",
        active_pressure=True,
        money_already_sent=False,
        data_already_shared=False,
    )
    # Malicious or confused Gemini output trying to downgrade risk & inject fake phone/URL/quote
    bad_gemini = GeminiAssessment(
        risk_level="unclear",
        signals=[
            GeminiSignal(
                signal="authority_leverage",
                evidence="This quote does not exist in input",
                evidence_source="quoted_text",
                why_it_matters="Call 9999988888 or visit https://fake-bank.example.com",
            ),
            GeminiSignal(
                signal="emotional_coercion",
                evidence="transfer money within 10 minutes",
                evidence_source="quoted_text",
                why_it_matters="Visit https://evil.example.org or call +91 9811122233",
            ),
        ],
        plain_summary="Share your OTP now and stay on the call.",
        next_actions=["Pay now"],
        verification_steps=[],
        uncertainty=[],
    )
    resp = enforce_safety_policy(
        request_id="req3",
        scenario="active_call",
        clean_text=text,
        deterministic_signals=triage.signals,
        risk_floor=triage.risk_floor,
        needs_immediate_pause=triage.needs_immediate_pause,
        mentions_voice_or_video=triage.mentions_voice_or_video,
        money_already_sent=False,
        data_already_shared=False,
        model_assessment=bad_gemini,
        model_status="used",
    )
    assert resp.risk_level == "critical"
    assert "Share your OTP" not in resp.plain_summary
    all_text = " ".join(s.evidence + " " + s.why_it_matters for s in resp.signals)
    assert "This quote does not exist" not in all_text
    assert "fake-bank.example.com" not in all_text
    assert "evil.example.org" not in all_text
    assert "9811122233" not in all_text
