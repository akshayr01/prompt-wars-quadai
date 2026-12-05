# Challenge Brief — PromptWars × Quad Bengaluru

**Challenge Theme:** Fraud Shield: Fighting AI-Powered Scams  
**Official Brief Source:** *PromptWars Bengaluru Problem Statement Reveal.pdf* (summarised in `AGENTS.md` §0.1; original PDF not present in workspace)  
**Product Name:** `PAUSE` — *A scam-pressure interruption tool* (`Pause. Verify. Protect.`)

## Chosen Challenge Stage: THE HOOK

The official brief defines two stages of the scam cycle:

1. *The approach* (first contact via call, SMS, WhatsApp, video call, email, fake website or ad; impersonation of police, bank, courier, employer, or family member).
2. *The hook* (trust-building and panic through official-sounding identities, AI-generated voices/faces, threats, deadlines, pressure to stay on the line, and secrecy).

The brief states: **"Pick one. Go deep. Solve it well."**  
This project explicitly chooses **THE HOOK** and does **not** build first-contact spam filtering, caller-ID lookup, URL/QR scanning, or deepfake/voice forensics.

## Core Requirements & Target Users

- **Slogan:** *"Spot it. Stop it. Before it costs anything."*
- **Target users:** Elderly parents, first-time smartphone users, students, and job seekers — people who are not tech-savvy and may be scared and rushed.
- **Language:** English (required for Hack2Skill automated evaluation).
- **What counts in scope:** Digital arrest / fake police or CBI pressure, bank/KYC expiry & OTP pressure, courier/parcel release-fee pressure, job/investment upfront-fee pressure, cloned-voice/familiar-face family emergency hooks, and active stay-on-the-line / secrecy coercion.
- **Key safety invariants:**
  - **Action before analysis:** Active coercion or urgent money/data requests show immediate safe actions without waiting for Gemini.
  - **AI assists, never certifies truth:** Never claim to prove a voice/face is AI-generated or that an identity/caller is genuine.
  - **Already-lost recovery path:** If money was already sent, immediately display India cyber-fraud helpline **1930** and `https://cybercrime.gov.in/`.
  - **Privacy by default:** No login, no OTP/PIN/password/Aadhaar/PAN collection, no raw transcript persistence or logging.
  - **Single deployment target:** One Google Cloud Run service serving both the static accessible UI and the FastAPI + LangGraph + Vertex AI Gemini backend.
