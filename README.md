# PAUSE — Scam-Pressure Interruption Companion

**Tagline:** *Pause. Verify. Protect.*  
**Chosen Challenge Stage:** **THE HOOK** (PromptWars × Quad Bengaluru — *Fraud Shield: Fighting AI-Powered Scams*)

## What PAUSE Does

`PAUSE` is a single-service, mobile-first web companion built for the **hook stage** of a scam — the moment after a scammer has reached someone and is using authority, fear, urgency, secrecy, emotional stories, or familiar-sounding voices/videos to force a payment or credential disclosure before the person can check independently. Instead of acting as a spam filter or claiming to detect deepfakes, `PAUSE` immediately interrupts the pressure loop with plain-language protective steps, identifies evidence-backed hook tactics using deterministic rules plus one bounded Vertex AI Gemini call orchestrated via LangGraph, and enforces a final deterministic safety policy before displaying independent verification steps.

## Target Users & Pain Point

- **Primary users:** Elderly parents, first-time smartphone users, students, and job seekers who may be frightened and rushed during a live call, video call, or urgent message.
- **Exact pain point:** A caller pretending to be police/CBI ("digital arrest"), a bank officer, a courier agent, or a distressed family member demands immediate money, OTPs, UPI PINs, or screen sharing while forbidding the person from hanging up or talking to family.

## Main User Journey

1. **Instant Relief (`Help me pause`):** Even with zero text entered, pressing **Help me pause** immediately shows safe next actions without waiting for AI inference.
2. **Already-Lost Protection:** Selecting **I already sent money or shared a code** immediately routes to India's cyber-fraud helpline **1930** and `https://cybercrime.gov.in/`.
3. **Quick Context & Optional Text Check:** Users can tap plain-language pressure clues (on a call now, money requested, code/PIN/screen access requested, told not to disconnect or tell anyone, authority/family claim) and optionally paste what was said.
4. **Fixed-Order Safety Card:** Results always display in a predictable order:
   1. **Do this now**
   2. **Why this is concerning** (signal label, verbatim quote or selected-context attribution, one-sentence reason, protective action)
   3. **Verify safely** (independent saved contacts or official apps/sites only)
   4. **Get help** (1930 / `cybercrime.gov.in` when financial loss or credential exposure occurred; Sanchar Saathi `sancharsaathi.gov.in` for non-loss suspicious communications)
   5. **What this check cannot tell you** (explicit limits on identity and AI voice/video authenticity)
5. **Share & Reset:** Copy a privacy-safe summary to share with a trusted person, or click **Start again**.

## Architecture

```mermaid
flowchart TD
    U["User on Phone or Desktop"] --> CR["Google Cloud Run (Single FastAPI Service)"]
    CR --> UI["Static Accessible UI (index.html, styles.css, app.js)"]
    CR --> API["POST /api/assess + POST /api/translate + GET /health"]
    API --> VAL["Pydantic Validation + 32 KB Cap + Session Limiter"]
    VAL --> G1["LangGraph: normalise_input (PII and OTP Redaction)"]
    G1 --> G2["LangGraph: detect_hook_signals (8-Signal Taxonomy + Risk Floor)"]
    G2 -->|"No-text pause or Money/Data already lost"| G4["LangGraph: enforce_safety_policy"]
    G2 -->|"Text analysis requested"| G3["LangGraph: assess_with_gemini (1 bounded Vertex AI call, Semaphore=1)"]
    G3 -->|"Success or deterministic fallback"| G4
    G4 --> G5["LangGraph: compose_action_plan"]
    G5 --> RES["Fixed-Order Safety Card + Redacted JSON Cloud Logs"]
    RES -.->|"Optional user-requested translation"| TR["Cloud Translation v3 (Hindi, Kannada, Tamil, Telugu, Bengali, Marathi)"]
```

