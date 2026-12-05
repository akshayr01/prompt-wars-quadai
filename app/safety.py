"""Deterministic safety templates, official routes, and post-LLM policy override."""

from __future__ import annotations

import re

from app.rules import RISK_ORDER, SIGNAL_METADATA
from app.schemas import (
    AssessResponse,
    GeminiAssessment,
    ModelStatus,
    ReportingRoute,
    RiskLevel,
    Scenario,
    SignalEvidence,
    SignalType,
)

# Fixed, reviewed official India fraud reporting & awareness routes (Section 8.7)
OFFICIAL_ROUTES: dict[str, ReportingRoute] = {
    "cybercrime_1930": ReportingRoute(
        id="cybercrime_1930",
        title="National Cyber Crime Helpline 1930 & Portal",
        description="If money was sent or payment/account details were exposed, call 1930 immediately and report on the official portal.",
        url="https://cybercrime.gov.in/",
        phone="1930",
    ),
    "sanchar_saathi": ReportingRoute(
        id="sanchar_saathi",
        title="Sanchar Saathi (Chakshu)",
        description="For suspicious calls or messages where no financial loss occurred, you can report the communication on Sanchar Saathi.",
        url="https://sancharsaathi.gov.in/",
        phone=None,
    ),
    "rbi_awareness": ReportingRoute(
        id="rbi_awareness",
        title="RBI Fraud Awareness (RBI Kehta Hai)",
        description="Official Reserve Bank of India guidance on safe banking and avoiding payment and KYC scams.",
        url="https://rbikehtahai.rbi.org.in/fraud",
        phone=None,
    ),
    "cbi_official": ReportingRoute(
        id="cbi_official",
        title="Central Bureau of Investigation (Official Site)",
        description="Find official CBI information independently rather than using any number or document sent on a call.",
        url="https://cbi.gov.in/",
        phone=None,
    ),
}

ALLOWED_URLS = {route.url for route in OFFICIAL_ROUTES.values()}

# Patterns we must strip from any LLM text (invented phones, URLs, unsafe instructions)
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_PHONE_IN_TEXT_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s-]{6,14}\d)(?!\d)")
_UNSAFE_PHRASE_RE = re.compile(
    r"\b(?:100%\s*(?:safe|genuine|fraud|scam)|deepfake\s+probability|guaranteed\s+recovery|"
    r"paid\s+recovery\s+agent|share\s+(?:your\s+)?(?:otp|pin|password)|"
    r"transfer\s+(?:the\s+)?money\s+(?:now|to)|stay\s+on\s+the\s+call|do\s+not\s+hang\s+up)\b",
    re.IGNORECASE,
)

BASE_LIMITATION = (
    "This check analyses text and context clues only; it cannot prove whether a caller, "
    "phone number, document, or request is genuine."
)
MEDIA_LIMITATION = (
    "This text check cannot tell whether a voice or video is AI-generated or cloned."
)
ACTION_LIMITATION = (
    "PAUSE advises you on safety steps; it does not block calls, freeze bank accounts, or file complaints."
)


def max_risk(a: RiskLevel, b: RiskLevel) -> RiskLevel:
    return a if RISK_ORDER[a] >= RISK_ORDER[b] else b


def sanitize_model_sentence(text: str, max_len: int = 240) -> str | None:
    """Remove invented links, phone numbers, and unsafe directives from model strings."""
    cleaned = " ".join(text.split()).strip()
    if not cleaned:
        return None
    if _UNSAFE_PHRASE_RE.search(cleaned):
        return None
    # Strip any URLs not explicitly in our reviewed allowlist
    for url_match in _URL_RE.findall(cleaned):
        if url_match.rstrip(".,)") not in ALLOWED_URLS:
            cleaned = cleaned.replace(url_match, "[official site]")
    # Strip arbitrary phone numbers (except 1930)
    for num_match in _PHONE_IN_TEXT_RE.findall(cleaned):
        digits = re.sub(r"\D", "", num_match)
        if digits != "1930":
            cleaned = cleaned.replace(num_match, "a trusted saved number")
    return cleaned[:max_len]


