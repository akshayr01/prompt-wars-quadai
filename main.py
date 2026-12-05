"""PAUSE — FastAPI single-origin web and API server for Cloud Run."""

from __future__ import annotations

import secrets
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.graph import build_pause_graph
from app.logging_config import configure_logging, log_assessment_event
from app.rules import normalise_and_redact, run_deterministic_triage
from app.safety import enforce_safety_policy
from app.schemas import AssessRequest, AssessResponse, TranslateRequest, TranslateResponse
from app.services.gemini import GeminiBusyError, GeminiHookService
from app.services.translate import CloudTranslationService

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

SESSION_COOKIE_NAME = "pause_session"

CSP_HEADER = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)


class SessionRateLimiter:
    """In-memory per-session sliding-window limiter (demo single-instance guardrail)."""

    def __init__(self, max_requests: int = 3, window_seconds: float = 60.0) -> None:
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = {}

    def allow(self, session_id: str, now: float | None = None) -> bool:
        ts = now if now is not None else time.monotonic()
        bucket = self._buckets.get(session_id)
        if bucket is None:
            bucket = deque()
            self._buckets[session_id] = bucket
        cutoff = ts - self._window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self._max_requests:
            return False
        bucket.append(ts)
        # Keep memory bounded in long-lived instances
        if len(self._buckets) > 2000:
            stale = [k for k, v in self._buckets.items() if not v or v[-1] <= cutoff]
            for k in stale[:500]:
                self._buckets.pop(k, None)
        return True


def _is_https_request(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "").lower()
    return request.url.scheme == "https" or proto == "https"


def _set_session_cookie(response: Response, session_id: str, is_https: bool) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_id,
        httponly=True,
        samesite="lax",
        secure=is_https,
        max_age=3600,
        path="/",
    )


def _build_fallback_safety_payload(
    *,
    request_id: str,
    payload: AssessRequest | None,
    detail_message: str,
) -> dict:
    """Build deterministic safety guidance for 429/503 responses."""
    req = payload or AssessRequest(active_pressure=True, analyse_text=False)
    clean_text = normalise_and_redact(req.message_text)
    triage = run_deterministic_triage(
        clean_text=clean_text,
        selected_signals=req.selected_signals,
        scenario=req.scenario,
        active_pressure=req.active_pressure or True,
        money_already_sent=req.money_already_sent,
        data_already_shared=req.data_already_shared,
    )
    safe_response = enforce_safety_policy(
        request_id=request_id,
        scenario=req.scenario,
        clean_text=clean_text,
        deterministic_signals=triage.signals,
        risk_floor=triage.risk_floor,
        needs_immediate_pause=triage.needs_immediate_pause,
        mentions_voice_or_video=triage.mentions_voice_or_video,
        money_already_sent=req.money_already_sent,
        data_already_shared=req.data_already_shared,
        model_assessment=None,
        model_status="unavailable",
    )
    data = safe_response.model_dump()
    data["detail"] = detail_message
    return data


