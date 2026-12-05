"""Small, auditable LangGraph StateGraph for hook-stage scam interruption."""

from __future__ import annotations

from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from app.rules import normalise_and_redact, run_deterministic_triage
from app.safety import enforce_safety_policy
from app.schemas import (
    AssessResponse,
    GeminiAssessment,
    ModelStatus,
    RiskLevel,
    Scenario,
    SelectedSignal,
    SignalEvidence,
)
from app.services.gemini import GeminiBusyError, GeminiHookService


class PauseGraphState(TypedDict, total=False):
    request_id: str
    scenario: Scenario
    raw_message_text: str
    user_context: str
    selected_signals: list[SelectedSignal]
    active_pressure: bool
    money_already_sent: bool
    data_already_shared: bool
    analyse_text: bool
    rule_signals: list[SignalEvidence]
    risk_floor: RiskLevel
    needs_immediate_pause: bool
    mentions_voice_or_video: bool
    model_assessment: GeminiAssessment | None
    model_status: ModelStatus
    retry_count: int
    token_usage: dict[str, int] | None
    error_code: str | None
    response: AssessResponse


def _normalise_input(state: PauseGraphState) -> PauseGraphState:
    clean_text = normalise_and_redact(state.get("raw_message_text", ""))
    return {
        "user_context": clean_text,
        "model_assessment": None,
        "model_status": "skipped",
        "retry_count": 0,
        "token_usage": None,
        "error_code": None,
    }


def _detect_hook_signals(state: PauseGraphState) -> PauseGraphState:
    triage = run_deterministic_triage(
        clean_text=state.get("user_context", ""),
        selected_signals=state.get("selected_signals", []),
        scenario=state.get("scenario", "other"),
        active_pressure=bool(state.get("active_pressure", False)),
        money_already_sent=bool(state.get("money_already_sent", False)),
        data_already_shared=bool(state.get("data_already_shared", False)),
    )
    return {
        "rule_signals": triage.signals,
        "risk_floor": triage.risk_floor,
        "needs_immediate_pause": triage.needs_immediate_pause,
        "mentions_voice_or_video": triage.mentions_voice_or_video,
    }


def _route_after_triage(state: PauseGraphState) -> Literal["assess_with_gemini", "enforce_safety_policy"]:
    """Skip model inference for no-text emergency or already-lost paths."""
    if state.get("money_already_sent") or state.get("data_already_shared"):
        return "enforce_safety_policy"
    if not state.get("analyse_text", True):
        return "enforce_safety_policy"
    has_text = bool(state.get("user_context", "").strip())
    if not has_text:
        return "enforce_safety_policy"
    return "assess_with_gemini"


def _enforce_safety_policy(state: PauseGraphState) -> PauseGraphState:
    response = enforce_safety_policy(
        request_id=state["request_id"],
        scenario=state.get("scenario", "other"),
        clean_text=state.get("user_context", ""),
        deterministic_signals=state.get("rule_signals", []),
        risk_floor=state.get("risk_floor", "unclear"),
        needs_immediate_pause=bool(state.get("needs_immediate_pause", False)),
        mentions_voice_or_video=bool(state.get("mentions_voice_or_video", False)),
        money_already_sent=bool(state.get("money_already_sent", False)),
        data_already_shared=bool(state.get("data_already_shared", False)),
        model_assessment=state.get("model_assessment"),
        model_status=state.get("model_status", "skipped"),
    )
    return {"response": response}


def _compose_action_plan(state: PauseGraphState) -> PauseGraphState:
    """Final deterministic node ensuring response invariants and ordering."""
    return {"response": state["response"]}


def build_pause_graph(gemini_service: GeminiHookService):
    """Compile the bounded single-shot LangGraph StateGraph."""

    async def _assess_with_gemini(state: PauseGraphState) -> PauseGraphState:
        try:
            result = await gemini_service.assess_hook(
                scenario=state.get("scenario", "other"),
                clean_text=state.get("user_context", ""),
                selected_signals=state.get("selected_signals", []),
            )
        except GeminiBusyError:
            # Propagate busy signal so API can return HTTP 503 with deterministic safety card
            raise

        return {
            "model_assessment": result.assessment,
            "model_status": result.model_status,
            "retry_count": result.retry_count,
            "token_usage": result.token_usage,
            "error_code": result.error_code,
        }

    builder = StateGraph(PauseGraphState)
    builder.add_node("normalise_input", _normalise_input)
    builder.add_node("detect_hook_signals", _detect_hook_signals)
    builder.add_node("assess_with_gemini", _assess_with_gemini)
    builder.add_node("enforce_safety_policy", _enforce_safety_policy)
    builder.add_node("compose_action_plan", _compose_action_plan)

    builder.add_edge(START, "normalise_input")
    builder.add_edge("normalise_input", "detect_hook_signals")
    builder.add_conditional_edges(
        "detect_hook_signals",
        _route_after_triage,
        {
            "assess_with_gemini": "assess_with_gemini",
            "enforce_safety_policy": "enforce_safety_policy",
        },
    )
    builder.add_edge("assess_with_gemini", "enforce_safety_policy")
    builder.add_edge("enforce_safety_policy", "compose_action_plan")
    builder.add_edge("compose_action_plan", END)

    return builder.compile()