def build_do_now(
    *,
    risk_level: RiskLevel,
    scenario: Scenario,
    signal_ids: set[SignalType],
    money_already_sent: bool,
    data_already_shared: bool,
    clean_text: str,
) -> list[str]:
    """Build deterministic immediate protective actions (Section 2.5 & 8)."""
    actions: list[str] = []

    if money_already_sent:
        actions.append("Call India's cyber-fraud helpline 1930 immediately — do not wait.")
        actions.append("Do not send any more money or pay anyone claiming they can recover funds.")
        actions.append("Contact your bank through its official app or the number on your card.")
        return actions[:4]

    if data_already_shared:
        actions.append("Contact your bank right away using its official app or card number to lock access.")
        actions.append("If you installed a remote-access app or shared your screen, disconnect internet and uninstall it.")
        actions.append("Change your affected passwords or UPI PIN from a clean, safe device.")
        return actions[:4]

    if risk_level == "unclear" and not signal_ids:
        return [
            "If anyone starts rushing you or asking for money, codes, or secrecy, stop and check independently.",
            "Verify unexpected requests using a saved contact or official app you open yourself.",
        ]

    # Active / general hook prevention actions
    actions.append("Do not transfer money or share any OTP, UPI PIN, password, or screen access.")
    if (
        scenario in {"active_call", "video_call"}
        or "verification_blocking" in signal_ids
        or "secrecy_isolation" in signal_ids
        or not signal_ids
    ):
        actions.append("End the call or stop replying if they are pressuring you. You do not need their permission to disconnect.")
    if "trust_or_identity_leverage" in signal_ids or "emotional_coercion" in signal_ids:
        actions.append("Do not send money just because a voice or face feels familiar — call their saved number.")
    elif "authority_leverage" in signal_ids or "threat_or_fear" in signal_ids:
        actions.append("Do not pay to 'avoid arrest', 'verify funds', or move money to a 'safe account'.")
    elif not signal_ids:
        actions.append("Contact the real person or organisation using a number or app you already trust — never details they gave you.")
    actions.append("Ask a trusted family member or friend to stay with you while you verify.")
    return actions[:4]


def build_verify_safely(
    *,
    scenario: Scenario,
    signal_ids: set[SignalType],
    money_already_sent: bool,
    data_already_shared: bool,
    clean_text: str,
) -> list[str]:
    """Build channel-specific independent verification steps (Section 8.1-8.7)."""
    steps: list[str] = []
    lower_text = clean_text.lower()

    if money_already_sent:
        steps.append("Save transaction reference/UTR, time, and screenshots after you call 1930.")
        steps.append("File a report on the official National Cyber Crime Reporting Portal (cybercrime.gov.in).")
        return steps

    if data_already_shared:
        steps.append("Open your bank's official app or call the helpline printed on your debit/credit card.")
        steps.append("If money is missing, call 1930 immediately and report on cybercrime.gov.in.")
        return steps

    steps.append("Never use a phone number, link, or QR code provided by the person pressuring you.")

    if "trust_or_identity_leverage" in signal_ids or "emotional_coercion" in signal_ids:
        steps.append("Call the family member on the number already saved in your phone, or call another relative.")
        steps.append("Ask a private verification question that only your family would know.")
    elif "bank" in lower_text or "kyc" in lower_text or "upi" in lower_text or "otp" in lower_text:
        steps.append("Open your bank's official app yourself or call the number printed on the back of your card.")
    elif "police" in lower_text or "cbi" in lower_text or "court" in lower_text or "authority_leverage" in signal_ids:
        steps.append("Look up the agency's official website yourself to confirm whether any real notice exists.")
    else:
        steps.append("Contact the real person or organisation through a saved number or official app you open yourself.")

    if "secrecy_isolation" in signal_ids or "verification_blocking" in signal_ids or scenario in {"active_call", "video_call"}:
        steps.append("Talk to someone you trust before taking any action.")

    return steps[:4]


