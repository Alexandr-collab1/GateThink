"""Check answers. Exact and near matches are decided locally; unclear typed answers go to Claude."""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

from . import llm
from .config import Settings
from .db import Question
from .generator import language

log = logging.getLogger(__name__)

ARTICLES = {"a", "an", "the"}


@dataclass
class Grade:
    verdict: str          # correct | partial | wrong
    feedback: str
    checked_by: str       # local | ai


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[^\w\s]", " ", text)
    words = [w for w in text.split() if w not in ARTICLES]
    return " ".join(words)


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize(a), normalize(b)).ratio()


def local_verdict(student: str, reference: str) -> str | None:
    """'correct', 'wrong' or None when a human-like judgement is needed."""
    s, r = normalize(student), normalize(reference)
    if not s:
        return "wrong"
    if s == r or similarity(s, r) >= 0.88:
        return "correct"
    # the key term inside a slightly longer answer, e.g. "the mitochondria of the cell"
    if len(r) >= 4 and re.search(rf"\b{re.escape(r)}\b", s) and len(s) <= 3 * len(r) + 10:
        return "correct"
    return None


def shares_a_word(a: str, b: str) -> bool:
    """Do two answers have a word in common (first 5 letters, so word forms still match)?"""
    stems = lambda s: {w[:5] for w in normalize(s).split() if len(w) >= 3}  # noqa: E731
    return bool(stems(a) & stems(b))


def grade_text(q: Question, student: str, settings: Settings) -> Grade:
    verdict = local_verdict(student, q.answer)
    if verdict == "correct":
        return Grade("correct", "", "local")
    if verdict == "wrong":
        return Grade("wrong", "", "local")
    if llm.available(settings):
        try:
            data = llm.grade_answer(settings, q.question, q.answer, student, language(q.question))
            verdict = data.get("verdict")
            if verdict in {"correct", "partial", "wrong"}:
                # small local models are too generous with "partial": it needs something in common
                if verdict == "partial" and not shares_a_word(student, q.answer):
                    verdict = "wrong"
                return Grade(verdict, (data.get("feedback") or "").strip(), "ai")
        except llm.LLMError as e:
            log.warning("AI grading failed (%s); grading locally", e)
    ratio = similarity(student, q.answer)
    return Grade("partial" if ratio >= 0.6 else "wrong", "", "local")


def grade_choice(q: Question, picked_index: int) -> Grade:
    return Grade("correct" if picked_index == q.correct_index else "wrong", "", "local")
