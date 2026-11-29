"""HTTP API used by the desktop app when the tester has an access code instead of their own API key.

Run from the project folder:
    ANTHROPIC_API_KEY=... uvicorn server.app:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import defaultdict, deque

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from tollgate import __version__, llm
from tollgate.config import Settings

from . import codes

log = logging.getLogger("tollgate.server")

MODEL = os.environ.get("TOLLGATE_MODEL", "claude-opus-5-5")
MAX_MATERIAL_CHARS = 9000
MAX_QUESTIONS = 12
REQUESTS_PER_MINUTE = 30

SETTINGS = Settings(model=MODEL, use_local_ai=False)   # Claude only; the key comes from ANTHROPIC_API_KEY
app = FastAPI(title="Tollgate server", version=__version__)
if not os.environ.get("ANTHROPIC_API_KEY"):
    log.warning("ANTHROPIC_API_KEY is not set: question generation and answer checks will fail")

_recent: dict[str, deque] = defaultdict(deque)
_recent_lock = threading.Lock()


def _authorize(authorization: str) -> str:
    code = codes.normalize(authorization.removeprefix("Bearer ").strip())
    row = codes.get(code) if code else None
    if not row:
        raise HTTPException(401, "Access code not found")
    if row["disabled"]:
        raise HTTPException(401, "This access code was turned off")
    if row["expires_at"] <= time.time():
        raise HTTPException(401, "This access code has expired")
    with _recent_lock:
        stamps = _recent[code]
        now = time.monotonic()
        while stamps and now - stamps[0] > 60:
            stamps.popleft()
        if len(stamps) >= REQUESTS_PER_MINUTE:
            raise HTTPException(429, "Too many requests, try again in a minute")
        stamps.append(now)
    return code


def _use(code: str, kind: str) -> None:
    try:
        codes.consume(code, kind)
    except codes.LimitReached:
        what = "file" if kind == "files" else "answer-check"
        raise HTTPException(402, f"The {what} limit of this access code is used up") from None


class GenerateIn(BaseModel):
    subject: str = Field(max_length=200)
    title: str = Field(max_length=300)
    material: str = Field(min_length=1, max_length=MAX_MATERIAL_CHARS)
    n: int = Field(ge=1, le=MAX_QUESTIONS)
    language: str = Field(default="en", max_length=10)


class GradeIn(BaseModel):
    question: str = Field(max_length=1000)
    reference: str = Field(max_length=1000)
    student: str = Field(max_length=1000)
    language: str = Field(default="", max_length=10)


@app.get("/health")
def health() -> dict:
    return {"ok": True, "version": __version__}


@app.get("/v1/status")
def status(authorization: str = Header(default="")) -> dict:
    code = _authorize(authorization)
    return {"ok": True, "remaining": codes.remaining(codes.get(code))}


@app.post("/v1/generate")
def generate(body: GenerateIn, authorization: str = Header(default="")) -> dict:
    code = _authorize(authorization)
    _use(code, "files")
    try:
        cards = llm.generate_questions(SETTINGS, body.subject, body.title, body.material, body.n, body.language)
    except llm.LLMError as e:
        codes.refund(code, "files")
        log.warning("generation failed for %s: %s", code, e)
        raise HTTPException(502, f"Question generation failed: {e}") from None
    except Exception:
        codes.refund(code, "files")
        log.exception("unexpected error while generating for %s", code)
        raise HTTPException(500, "Unexpected server error") from None
    return {"cards": cards, "remaining": codes.remaining(codes.get(code))}


@app.post("/v1/grade")
def grade(body: GradeIn, authorization: str = Header(default="")) -> dict:
    code = _authorize(authorization)
    _use(code, "checks")
    try:
        result = llm.grade_answer(SETTINGS, body.question, body.reference, body.student, body.language)
    except llm.LLMError as e:
        codes.refund(code, "checks")
        raise HTTPException(502, f"Answer check failed: {e}") from None
    except Exception:
        codes.refund(code, "checks")
        log.exception("unexpected error while grading for %s", code)
        raise HTTPException(500, "Unexpected server error") from None
    return {**result, "remaining": codes.remaining(codes.get(code))}
