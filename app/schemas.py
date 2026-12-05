"""Strict Pydantic contracts for requests, internal graph state, and responses."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Scenario = Literal["active_call", "video_call", "message", "other"]

SelectedSignal = Literal[
    "on_call_now",
    "money_request",
    "credential_or_access",
    "secrecy",
    "stay_on_line",
    "urgency",
    "threat",
    "authority_claim",
    "family_claim",
]

SignalType = Literal[
    "authority_leverage",
    "threat_or_fear",
    "urgency_deadline",
    "secrecy_isolation",
    "trust_or_identity_leverage",
    "emotional_coercion",
    "money_or_data_request",
    "verification_blocking",
]

RiskLevel = Literal["critical", "high", "caution", "unclear"]
ModelStatus = Literal["used", "skipped", "unavailable"]
EvidenceSource = Literal["quoted_text", "selected_context"]
TargetLanguage = Literal["hi", "kn", "ta", "te", "bn", "mr"]


class TranslateSignalIn(BaseModel):
    """Safe guidance text fields of a detected signal for optional translation."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=60)
    why_it_matters: str = Field(min_length=1, max_length=240)
    protective_action: str = Field(min_length=1, max_length=240)


class TranslateRequest(BaseModel):
    """Inbound payload for translating rendered guidance cards (no raw transcripts)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    target_language: TargetLanguage
    headline: str = Field(min_length=1, max_length=140)
    plain_summary: str = Field(min_length=1, max_length=380)
    do_now: list[str] = Field(default_factory=list, max_length=5)
    verify_safely: list[str] = Field(default_factory=list, max_length=5)
    limitations: list[str] = Field(default_factory=list, max_length=5)
    signals: list[TranslateSignalIn] = Field(default_factory=list, max_length=8)


class TranslateResponse(BaseModel):
    """Translated guidance fields returned to the browser."""

    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=64)
    target_language: TargetLanguage
    translation_status: Literal["used", "unavailable"]
    headline: str = Field(min_length=1, max_length=300)
    plain_summary: str = Field(min_length=1, max_length=700)
    do_now: list[str] = Field(default_factory=list, max_length=5)
    verify_safely: list[str] = Field(default_factory=list, max_length=5)
    limitations: list[str] = Field(default_factory=list, max_length=5)
    signals: list[TranslateSignalIn] = Field(default_factory=list, max_length=8)


class AssessRequest(BaseModel):
    """Inbound assessment payload from the PAUSE web client."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    scenario: Scenario = "other"
    message_text: str = Field(default="", max_length=4000)
    selected_signals: list[SelectedSignal] = Field(default_factory=list, max_length=8)
    active_pressure: bool = False
    money_already_sent: bool = False
    data_already_shared: bool = False
    analyse_text: bool = True

    @field_validator("selected_signals")
    @classmethod
    def deduplicate_signals(cls, values: list[SelectedSignal]) -> list[SelectedSignal]:
        seen: list[SelectedSignal] = []
        for item in values:
            if item not in seen:
                seen.append(item)
        return seen[:8]


class SignalEvidence(BaseModel):
    """One explainable hook signal tied to evidence and protective action."""

    model_config = ConfigDict(extra="forbid")

    signal: SignalType
    label: str = Field(min_length=1, max_length=60)
    evidence: str = Field(min_length=1, max_length=240)
    evidence_source: EvidenceSource
    why_it_matters: str = Field(min_length=1, max_length=240)
    protective_action: str = Field(min_length=1, max_length=240)


class ReportingRoute(BaseModel):
    """Reviewed official reporting or awareness route."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=260)
    url: str = Field(min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=32)


class AssessResponse(BaseModel):
    """Outbound assessment payload returned to the browser."""

    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=64)
    risk_level: RiskLevel
    model_status: ModelStatus
    immediate_pause: bool
    headline: str = Field(min_length=1, max_length=120)
    scenario_label: str = Field(default="Hook-stage pressure check", min_length=1, max_length=80)
    plain_summary: str = Field(min_length=1, max_length=360)
    ai_reasoning: str = Field(default="", max_length=520)
    agent_steps: list[str] = Field(default_factory=list, max_length=6)
    signals: list[SignalEvidence] = Field(default_factory=list, max_length=8)
    do_now: list[str] = Field(default_factory=list, max_length=5)
    verify_safely: list[str] = Field(default_factory=list, max_length=5)
    reporting_routes: list[ReportingRoute] = Field(default_factory=list, max_length=4)
    limitations: list[str] = Field(default_factory=list, max_length=5)


class GeminiSignal(BaseModel):
    """Compact signal schema returned by Vertex AI Gemini."""

    model_config = ConfigDict(extra="forbid")

    signal: SignalType
    evidence: str = Field(min_length=1, max_length=200)
    evidence_source: EvidenceSource
    why_it_matters: str = Field(min_length=1, max_length=200)


class GeminiAssessment(BaseModel):
    """Structured JSON output expected from the bounded Gemini call."""

    model_config = ConfigDict(extra="forbid")

    risk_level: RiskLevel
    scenario_label: str = Field(default="Hook-stage pressure check", min_length=1, max_length=80)
    signals: list[GeminiSignal] = Field(default_factory=list, max_length=6)
    plain_summary: str = Field(min_length=1, max_length=320)
    reasoning: str = Field(default="", max_length=480)
    next_actions: list[str] = Field(default_factory=list, max_length=4)
    verification_steps: list[str] = Field(default_factory=list, max_length=4)
    uncertainty: list[str] = Field(default_factory=list, max_length=3)