def create_app(
    *,
    settings: Settings | None = None,
    gemini_service: GeminiHookService | None = None,
    translate_service: CloudTranslationService | None = None,
    rate_limiter: SessionRateLimiter | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    logger = configure_logging(cfg.log_level)
    service = gemini_service or GeminiHookService(cfg)
    translator = translate_service or CloudTranslationService(cfg)
    graph = build_pause_graph(service)
    limiter = rate_limiter or SessionRateLimiter(
        max_requests=cfg.rate_limit_per_minute, window_seconds=60.0
    )
    translate_limiter = SessionRateLimiter(
        max_requests=cfg.translate_rate_limit_per_minute, window_seconds=60.0
    )

    app = FastAPI(
        title="PAUSE — Scam-Pressure Interruption Tool",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    app.state.settings = cfg
    app.state.limiter = limiter
    app.state.graph = graph

    @app.middleware("http")
    async def security_and_size_middleware(request: Request, call_next: Callable):
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > cfg.max_request_body_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={"detail": "Request is too large. Keep your text under 4,000 characters."},
                    )
            except ValueError:
                return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length header."})

        response: Response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP_HEADER
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, _exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={"detail": "Please check your input fields and keep text under 4,000 characters."},
        )

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def index(request: Request):
        response = FileResponse(STATIC_DIR / "index.html", media_type="text/html; charset=utf-8")
        if not request.cookies.get(SESSION_COOKIE_NAME):
            _set_session_cookie(response, secrets.token_urlsafe(24), _is_https_request(request))
        return response

    @app.get("/healthz")
    @app.get("/health")
    async def healthz():
        return {"status": "ok"}

    @app.post("/api/assess")
    async def assess(request: Request):
        start_time = time.monotonic()
        request_id = uuid.uuid4().hex[:16]

        content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if content_type != "application/json":
            return JSONResponse(
                status_code=415,
                content={"detail": "Unsupported content type. Send application/json."},
            )

        raw_body = await request.body()
        if len(raw_body) > cfg.max_request_body_bytes:
            return JSONResponse(
                status_code=413,
                content={"detail": "Request is too large. Keep your text under 4,000 characters."},
            )

        try:
            payload = AssessRequest.model_validate_json(raw_body)
        except ValidationError as exc:
            if any(err.get("type") == "json_invalid" for err in exc.errors()):
                return JSONResponse(
                    status_code=400,
                    content={"detail": "Malformed JSON payload."},
                )
            return JSONResponse(
                status_code=422,
                content={"detail": "Invalid request fields. Use the provided options and keep text under 4,000 characters."},
            )
        except Exception:
            return JSONResponse(
                status_code=400,
                content={"detail": "Malformed JSON payload."},
            )

        session_id = request.cookies.get(SESSION_COOKIE_NAME)
        issue_cookie = False
        if not session_id:
            session_id = secrets.token_urlsafe(24)
            issue_cookie = True

        # Only count text/model-eligible assessments against the Gemini session rate limit;
        # instant no-text pause / already-lost emergency routes must always remain available.
        uses_analysis_budget = (
            payload.analyse_text
            and bool(payload.message_text.strip())
            and not payload.money_already_sent
            and not payload.data_already_shared
        )

        if uses_analysis_budget and not limiter.allow(session_id):
            latency_ms = int((time.monotonic() - start_time) * 1000)
            fallback = _build_fallback_safety_payload(
                request_id=request_id,
                payload=payload,
                detail_message=(
                    "You have reached the quick check limit for now. "
                    "Do not follow the caller's instructions while you wait; use the safety steps shown here."
                ),
            )
            log_assessment_event(
                logger,
                request_id=request_id,
                route="/api/assess",
                status_code=429,
                risk_level=fallback["risk_level"],
                detected_signals=[s["signal"] for s in fallback["signals"]],
                model_status="unavailable",
                latency_ms=latency_ms,
                error_code="RATE_LIMITED",
            )
            resp = JSONResponse(status_code=429, content=fallback)
            if issue_cookie:
                _set_session_cookie(resp, session_id, _is_https_request(request))
            return resp

        try:
            graph_out = await graph.ainvoke(
                {
                    "request_id": request_id,
                    "scenario": payload.scenario,
                    "raw_message_text": payload.message_text,
                    "selected_signals": list(payload.selected_signals),
                    "active_pressure": payload.active_pressure,
                    "money_already_sent": payload.money_already_sent,
                    "data_already_shared": payload.data_already_shared,
                    "analyse_text": payload.analyse_text,
                }
            )
            assess_resp: AssessResponse = graph_out["response"]
            latency_ms = int((time.monotonic() - start_time) * 1000)

            log_assessment_event(
                logger,
                request_id=request_id,
                route="/api/assess",
                status_code=200,
                risk_level=assess_resp.risk_level,
                detected_signals=[s.signal for s in assess_resp.signals],
                model_status=assess_resp.model_status,
                latency_ms=latency_ms,
                retry_count=int(graph_out.get("retry_count", 0)),
                token_usage=graph_out.get("token_usage"),
                error_code=graph_out.get("error_code"),
            )
            resp = JSONResponse(status_code=200, content=assess_resp.model_dump())
            if issue_cookie:
                _set_session_cookie(resp, session_id, _is_https_request(request))
            return resp

        except GeminiBusyError:
            latency_ms = int((time.monotonic() - start_time) * 1000)
            fallback = _build_fallback_safety_payload(
                request_id=request_id,
                payload=payload,
                detail_message=(
                    "The checker is busy. Do not follow the caller's instructions while you wait; "
                    "use the safety steps shown here."
                ),
            )
            log_assessment_event(
                logger,
                request_id=request_id,
                route="/api/assess",
                status_code=503,
                risk_level=fallback["risk_level"],
                detected_signals=[s["signal"] for s in fallback["signals"]],
                model_status="unavailable",
                latency_ms=latency_ms,
                error_code="SEMAPHORE_BUSY",
            )
            resp = JSONResponse(status_code=503, content=fallback)
            if issue_cookie:
                _set_session_cookie(resp, session_id, _is_https_request(request))
            return resp

        except Exception as exc:
            latency_ms = int((time.monotonic() - start_time) * 1000)
            fallback = _build_fallback_safety_payload(
                request_id=request_id,
                payload=payload,
                detail_message=(
                    "Automatic analysis was temporarily unavailable, so safe immediate steps are shown below."
                ),
            )
            log_assessment_event(
                logger,
                request_id=request_id,
                route="/api/assess",
                status_code=200,
                risk_level=fallback["risk_level"],
                detected_signals=[s["signal"] for s in fallback["signals"]],
                model_status="unavailable",
                latency_ms=latency_ms,
                error_code=type(exc).__name__.upper(),
            )
            resp = JSONResponse(status_code=200, content=fallback)
            if issue_cookie:
                _set_session_cookie(resp, session_id, _is_https_request(request))
            return resp

    @app.post("/api/translate")
    async def translate_guidance(request: Request):
        start_time = time.monotonic()
        request_id = uuid.uuid4().hex[:16]

        content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if content_type != "application/json":
            return JSONResponse(
                status_code=415,
                content={"detail": "Unsupported content type. Send application/json."},
            )

        raw_body = await request.body()
        if len(raw_body) > cfg.max_request_body_bytes:
            return JSONResponse(
                status_code=413,
                content={"detail": "Translation payload is too large."},
            )

        try:
            payload = TranslateRequest.model_validate_json(raw_body)
        except ValidationError as exc:
            if any(err.get("type") == "json_invalid" for err in exc.errors()):
                return JSONResponse(status_code=400, content={"detail": "Malformed JSON payload."})
            return JSONResponse(status_code=422, content={"detail": "Invalid translation fields."})
        except Exception:
            return JSONResponse(status_code=400, content={"detail": "Malformed JSON payload."})

        session_id = request.cookies.get(SESSION_COOKIE_NAME)
        issue_cookie = False
        if not session_id:
            session_id = secrets.token_urlsafe(24)
            issue_cookie = True

        if not translate_limiter.allow(session_id):
            resp = JSONResponse(
                status_code=429,
                content={"detail": "Translation limit reached for now. English safety steps remain visible below."},
            )
            if issue_cookie:
                _set_session_cookie(resp, session_id, _is_https_request(request))
            return resp

        result = await translator.translate_guidance(payload)
        latency_ms = int((time.monotonic() - start_time) * 1000)

        safe_fields = {
            "request_id": request_id,
            "route": "/api/translate",
            "status_code": 200,
            "target_language": payload.target_language,
            "translation_status": result.status,
            "latency_ms": latency_ms,
        }
        if result.error_code:
            safe_fields["error_code"] = result.error_code
        logger.info("translation_completed", extra={"safe_fields": safe_fields})

        out = TranslateResponse(
            request_id=request_id,
            target_language=payload.target_language,
            translation_status=result.status,  # type: ignore[arg-type]
            headline=result.headline,
            plain_summary=result.plain_summary,
            do_now=result.do_now,
            verify_safely=result.verify_safely,
            limitations=result.limitations,
            signals=result.signals,
        )
        resp = JSONResponse(status_code=200, content=out.model_dump())
        if issue_cookie:
            _set_session_cookie(resp, session_id, _is_https_request(request))
        return resp

    return app


app = create_app()
