"""Claude API calls: write questions from study material and grade typed answers."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Collection

import anthropic

from .config import Settings

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMError(Exception):
    pass


def has_own_key(settings: Settings) -> bool:
    """True when the SDK can find credentials (settings key, env vars or an `ant auth login` profile)."""
    return bool(
        settings.api_key
        or os.environ.get("ANTHROPIC_API_KEY")
        or os.environ.get("ANTHROPIC_AUTH_TOKEN")
        or (Path.home() / ".config" / "anthropic").exists()
    )


def mode(settings: Settings) -> str:
    """'direct' (own Claude key), 'server' (access code), 'local' (free, Ollama) or 'offline'."""
    if has_own_key(settings):
        return "direct"
    if settings.access_code.strip() and settings.server_url.strip():
        return "server"
    from . import local_ai
    if local_ai.ready(settings):
        return "local"
    return "offline"


def _local(settings: Settings, system: str, user: str, schema: dict, timeout: float,
           temperature: float = 0.2) -> dict:
    from . import local_ai
    try:
        return local_ai.chat_json(settings, system, user, schema, timeout, temperature)
    except local_ai.LocalAIError as e:
        raise LLMError(str(e)) from e


def available(settings: Settings) -> bool:
    return mode(settings) != "offline"


# ---------------------------------------------------------------- Tollgate server (testers)

SERVER_ERRORS = {
    401: "Access code not valid",
    402: "The limit of your access code is used up",
    429: "Too many requests, try again in a minute",
}


def _server(settings: Settings, method: str, path: str, payload: dict | None = None,
            timeout: float = 180.0) -> dict:
    import httpx2   # the HTTP library the anthropic SDK itself installs

    url = settings.server_url.strip().rstrip("/") + path
    headers = {"Authorization": f"Bearer {settings.access_code.strip()}"}
    try:
        response = httpx2.request(method, url, json=payload, headers=headers, timeout=timeout)
    except httpx2.HTTPError as e:
        raise LLMError("No connection to the Tollgate server") from e
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = None
        message = detail if isinstance(detail, str) else SERVER_ERRORS.get(response.status_code)
        raise LLMError(message or f"Server error {response.status_code}")
    try:
        return response.json()
    except ValueError as e:
        raise LLMError("The server sent an invalid response") from e


def check_access(settings: Settings) -> dict:
    """{'files': n, 'checks': n, 'expires_at': ts} for the tester's code, or LLMError."""
    return _server(settings, "GET", "/v1/status", timeout=15.0)["remaining"]


def _client(settings: Settings) -> anthropic.Anthropic:
    if settings.api_key:
        return anthropic.Anthropic(api_key=settings.api_key)
    return anthropic.Anthropic()