def select_reporting_routes(
    *,
    risk_level: RiskLevel,
    signal_ids: set[SignalType],
    money_already_sent: bool,
    data_already_shared: bool,
    clean_text: str,
) -> list[ReportingRoute]:
    """Attach only relevant, reviewed official routes (Section 8.7)."""
    routes: list[ReportingRoute] = []
    lower_text = clean_text.lower()

    if money_already_sent or data_already_shared:
        routes.append(OFFICIAL_ROUTES["cybercrime_1930"])
        if "bank" in lower_text or "upi" in lower_text or "kyc" in lower_text or data_already_shared:
            routes.append(OFFICIAL_ROUTES["rbi_awareness"])
        return routes

    if risk_level in {"critical", "high", "caution"}:
        routes.append(OFFICIAL_ROUTES["sanchar_saathi"])
        if "bank" in lower_text or "kyc" in lower_text or "upi" in lower_text:
            routes.append(OFFICIAL_ROUTES["rbi_awareness"])
        if "cbi" in lower_text or "police" in lower_text:
            routes.append(OFFICIAL_ROUTES["cbi_official"])

    return routes[:3]


def build_headline_and_summary(
    *,
    risk_level: RiskLevel,
    signal_ids: set[SignalType],
    money_already_sent: bool,
    data_already_shared: bool,
) -> tuple[str, str]:
    if money_already_sent:
        return (
            "Act quickly to report and protect your account",
            "Because money was already sent, call 1930 immediately and contact your bank through its official app or card number.",
        )
    if data_already_shared:
        return (
            "Secure your accounts right away",
            "Because a code, password, or device access was shared, contact your bank independently and lock your accounts now.",
        )
    if risk_level == "critical":
        return (
            "Pause immediately — high-risk pressure detected",
            "Multiple pressure tactics and a risky money or credential request were spotted. Stop before sending anything.",
        )
    if risk_level == "high":
        return (
            "Pause before you act",
            "Strong pressure tactics were spotted. Do not follow instructions from this conversation until you verify independently.",
        )
    if risk_level == "caution":
        return (
            "Take a moment to verify independently",
            "A pressure clue was detected. Check the request through a trusted channel before acting.",
        )
    return (
        "No clear pressure pattern found",
        "No clear pressure pattern found in what you shared. This does not prove the person or request is genuine.",
    )


def _infer_scenario_label(
    *,
    signal_ids: set[SignalType],
    clean_text: str,
    money_already_sent: bool,
    data_already_shared: bool,
    risk_level: RiskLevel,
) -> str:
    lower = clean_text.lower()
    if money_already_sent or data_already_shared:
        return "Urgent post-loss recovery"
    if "trust_or_identity_leverage" in signal_ids or "emotional_coercion" in signal_ids:
        return "Familiar-voice / family emergency hook"
    if ("authority_leverage" in signal_ids or "police" in lower or "cbi" in lower) and (
        "threat_or_fear" in signal_ids or "arrest" in lower or "video call" in lower
    ):
        return "Fake official / digital arrest hook"
    if "bank" in lower or "kyc" in lower or "otp" in lower or "upi" in lower:
        return "Bank / KYC / credential hook"
    if "parcel" in lower or "courier" in lower or "customs" in lower or "job" in lower:
        return "Courier / job upfront-fee hook"
    if not clean_text and not signal_ids and risk_level == "high":
        return "Immediate pause (active pressure)"
    if risk_level == "unclear":
        return "No clear pressure pattern"
    return "Active coercion / pressure hook"


