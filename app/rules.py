"""Deterministic hook-stage signal taxonomy, redaction, and pre-triage rules."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.schemas import RiskLevel, Scenario, SelectedSignal, SignalEvidence, SignalType

RISK_ORDER: dict[RiskLevel, int] = {
    "unclear": 0,
    "caution": 1,
    "high": 2,
    "critical": 3,
}

SIGNAL_METADATA: dict[SignalType, dict[str, str]] = {
    "authority_leverage": {
        "label": "Authority claim",
        "why_it_matters": "Scammers impersonate police, CBI, banks, or agencies so you obey without checking.",
        "protective_action": "Verify the claim independently through an official website or number you find yourself.",
    },
    "threat_or_fear": {
        "label": "Threat",
        "why_it_matters": "Fear of arrest, legal trouble, or an account freeze is used to make you panic and comply.",
        "protective_action": "Stop and take a breath. Do not pay money to avoid a threat.",
    },
    "urgency_deadline": {
        "label": "Urgency",
        "why_it_matters": "Artificial deadlines push you to act before you can stop and verify.",
        "protective_action": "Refuse any countdown. A real matter can wait while you check safely.",
    },
    "secrecy_isolation": {
        "label": "Secrecy",
        "why_it_matters": "A scammer may try to stop you from getting a second opinion.",
        "protective_action": "Contact someone you trust using a saved number right away.",
    },
    "trust_or_identity_leverage": {
        "label": "Trust or identity claim",
        "why_it_matters": "A familiar-sounding voice, video, or family claim is not proof of identity.",
        "protective_action": "Call the person back on the number already saved in your contacts.",
    },
    "emotional_coercion": {
        "label": "Emotional pressure",
        "why_it_matters": "Emergency or distress stories are used to bypass calm checking.",
        "protective_action": "Verify the story through another trusted family member before sending anything.",
    },
    "money_or_data_request": {
        "label": "Risky request",
        "why_it_matters": "Legitimate officials and banks never ask for OTPs, PINs, screen sharing, or 'safe account' transfers.",
        "protective_action": "Do not transfer money or share any code, PIN, password, or screen access.",
    },
    "verification_blocking": {
        "label": "Verification blocking",
        "why_it_matters": "Telling you not to hang up or call back keeps you trapped inside their story.",
        "protective_action": "Disconnect now. You do not need their permission to hang up.",
    },
}

SELECTED_SIGNAL_MAP: dict[SelectedSignal, tuple[SignalType, str]] = {
    "on_call_now": (
        "verification_blocking",
        "Based on your selected answer: You are on a live call or video call right now.",
    ),
    "money_request": (
        "money_or_data_request",
        "Based on your selected answer: They are asking you to send money.",
    ),
    "credential_or_access": (
        "money_or_data_request",
        "Based on your selected answer: They are asking for a code, PIN, password, or screen access.",
    ),
    "secrecy": (
        "secrecy_isolation",
        "Based on your selected answer: They told you not to tell anyone or to keep this secret.",
    ),
    "stay_on_line": (
        "verification_blocking",
        "Based on your selected answer: They told you not to disconnect.",
    ),
    "urgency": (
        "urgency_deadline",
        "Based on your selected answer: They are pushing an urgent deadline.",
    ),
    "threat": (
        "threat_or_fear",
        "Based on your selected answer: They are threatening arrest, legal action, or an account freeze.",
    ),
    "authority_claim": (
        "authority_leverage",
        "Based on your selected answer: They claim to be police, CBI, a bank, courier, or official.",
    ),
    "family_claim": (
        "trust_or_identity_leverage",
        "Based on your selected answer: They claim to be a family member or someone you know.",
    ),
}

# Redaction patterns (run before Gemini or any quote extraction)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SENSITIVE_CODE_RE = re.compile(
    r"\b((?:otp|pin|upi\s*pin|cvv|passcode|password|verification\s*code|recovery\s*code)"
    r"(?:\s*(?:is|:|=|-))?\s*)([A-Za-z0-9]{4,10})\b",
    re.IGNORECASE,
)
_AADHAAR_RE = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_LONG_DIGITS_RE = re.compile(r"\b(?:\d[\s-]?){9,18}\d\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+91[\s-]?|0)?[6-9]\d{9}(?!\d)")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_UPI_HANDLE_RE = re.compile(
    r"\b[A-Za-z0-9._-]{3,}@(?:ok[a-z]+|ybl|paytm|upi|ibl|axl|sbi|icici|hdfcbank|kotak)\b",
    re.IGNORECASE,
)


def normalise_and_redact(raw_text: str, max_chars: int = 4000) -> str:
    """Normalise whitespace/control chars and redact secret-like/PII values."""
    if not raw_text:
        return ""
    cleaned = _CONTROL_CHARS_RE.sub("", raw_text)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    cleaned = cleaned[:max_chars]

    cleaned = _EMAIL_RE.sub("[REDACTED_EMAIL]", cleaned)
    cleaned = _UPI_HANDLE_RE.sub("[REDACTED_UPI]", cleaned)
    cleaned = _SENSITIVE_CODE_RE.sub(r"\1[REDACTED_CODE]", cleaned)
    cleaned = _PAN_RE.sub("[REDACTED_ID]", cleaned)
    cleaned = _AADHAAR_RE.sub("[REDACTED_ID]", cleaned)
    cleaned = _PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    cleaned = _LONG_DIGITS_RE.sub("[REDACTED_NUMBER]", cleaned)
    return cleaned


# Pattern definitions for each of the 8 hook taxonomy signals.
# Patterns focus on coercion/pressure phrasing rather than isolated nouns like "bank" alone.
_SIGNAL_PATTERNS: dict[SignalType, list[re.Pattern[str]]] = {
    "money_or_data_request": [
        re.compile(
            r"\b(?:transfer|send|pay|deposit)\s+(?:the\s+)?(?:money|funds|amount|cash|rs\.?|inr|\u20b9)"
            r"|\b(?:safe\s+account|release\s+fee|verification\s+fee|training\s+fee|clearance\s+fee|upfront\s+fee|customs\s+fee|security\s+deposit)\b"
            r"|\b(?:scan\s+(?:the\s+)?qr|approve\s+(?:the\s+)?(?:collect|upi|payment)\s*request|send\s+(?:the\s+)?money\s+to)\b"
            r"|\b(?:share|read|tell|send|give|enter)\s+(?:me\s+)?(?:the\s+|your\s+)?(?:otp|upi\s*pin|pin|password|cvv|passcode|recovery\s*code|card\s*details)\b"
            r"|\b(?:install|download)\s+(?:this\s+)?(?:remote|support|screen|anydesk|teamviewer|quicksupport|rustdesk|apk)\b"
            r"|\bshare\s+(?:your\s+)?screen\b",
            re.IGNORECASE,
        ),
    ],
    "secrecy_isolation": [
        re.compile(
            r"\b(?:do\s+not|don't|must\s+not|should\s+not|cannot|never|not\s+to)\s+(?:tell|inform|speak\s+to|talk\s+to|consult)\s+"
            r"(?:anyone|anybody|(?:your|my)?\s*family|friends|relatives|husband|wife|son|daughter|parents|police)\b"
            r"|\b(?:keep\s+(?:this|it)\s+(?:a\s+)?(?:secret|confidential|private)|strictly\s+confidential)\b"
            r"|\b(?:lock\s+(?:the|your)\s+door|go\s+to\s+a\s+quiet\s+room|be\s+alone)\b",
            re.IGNORECASE,
        ),
    ],
    "verification_blocking": [
        re.compile(
            r"\b(?:do\s+not|don't|must\s+not|should\s+not|never|not\s+to)\s+"
            r"(?:hang\s+up|disconnect|cut\s+the\s+call|end\s+the\s+call|leave\s+the\s+(?:video\s+)?call|"
            r"call\s+(?:back|(?:her|his|my)\s+usual\s+number|her|him|them|the\s+station|the\s+bank))\b"
            r"|\b(?:stay\s+on\s+(?:the\s+)?(?:line|call|video\s+call)|remain\s+on\s+the\s+(?:line|call))\b"
            r"|\bi\s+will\s+transfer\s+you\s+to\s+(?:your\s+bank|the\s+officer|cbi|cyber)\b",
            re.IGNORECASE,
        ),
    ],
    "threat_or_fear": [
        re.compile(
            r"\b(?:you\s+will\s+be\s+arrested|arrest\s+warrant|digital\s+arrest|police\s+case|fir\s+(?:filed|registered)|non-?bailable|money\s+laundering|illegal\s+(?:items|drugs|parcel))\b"
            r"|\b(?:account\s+will\s+be\s+(?:frozen|blocked|suspended|closed)|sim\s+will\s+be\s+(?:blocked|disconnected)|kyc\s+(?:expired|blocked|suspended))\b"
            r"|\b(?:legal\s+action|seize\s+your\s+assets|jail|custody|summon|parcel\s+seized)\b",
            re.IGNORECASE,
        ),
    ],
    "urgency_deadline": [
        re.compile(
            r"\b(?:within\s+\d+\s*(?:minutes?|mins?|hours?|hrs?)|right\s+now|immediately|at\s+once|urgently|last\s+chance|final\s+warning|pay\s+today|before\s+(?:midnight|\d+\s*(?:am|pm))|expires?\s+today)\b",
            re.IGNORECASE,
        ),
    ],
    "authority_leverage": [
        re.compile(
            r"\b(?:from\s+(?:the\s+)?(?:police|cbi|ncb|ed|enforcement\s+directorate|customs|court|cyber\s*(?:cell|crime)|rbi|trai|income\s+tax|bank|fedex|dhl|courier)|"
            r"(?:police|cbi|cyber\s*crime|bank|regulator)\s+(?:officer|inspector|department|headquarters|verification))\b"
            r"|\b(?:supreme\s+court|high\s+court|magistrate|station\s+house\s+officer)\b",
            re.IGNORECASE,
        ),
    ],
    "trust_or_identity_leverage": [
        re.compile(
            r"\b(?:sounds?\s+like\s+(?:my|your)|you\s+know\s+my\s+voice|recognise\s+my\s+voice|recognize\s+my\s+voice)\b"
            r"|\b(?:lost\s+(?:my|her|his)\s+phone|new\s+number|friend'?s\s+(?:upi|account|number))\b"
            r"|\b(?:i\s+am\s+your\s+(?:son|daughter|mother|father|brother|sister|boss|manager|bank\s+officer))\b",
            re.IGNORECASE,
        ),
    ],
    "emotional_coercion": [
        re.compile(
            r"\b(?:in\s+(?:an\s+)?accident|in\s+hospital|in\s+danger|in\s+trouble|medical\s+emergency|bleeding|arrested\s+and\s+scared)\b"
            r"|\b(?:you\s+are\s+the\s+only\s+one\s+who\s+can\s+help|please\s+save\s+me|help\s+me\s+right\s+now)\b",
            re.IGNORECASE,
        ),
    ],
}

_MEDIA_MENTION_RE = re.compile(
    r"\b(?:voice|video\s*call|video|face|audio|deepfake|cloned|sounds?\s+like)\b",
    re.IGNORECASE,
)


def _extract_short_quote(text: str, match: re.Match[str], max_len: int = 160) -> str:
    """Extract a short verbatim sentence/clause around a regex match without inventing text."""
    start, end = match.span()
    # Expand to nearest sentence boundary or short window inside actual input text
    left = max(
        text.rfind(".", 0, start) + 1,
        text.rfind("!", 0, start) + 1,
        text.rfind("?", 0, start) + 1,
        text.rfind("\n", 0, start) + 1,
        0,
    )
    candidates_right = [
        pos for pos in (text.find(".", end), text.find("!", end), text.find("?", end), text.find("\n", end)) if pos != -1
    ]
    right = min(candidates_right) + 1 if candidates_right else len(text)
    snippet = text[left:right].strip()
    if len(snippet) > max_len:
        win_start = max(left, start - 45)
        win_end = min(right, end + 85)
        snippet = text[win_start:win_end].strip()
        if win_start > left:
            snippet = "..." + snippet
        if win_end < right:
            snippet = snippet + "..."
    return snippet[:max_len]


@dataclass(frozen=True)
class PreTriageResult:
    """Output of deterministic hook signal detection before Gemini."""

    signals: list[SignalEvidence]
    risk_floor: RiskLevel
    needs_immediate_pause: bool
    mentions_voice_or_video: bool
    detected_signal_ids: list[SignalType]


def run_deterministic_triage(
    *,
    clean_text: str,
    selected_signals: list[SelectedSignal],
    scenario: Scenario,
    active_pressure: bool,
    money_already_sent: bool,
    data_already_shared: bool,
) -> PreTriageResult:
    """Detect hook-stage pressure signals and compute deterministic risk floor."""
    by_signal: dict[SignalType, SignalEvidence] = {}

    # 1. Text-based evidence (verbatim quotes only)
    if clean_text:
        for sig_type, patterns in _SIGNAL_PATTERNS.items():
            for pattern in patterns:
                match = pattern.search(clean_text)
                if match:
                    meta = SIGNAL_METADATA[sig_type]
                    quote = _extract_short_quote(clean_text, match)
                    if quote:
                        by_signal[sig_type] = SignalEvidence(
                            signal=sig_type,
                            label=meta["label"],
                            evidence=quote,
                            evidence_source="quoted_text",
                            why_it_matters=meta["why_it_matters"],
                            protective_action=meta["protective_action"],
                        )
                        break

    # 2. User-selected context clues (never labeled as a quote)
    for sel in selected_signals:
        mapped = SELECTED_SIGNAL_MAP.get(sel)
        if not mapped:
            continue
        sig_type, context_desc = mapped
        if sig_type not in by_signal:
            meta = SIGNAL_METADATA[sig_type]
            by_signal[sig_type] = SignalEvidence(
                signal=sig_type,
                label=meta["label"],
                evidence=context_desc,
                evidence_source="selected_context",
                why_it_matters=meta["why_it_matters"],
                protective_action=meta["protective_action"],
            )

    signals = list(by_signal.values())
    detected_ids = list(by_signal.keys())
    sig_set = set(detected_ids)

    # 3. Compute deterministic risk floor (Section 4.2 & 4.3)
    risk_floor: RiskLevel = "unclear"

    live_risky_request = "money_or_data_request" in sig_set and (
        scenario in {"active_call", "video_call"}
        or active_pressure
        or "on_call_now" in selected_signals
        or "credential_or_access" in selected_signals
        or "money_request" in selected_signals
        or len(sig_set) >= 2
    )

    if money_already_sent or data_already_shared or live_risky_request:
        risk_floor = "critical"
    elif (
        len(sig_set) >= 2
        or (active_pressure and not clean_text)
        or (active_pressure and ("stay_on_line" in selected_signals or "secrecy" in selected_signals))
        or (active_pressure and scenario in {"active_call", "video_call"})
    ):
        risk_floor = "high"
    elif len(sig_set) == 1 or active_pressure:
        risk_floor = "caution"

    needs_immediate_pause = (
        money_already_sent
        or data_already_shared
        or active_pressure
        or risk_floor in {"critical", "high"}
    )

    mentions_voice_or_video = (
        scenario in {"active_call", "video_call"}
        or "on_call_now" in selected_signals
        or "family_claim" in selected_signals
        or "trust_or_identity_leverage" in sig_set
        or bool(_MEDIA_MENTION_RE.search(clean_text))
    )

    return PreTriageResult(
        signals=signals,
        risk_floor=risk_floor,
        needs_immediate_pause=needs_immediate_pause,
        mentions_voice_or_video=mentions_voice_or_video,
        detected_signal_ids=detected_ids,
    )