def _structured_call(settings: Settings, system: str, user: str, schema: dict,
                     effort: str, max_tokens: int) -> dict:
    try:
        response = _client(settings).beta.messages.create(
            model=settings.model,
            max_tokens=max_tokens,
            betas=[FALLBACK_BETA],
            fallbacks="default",  # retry on a fallback model if the request is declined
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            system=system,
            messages=[{"role": "user", "content": user}],
        )
    except anthropic.AuthenticationError as e:
        raise LLMError("Invalid API key") from e
    except anthropic.PermissionDeniedError as e:
        raise LLMError("API key lacks permission") from e
    except anthropic.RateLimitError as e:
        raise LLMError("Rate limited, try again later") from e
    except anthropic.APIStatusError as e:
        raise LLMError(f"API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise LLMError("No connection to the Claude API") from e
    except anthropic.AnthropicError as e:
        raise LLMError(f"Claude API error: {e}") from e
    except TypeError as e:
        if "authentication" in str(e):   # the SDK raises TypeError when it finds no credentials
            raise LLMError("No Claude API key configured") from e
        raise

    if response.stop_reason == "refusal":
        raise LLMError("The request was declined")
    if response.stop_reason == "max_tokens":
        raise LLMError("The answer was cut off (max_tokens)")
    text = next((b.text for b in response.content if b.type == "text"), None)
    if not text:
        raise LLMError("Empty response")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError("Response was not valid JSON") from e


# ---------------------------------------------------------------- generation

# The model writes "cards" (question + right answer + 3 wrong answers). The app itself decides
# which cards become 4-option tests and which become typed answers, and where the right
# option goes, so a model can never mark the wrong option as correct.
CARD_SCHEMA = {
    "type": "object",
    "properties": {
        "cards": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "answer": {"type": "string"},
                    "wrong_answers": {"type": "array", "items": {"type": "string"}},
                    "explanation": {"type": "string"},
                    "location": {"type": "string"},
                },
                "required": ["question", "answer", "wrong_answers", "explanation", "location"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["cards"],
    "additionalProperties": False,
}

GENERATE_SYSTEM = """You write flashcards for retrieval practice from a student's study material.

Each card is shown alone, as a short break between other activities, so it must make sense without the material and be answerable in under 20 seconds by someone who learned it.

Rules:
- Use only facts stated in the material. Do not add outside knowledge.
- Write every field in the language named in the request.
- One card per important fact, term, definition, cause or relationship. Skip trivia such as page numbers or author names.
- question: never mention "the text", "the lecture" or "the slide".
- answer: the correct answer in 1 to 4 words, taken from the material where possible, with no final period.
- wrong_answers: exactly 3 answers of the same type and similar length that are clearly wrong according to the material.
- explanation: one sentence from the material that shows why the answer is right.
- location: the [label] the fact comes from, copied exactly without the brackets, for example "page 12" or "slide 3".
- Questions in the material are exercises, not facts: do not copy them. Use only facts the material states."""

LANGUAGE_NAMES = {"uk": "Ukrainian", "en": "English"}


def generate_questions(settings: Settings, subject: str, title: str, material: str,
                       n: int, language: str, avoid: Collection[str] = (), combined: bool = False) -> list[dict]:
    """Return raw cards: question, answer, wrong_answers, explanation, location.

    avoid: questions the student already knows; the model is asked for different facts.
    combined: the material comes from several files of one folder.
    """
    current = mode(settings)
    if current == "server":
        data = _server(settings, "POST", "/v1/generate", {"subject": subject, "title": title, "material": material,
                                                          "n": n, "language": language})
        return data.get("cards", [])
    lang = LANGUAGE_NAMES.get(language, "the same language as the material")
    user = (
        f"Language: {lang}. Write every question and answer in {lang}.\n"
        f"Subject: {subject}\nFile: {title}\n\n"
        f"Write {n} cards.\n\n"
        f"<material>\n{material}\n</material>"
    )
    if combined:
        user += ("\n\nThe material comes from several files on one topic; each [label] names the file. "
                 "Do not write two cards about the same fact. Where the files add to each other, "
                 "write cards that bring their facts together. location: the [label] of the main fact.")
    if avoid:
        listing = "\n".join(f"- {q}" for q in list(avoid)[:40])
        user += ("\n\nThe student already knows the answers to these questions. Ask about other facts, "
                 f"or ask about the same facts in a different way:\n{listing}")
    if current == "local":
        data = _local(settings, GENERATE_SYSTEM, user, CARD_SCHEMA, timeout=300.0)
    else:
        data = _structured_call(settings, GENERATE_SYSTEM, user, CARD_SCHEMA, effort="medium", max_tokens=16000)
    return data.get("cards", [])


# ---------------------------------------------------------------- self-check (small local models)

VERIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"card": {"type": "integer"}, "supported": {"type": "boolean"}},
                "required": ["card", "supported"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["results"],
    "additionalProperties": False,
}

VERIFY_SYSTEM = """You check flashcards against a student's study material.

For each numbered card, decide whether the material directly states that the given answer is the correct answer to the question.
supported = false when the material says something different, when the answer belongs to a different fact, or when the material does not mention it. Judge only by the material, not by general knowledge.
Return one result for every card."""


def verify_cards(settings: Settings, material: str, cards: list[dict]) -> list[bool]:
    """A second pass of the local model over its own cards; True = the material supports the answer."""
    listing = "\n".join(f"{i + 1}. Question: {c['question']}\n   Answer: {c['answer']}" for i, c in enumerate(cards))
    user = f"<material>\n{material}\n</material>\n\nCards:\n{listing}"
    data = _local(settings, VERIFY_SYSTEM, user, VERIFY_SCHEMA, timeout=180.0, temperature=0.0)
    verdicts = [True] * len(cards)            # a card the model skipped is kept
    for r in data.get("results", []):
        index = r.get("card")
        if isinstance(index, int) and 1 <= index <= len(cards) and r.get("supported") is False:
            verdicts[index - 1] = False
    return verdicts


# ---------------------------------------------------------------- grading

GRADE_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["correct", "partial", "wrong"]},
        "feedback": {"type": "string"},
    },
    "required": ["verdict", "feedback"],
    "additionalProperties": False,
}

GRADE_SYSTEM = """You check a student's typed answer to a short retrieval-practice question against the reference answer.

Judge meaning, not wording. The verdict is "correct" when the student's answer means the same as the reference, even with a synonym, a spelling mistake, another word form, a different word order or another language. Use "partial" only when the answer is on the right track but incomplete or imprecise, and "wrong" when it is incorrect or empty.

feedback: one short, friendly sentence addressed to the student, written in the same language as the question. For "partial" and "wrong", say what the correct answer is."""


def grade_answer(settings: Settings, question: str, reference: str, student: str, language: str = "") -> dict:
    current = mode(settings)
    if current == "server":
        return _server(settings, "POST", "/v1/grade", {"question": question, "reference": reference,
                                                       "student": student, "language": language}, timeout=60.0)
    lang = LANGUAGE_NAMES.get(language, "the language of the question")
    user = (f"Question: {question}\nReference answer: {reference}\nStudent's answer: {student}\n\n"
            f"Write the feedback in {lang}.")
    if current == "local":
        return _local(settings, GRADE_SYSTEM, user, GRADE_SCHEMA, timeout=30.0, temperature=0.0)
    return _structured_call(settings, GRADE_SYSTEM, user, GRADE_SCHEMA, effort="low", max_tokens=4000)