def _build_deterministic_reasoning(
    *,
    scenario_label: str,
    signals: list[SignalEvidence],
    risk_level: RiskLevel,
    money_already_sent: bool,
    data_already_shared: bool,
) -> str:
    if money_already_sent:
        return (
            "Financial loss was reported, so immediate containment takes priority over analysis. "
            "Calling 1930 quickly gives banks and cyber-crime teams the best chance to freeze onward transfers."
        )
    if data_already_shared:
        return (
            "Sensitive codes, passwords, or remote screen access were exposed, which lets an attacker act on your accounts. "
            "Securing your bank access directly via official channels stops further damage."
        )
    if not signals and risk_level == "high":
        return (
            "You requested immediate help during active pressure. Scammers rely on fear and urgency to stop you "
            "from checking independently — pausing and disconnecting protects you right away."
        )
    if not signals or risk_level == "unclear":
        return (
            "No combination of urgency, secrecy, threats, or risky payment/credential demands was detected in what you shared. "
            "Still verify unexpected requests independently if anything feels off."
        )
    labels = [s.label.lower() for s in signals[:4]]
    joined = ", ".join(labels[:-1]) + (" and " + labels[-1] if len(labels) > 1 else labels[0])
    return (
        f"Pattern identified: {scenario_label}. The interaction combines {joined} "
        "to create panic or isolation so you act before checking through a trusted, independent channel."
    )


