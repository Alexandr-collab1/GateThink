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


def _edits(a: str, b: str, limit: int) -> int:
    """Levenshtein distance, stopping early once it is above limit."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
        if min(row) > limit:
            return limit + 1
    return row[-1]


def typo_of(student: str, reference: str) -> bool:
    """Is the student's answer the reference with small typos only? Word by word: one wrong letter in a word of
    4+ letters, two in a long word (10+) whose first 5 letters are right; numbers exactly.

    A plain similarity ratio took "adenosine diphosphate" for "adenosine triphosphate" (another substance)."""
    s, r = normalize(student).split(), normalize(reference).split()
    if len(s) != len(r):
        return False
    for a, b in zip(s, r):
        if a == b or {a, b} in ({"в", "у"}, {"і", "й"}):     # у хлоропластах / в хлоропластах
            continue
        if any(ch.isdigit() for ch in a + b) or min(len(a), len(b)) < 4:
            return False
        allowed = 2 if min(len(a), len(b)) >= 10 and a[:5] == b[:5] else 1    # not hypo- / hyper-
        if _edits(a, b, allowed) > allowed:
            return False
    return True


def local_verdict(student: str, reference: str) -> str | None:
    """'correct', 'wrong' or None when a human-like judgement is needed."""
    s, r = normalize(student), normalize(reference)
    if not s:
        return "wrong"
    if s == r or typo_of(s, r):
        return "correct"
    # the key term inside a slightly longer answer, e.g. "the mitochondria of the cell"
    if len(r) >= 4 and re.search(rf"\b{re.escape(r)}\b", s) and len(s) <= 3 * len(r) + 10:
        return "correct"
    return None


def shares_a_word(a: str, b: str) -> bool:
    """Do two answers have a word in common (first 5 letters, so word forms still match)?"""
    stems = lambda s: {w[:5] for w in normalize(s).split() if len(w) >= 3}  # noqa: E731
    return bool(stems(a) & stems(b))


def _content(text: str) -> set[str]:
    return {w[:5] for w in normalize(text).split() if len(w) >= 3}


def only_part_of(student: str, reference: str) -> bool:
    """"RNA" for "messenger RNA", "energy" for "chemical energy": the student named only part of the answer."""
    s, r = _content(student), _content(reference)
    return bool(s) and s < r


def grade_text(q: Question, student: str, settings: Settings, ai: bool = True) -> Grade:
    """The verdict only. The AI's own feedback is not shown: a small model sometimes states a wrong "correct
    answer" in it; the toll shows the reference answer from the material instead.

    ai=False: grade on this computer only. The app passes it while files are being turned into questions:
    the local AI answers one request at a time, and on a laptop processor the toll would wait a minute."""
    verdict = local_verdict(student, q.answer)
    if verdict == "correct":
        return Grade("correct", "", "local")
    if verdict == "wrong":
        return Grade("wrong", "", "local")
    if ai and llm.available(settings):
        try:
            data = llm.grade_answer(settings, q.question, q.answer, student, language(q.question))
            verdict = data.get("verdict")
            if verdict in {"correct", "partial", "wrong"}:
                # small local models are too generous with "partial": it needs something in common
                if verdict == "partial" and not shares_a_word(student, q.answer):
                    verdict = "wrong"
                # ... and with "correct" for an answer that names only part of the reference
                if verdict == "correct" and only_part_of(student, q.answer):
                    verdict = "partial"
                return Grade(verdict, "", "ai")
        except llm.LLMError as e:
            log.warning("AI grading failed (%s); grading locally", e)
    ratio = similarity(student, q.answer)
    return Grade("partial" if ratio >= 0.6 else "wrong", "", "local")


def grade_choice(q: Question, picked_index: int) -> Grade:
    return Grade("correct" if picked_index == q.correct_index else "wrong", "", "local")