- **Single Cloud Run Service:** FastAPI serves `static/index.html`, CSS, JS, `/health` (`/healthz`), `POST /api/assess`, and optional `POST /api/translate` from one origin.
- **Bounded Vertex AI Gemini Call:** Uses `google-genai` (`HttpOptions(api_version="v1", retry_options=HttpRetryOptions(attempts=1))`) with `gemini-3.8-flash` (configured via `GEMINI_MODEL`), strict JSON schema (`GeminiAssessment`), `temperature=0.1`, `max_output_tokens=800`, `ThinkingConfig(thinking_budget=0)`, process-wide `asyncio.Semaphore(1)`, hourly call cap (`60/hr`), and at most 1 retry for transient `429`/`503` errors.
- **Optional Guidance Translation:** Defaults to English for all assessments and evaluation. Users can optionally translate rendered safety guidance cards into Indian languages (`hi`, `kn`, `ta`, `te`, `bn`, `mr`) via Google Cloud Translation v3 (`POST /api/translate`, capped at `5/min` per session and `60/hr`), without translating raw user transcripts or delaying initial safety actions.
- **Deterministic Guardrails:** Active/no-text pause and already-lost routes bypass Gemini entirely. If Gemini or Translation is unavailable, throttled, or returns malformed output, the deterministic rules and safety policy still deliver full English guidance. Gemini cannot lower the deterministic risk floor, invent URLs/phone numbers, or fabricate quotes.

## Privacy, Security & Rate-Limit Scope

- **No raw transcript storage or logging:** Conversations are never persisted; structured Cloud Logging entries emit only `request_id`, `route`, `status_code`, `risk_level`, detected signal IDs, `model_status`, `latency_ms`, `retry_count`, and token usage.
- **Pre-LLM redaction:** OTP/PIN-like codes, 10-digit phone numbers, Aadhaar/PAN-like IDs, UPI handles, emails, and long account/card numbers are redacted before model calls.
- **Browser & API hardening:** Strict Pydantic validation (`extra="forbid"`, 4,000-char limit, 32 KB body cap), `Content-Security-Policy` with `frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on `/api/*`, no wildcard CORS, and DOM rendering with `textContent` only (no `innerHTML`).
- **Rate-limiter limitation:** The per-session sliding-window limiter (`3` text-analysis checks/minute via an `HttpOnly`, `SameSite=Lax` cookie) uses in-memory storage suited for a single Cloud Run demo instance (`--max-instances 1`). It resets on container restart and does not provide distributed cross-instance abuse prevention.

## Explicit Limitations

- Analyses text and user-selected context clues only; it **cannot** authenticate a caller, phone number, document, or website.
- **Cannot** determine whether a voice or video call is AI-generated or cloned.
- **Does not** block calls, block payments, freeze bank accounts, contact police, or file complaints on the user's behalf.
- **Not** an official government, police, or banking service.

## Local Setup & Testing

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt

# Run the automated test suite
pytest -q

# Run the app locally (works in deterministic mode even without GCP credentials)
uvicorn main:app --host 127.0.0.1 --port 8080
```

## Google Cloud Run Deployment

Required GCP APIs: `run.googleapis.com`, `aiplatform.googleapis.com`, `translate.googleapis.com`, `cloudbuild.googleapis.com`, `artifactregistry.googleapis.com`.

```bash
# 1. Create a least-privilege runtime service account
gcloud iam service-accounts create fraud-shield-runtime \
  --display-name="Fraud Shield Cloud Run runtime"

gcloud projects add-iam-policy-binding YOUR_PROJECT_ID \
  --member="serviceAccount:fraud-shield-runtime@YOUR_PROJECT_ID.iam.gserviceaccount.com" \
  --role="roles/aiplatform.user"

gcloud projects add-iam-policy-binding YOUR_PROJECT_ID \
  --member="serviceAccount:fraud-shield-runtime@YOUR_PROJECT_ID.iam.gserviceaccount.com" \
  --role="roles/cloudtranslate.user"

# 2. Deploy the single Cloud Run service using ADC (no JSON keys)
gcloud run deploy pause-fraud-shield \
  --source . \
  --region asia-south1 \
  --service-account fraud-shield-runtime@YOUR_PROJECT_ID.iam.gserviceaccount.com \
  --allow-unauthenticated \
  --memory 1Gi \
  --cpu 1 \
  --concurrency 4 \
  --max-instances 1 \
  --min 0 \
  --timeout 45 \
  --set-env-vars GOOGLE_CLOUD_PROJECT=YOUR_PROJECT_ID,GOOGLE_CLOUD_LOCATION=global,GOOGLE_GENAI_USE_ENTERPRISE=True,GEMINI_MODEL=gemini-3.8-flash
```