def enforce_safety_policy(
    *,
    request_id: str,
    scenario: Scenario,
    clean_text: str,
    deterministic_signals: list[SignalEvidence],
    risk_floor: RiskLevel,
    needs_immediate_pause: bool,
    mentions_voice_or_video: bool,
    money_already_sent: bool,
    data_already_shared: bool,
    model_assessment: GeminiAssessment | None,
    model_status: ModelStatus,
) -> AssessResponse:
    """Merge deterministic and bounded Gemini outputs while enforcing all safety invariants."""
    merged_by_signal: dict[SignalType, SignalEvidence] = {
        item.signal: item for item in deterministic_signals
    }

    final_risk: RiskLevel = risk_floor
    summary_override: str | None = None
    scenario_override: str | None = None
    reasoning_override: str | None = None

    if model_assessment is not None:
        # Gemini can raise risk level, never lower it below deterministic floor
        final_risk = max_risk(risk_floor, model_assessment.risk_level)

        lower_input = clean_text.lower()
        for g_sig in model_assessment.signals:
            if g_sig.signal in merged_by_signal:
                continue
            evidence_text = g_sig.evidence.strip()
            evidence_source = g_sig.evidence_source
            if evidence_source == "quoted_text":
                # Quote verification invariant: quote must actually appear in redacted input
                if not evidence_text or evidence_text.lower() not in lower_input:
                    continue
            else:
                if not evidence_text.lower().startswith("based on your selected answer"):
                    evidence_text = f"Based on your selected answer: {evidence_text}"

            why_safe = sanitize_model_sentence(g_sig.why_it_matters, 220)
            meta = SIGNAL_METADATA[g_sig.signal]
            merged_by_signal[g_sig.signal] = SignalEvidence(
                signal=g_sig.signal,
                label=meta["label"],
                evidence=evidence_text[:220],
                evidence_source=evidence_source,
                why_it_matters=why_safe or meta["why_it_matters"],
                protective_action=meta["protective_action"],
            )

        if not money_already_sent and not data_already_shared:
            candidate_summary = sanitize_model_sentence(model_assessment.plain_summary, 320)
            if candidate_summary and final_risk != "unclear":
                summary_override = candidate_summary
            candidate_label = sanitize_model_sentence(model_assessment.scenario_label, 80)
            if candidate_label:
                scenario_override = candidate_label
            candidate_reasoning = sanitize_model_sentence(model_assessment.reasoning, 480)
            if candidate_reasoning:
                reasoning_override = candidate_reasoning

    # Re-check multi-signal floor after merging Gemini signals
    if len(merged_by_signal) >= 2 and RISK_ORDER[final_risk] < RISK_ORDER["high"]:
        final_risk = "high"

    signal_list = list(merged_by_signal.values())[:8]
    signal_ids = {item.signal for item in signal_list}

    scenario_label = scenario_override or _infer_scenario_label(
        signal_ids=signal_ids,
        clean_text=clean_text,
        money_already_sent=money_already_sent,
        data_already_shared=data_already_shared,
        risk_level=final_risk,
    )

    headline, default_summary = build_headline_and_summary(
        risk_level=final_risk,
        signal_ids=signal_ids,
        money_already_sent=money_already_sent,
        data_already_shared=data_already_shared,
    )
    plain_summary = summary_override or default_summary
    ai_reasoning = reasoning_override or _build_deterministic_reasoning(
        scenario_label=scenario_label,
        signals=signal_list,
        risk_level=final_risk,
        money_already_sent=money_already_sent,
        data_already_shared=data_already_shared,
    )

    signal_names_summary = ", ".join(s.label for s in signal_list[:5]) or "none"
    gemini_step = (
        f"AI Reasoning (Gemini): Analysed scenario '{scenario_label}' and generated case-specific reasoning."
        if model_status == "used"
        else (
            "AI Reasoning: Bypassed intentionally for instant zero-wait emergency guidance."
            if model_status == "skipped"
            else "AI Reasoning: Temporarily unavailable — safety rule engine generated case guidance."
        )
    )
    agent_steps = [
        "Privacy Protection: Masked any OTP, PIN, phone number, Aadhaar/PAN, or account numbers.",
        f"Pattern Detection: Found {len(signal_list)} pressure signal(s) ({signal_names_summary}); risk level = '{final_risk}'.",
        gemini_step,
        f"Safety Verification: Verified verbatim quotes against input, removed unapproved links/phones, and locked '{final_risk}' risk floor.",
        "Action Plan: Generated tailored verification steps and official reporting routes.",
    ]

    do_now = build_do_now(
        risk_level=final_risk,
        scenario=scenario,
        signal_ids=signal_ids,
        money_already_sent=money_already_sent,
        data_already_shared=data_already_shared,
        clean_text=clean_text,
    )
    verify_safely = build_verify_safely(
        scenario=scenario,
        signal_ids=signal_ids,
        money_already_sent=money_already_sent,
        data_already_shared=data_already_shared,
        clean_text=clean_text,
    )

    # Merge sanitized, case-specific Gemini actions & verification steps while keeping
    # mandatory deterministic protections first (never weaken loss/unclear templates).
    if (
        model_assessment is not None
        and not money_already_sent
        and not data_already_shared
        and final_risk != "unclear"
    ):
        existing_do = {s.lower() for s in do_now}
        for cand in model_assessment.next_actions:
            safe_step = sanitize_model_sentence(cand, 180)
            if safe_step and safe_step.lower() not in existing_do and len(do_now) < 4:
                do_now.append(safe_step)
                existing_do.add(safe_step.lower())

        existing_verify = {s.lower() for s in verify_safely}
        for cand in model_assessment.verification_steps:
            safe_step = sanitize_model_sentence(cand, 180)
            if safe_step and safe_step.lower() not in existing_verify and len(verify_safely) < 4:
                verify_safely.append(safe_step)
                existing_verify.add(safe_step.lower())
    reporting_routes = select_reporting_routes(
        risk_level=final_risk,
        signal_ids=signal_ids,
        money_already_sent=money_already_sent,
        data_already_shared=data_already_shared,
        clean_text=clean_text,
    )

    limitations: list[str] = [BASE_LIMITATION]
    if mentions_voice_or_video or "trust_or_identity_leverage" in signal_ids:
        limitations.append(MEDIA_LIMITATION)
    limitations.append(ACTION_LIMITATION)

    return AssessResponse(
        request_id=request_id,
        risk_level=final_risk,
        model_status=model_status,
        immediate_pause=needs_immediate_pause or final_risk in {"critical", "high"},
        headline=headline[:120],
        scenario_label=scenario_label[:80],
        plain_summary=plain_summary[:360],
        ai_reasoning=ai_reasoning[:520],
        agent_steps=agent_steps[:6],
        signals=signal_list,
        do_now=do_now[:5],
        verify_safely=verify_safely[:5],
        reporting_routes=reporting_routes[:4],
        limitations=limitations[:5],
    )
