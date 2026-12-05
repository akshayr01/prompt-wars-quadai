"""Tests for strict Pydantic request/response contracts."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas import AssessRequest


def test_valid_request_accepted_and_deduplicated():
    req = AssessRequest(
        scenario="video_call",
        message_text="  Stay on the call  ",
        selected_signals=["urgency", "urgency", "secrecy"],
        active_pressure=True,
    )
    assert req.message_text == "Stay on the call"
    assert req.selected_signals == ["urgency", "secrecy"]


def test_invalid_enum_and_unknown_field_rejected():
    with pytest.raises(ValidationError):
        AssessRequest(scenario="unknown_channel")  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        AssessRequest(selected_signals=["not_in_allowlist"])  # type: ignore[list-item]

    with pytest.raises(ValidationError):
        AssessRequest(phone_number="9876543210")  # type: ignore[call-arg]


def test_oversized_text_and_too_many_signals_rejected():
    with pytest.raises(ValidationError):
        AssessRequest(message_text="a" * 4001)

    with pytest.raises(ValidationError):
        AssessRequest(selected_signals=["urgency"] * 9)  # type: ignore[arg-type]
