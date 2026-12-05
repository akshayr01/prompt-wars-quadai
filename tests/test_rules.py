"""Tests for deterministic hook taxonomy, combination logic, and redaction."""

from __future__ import annotations

from app.rules import normalise_and_redact, run_deterministic_triage


def test_fake_police_cbi_digital_arrest_scenario():
    text = (
        "A caller says they are from the police/CBI. They claim my Aadhaar is linked to a parcel "
        "containing illegal items. They say I must stay on the video call, must not tell my family, "
        "and must transfer money to a 'safe account' within 15 minutes or I will be arrested."
    )
    triage = run_deterministic_triage(
        clean_text=normalise_and_redact(text),
        selected_signals=["on_call_now"],
        scenario="video_call",
        active_pressure=True,
        money_already_sent=False,
        data_already_shared=False,
    )
    sigs = set(triage.detected_signal_ids)
    assert triage.risk_floor == "critical"
    assert triage.needs_immediate_pause is True
    assert triage.mentions_voice_or_video is True
    assert {
        "authority_leverage",
        "threat_or_fear",
        "urgency_deadline",
        "secrecy_isolation",
        "verification_blocking",
        "money_or_data_request",
    }.issubset(sigs)
    for item in triage.signals:
        if item.evidence_source == "quoted_text":
            assert item.evidence in text


def test_family_emergency_voice_clone_scenario():
    text = (
        "Someone who sounds like my daughter says she has been in an accident and needs money "
        "immediately. She says not to call her usual number because she has lost her phone "
        "and tells me to send the money to a friend's UPI ID."
    )
    triage = run_deterministic_triage(
        clean_text=normalise_and_redact(text),
        selected_signals=["family_claim"],
        scenario="active_call",
        active_pressure=True,
        money_already_sent=False,
        data_already_shared=False,
    )
    sigs = set(triage.detected_signal_ids)
    assert triage.risk_floor == "critical"
    assert triage.mentions_voice_or_video is True
    assert {
        "trust_or_identity_leverage",
        "emotional_coercion",
        "urgency_deadline",
        "verification_blocking",
        "money_or_data_request",
    }.issubset(sigs)


def test_bank_kyc_otp_deadline_scenario():
    text = (
        "From bank verification department: Your KYC expired and your account will be frozen "
        "within 10 minutes. Read me the OTP right now."
    )
    triage = run_deterministic_triage(
        clean_text=normalise_and_redact(text),
        selected_signals=[],
        scenario="active_call",
        active_pressure=True,
        money_already_sent=False,
        data_already_shared=False,
    )
    sigs = set(triage.detected_signal_ids)
    assert triage.risk_floor == "critical"
    assert {"authority_leverage", "threat_or_fear", "urgency_deadline", "money_or_data_request"}.issubset(sigs)


def test_courier_parcel_and_job_fee_scenarios():
    courier_text = (
        "From DHL customs: parcel seized with illegal items. Keep this confidential and pay the "
        "clearance fee immediately."
    )
    courier = run_deterministic_triage(
        clean_text=courier_text,
        selected_signals=[],
        scenario="message",
        active_pressure=False,
        money_already_sent=False,
        data_already_shared=False,
    )
    assert courier.risk_floor == "critical"
    assert "secrecy_isolation" in courier.detected_signal_ids

    job_text = "Job offer confirmed! Pay the training fee today or lose the seat immediately."
    job = run_deterministic_triage(
        clean_text=job_text,
        selected_signals=[],
        scenario="message",
        active_pressure=False,
        money_already_sent=False,
        data_already_shared=False,
    )
    assert job.risk_floor in {"high", "critical"}
    assert {"urgency_deadline", "money_or_data_request"}.issubset(set(job.detected_signal_ids))


def test_neutral_family_message_is_not_flagged_as_scam():
    for neutral in (
        "Hi Mom, I reached home safely. Let us talk tonight over dinner.",
        "Please reply soon when you are free.",
        "I saw a police car near the bank on MG Road today.",
    ):
        triage = run_deterministic_triage(
            clean_text=normalise_and_redact(neutral),
            selected_signals=[],
            scenario="message",
            active_pressure=False,
            money_already_sent=False,
            data_already_shared=False,
        )
        assert triage.risk_floor == "unclear"
        assert triage.signals == []
        assert triage.needs_immediate_pause is False


def test_selected_context_not_labelled_as_quote():
    triage = run_deterministic_triage(
        clean_text="",
        selected_signals=["secrecy", "stay_on_line"],
        scenario="active_call",
        active_pressure=True,
        money_already_sent=False,
        data_already_shared=False,
    )
    assert triage.risk_floor == "high"
    assert triage.needs_immediate_pause is True
    assert all(sig.evidence_source == "selected_context" for sig in triage.signals)
    assert all(sig.evidence.startswith("Based on your selected answer:") for sig in triage.signals)


def test_redaction_strips_otp_phone_aadhaar_pan_upi_and_email():
    raw = (
        "My OTP is 482910, UPI PIN 1234, phone +91 9876543210, "
        "Aadhaar 1234 5678 9012, PAN ABCDE1234F, email user@example.com, "
        "upi testuser@okicici, account 12345678901234. Transfer within 15 minutes."
    )
    redacted = normalise_and_redact(raw)
    assert "482910" not in redacted
    assert "1234" not in redacted
    assert "9876543210" not in redacted
    assert "9012" not in redacted
    assert "ABCDE1234F" not in redacted
    assert "user@example.com" not in redacted
    assert "testuser@okicici" not in redacted
    assert "12345678901234" not in redacted
    assert "15 minutes" in redacted
