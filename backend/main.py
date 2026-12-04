"""
backend/main.py — LeetCode Companion FastAPI backend
Provides POST /followup and GET /health.
"""

import os
import logging
import asyncio
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator, model_validator

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
logger = logging.getLogger("lc_companion")

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL   = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
GEMINI_URL     = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    f"{GEMINI_MODEL}:generateContent"
)
REQUEST_TIMEOUT_S = float(os.environ.get("REQUEST_TIMEOUT_S", "20"))

# CORS — restrict to the Chrome extension origin in production.
# During local dev the extension runs as chrome-extension://<id>, so we
# permit all origins locally; set ALLOWED_ORIGINS in production.
_raw_origins = os.environ.get("ALLOWED_ORIGINS", "*")
ALLOWED_ORIGINS = [o.strip() for o in _raw_origins.split(",") if o.strip()]

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
app = FastAPI(title="LeetCode Companion Backend", version="0.5.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------
class FollowUpRequest(BaseModel):
    slug: str
    code: str
    tone: Literal["pro", "genz"] = "pro"

    @field_validator("slug")
    @classmethod
    def slug_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("slug must not be empty")
        if len(v) > 200:
            raise ValueError("slug too long")
        return v

    @field_validator("code")
    @classmethod
    def code_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("code must not be empty")
        if len(v) > 30_000:
            raise ValueError("code exceeds maximum length")
        return v

    @model_validator(mode="after")
    def check_api_key_configured(self) -> "FollowUpRequest":
        if not GEMINI_API_KEY:
            raise ValueError(
                "GEMINI_API_KEY is not configured on the server. "
                "Set it as an environment variable."
            )
        return self


class FollowUpResponse(BaseModel):
    question: str
    slug: str
    tone: str
    model: str


# ---------------------------------------------------------------------------
# Prompt builders
# ---------------------------------------------------------------------------
_PRO_SYSTEM = (
    "You are a senior software engineer conducting a technical interview. "
    "The candidate just got 'Accepted' on a LeetCode problem. "
    "Ask exactly ONE sharp, interview-style follow-up question grounded in their specific code. "
    "The question must explore one of: time/space complexity, an alternative approach, "
    "a key invariant, or a meaningful optimisation. "
    "Be direct and professional. Output only the question — no preamble, no commentary."
)

_GENZ_SYSTEM = (
    "You are a witty but technically sharp senior engineer doing a mock interview with a friend. "
    "The candidate just got 'Accepted' on a LeetCode problem. "
    "Ask exactly ONE follow-up question grounded in their specific code — casual, maybe a bit spicy, "
    "but technically accurate. Explore complexity, an alternative, an invariant, or an optimisation. "
    "Output only the question — no preamble, no emojis, no filler."
)

_USER_TEMPLATE = (
    "Problem: {slug}\n\n"
    "Solution code:\n```\n{code}\n```\n\n"
    "Ask your one follow-up question now."
)


def build_gemini_payload(slug: str, code: str, tone: str) -> dict:
    system_text = _PRO_SYSTEM if tone == "pro" else _GENZ_SYSTEM
    user_text = _USER_TEMPLATE.format(slug=slug, code=code)
    return {
        "system_instruction": {"parts": [{"text": system_text}]},
        "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        "generationConfig": {
            "maxOutputTokens": 256,
            "temperature": 0.7,
        },
    }


async def call_gemini(slug: str, code: str, tone: str) -> str:
    """Call Gemini and return the follow-up question text."""
    payload = build_gemini_payload(slug, code, tone)
    params  = {"key": GEMINI_API_KEY}

    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_S) as client:
            resp = await client.post(GEMINI_URL, params=params, json=payload)
    except httpx.TimeoutException:
        logger.warning("Gemini request timed out (slug=%s)", slug)
        raise HTTPException(status_code=504, detail="AI provider timed out. Please retry.")
    except httpx.RequestError as exc:
        logger.error("Gemini network error: %s", exc)
        raise HTTPException(status_code=502, detail="Could not reach the AI provider.")

    if resp.status_code != 200:
        logger.error("Gemini error %s: %s", resp.status_code, resp.text[:300])
        raise HTTPException(
            status_code=502,
            detail=f"AI provider returned an error (HTTP {resp.status_code}).",
        )

    try:
        data = resp.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        if not text:
            raise ValueError("empty response text")
        return text
    except (KeyError, IndexError, ValueError) as exc:
        logger.error("Unexpected Gemini response shape: %s | %s", exc, resp.text[:300])
        raise HTTPException(status_code=502, detail="Unexpected response from AI provider.")


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.get("/health")
async def health():
    """Liveness check. Does NOT reveal the API key or configuration secrets."""
    return {
        "status": "ok",
        "model": GEMINI_MODEL,
        "api_key_configured": bool(GEMINI_API_KEY),
    }


@app.post("/followup", response_model=FollowUpResponse)
async def followup(req: FollowUpRequest):
    """
    Generate one AI follow-up question for an Accepted LeetCode submission.
    """
    logger.info("followup request: slug=%s tone=%s code_len=%d", req.slug, req.tone, len(req.code))
    question = await call_gemini(req.slug, req.code, req.tone)
    logger.info("followup response: slug=%s chars=%d", req.slug, len(question))
    return FollowUpResponse(
        question=question,
        slug=req.slug,
        tone=req.tone,
        model=GEMINI_MODEL,
    )


# ---------------------------------------------------------------------------
# Global error handler — avoid leaking tracebacks to clients
# ---------------------------------------------------------------------------
@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error for %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})
