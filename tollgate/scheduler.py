"""Spaced repetition: when each question should come back.

A simple SM-2 style scheduler. It is deliberately small; it can be replaced by
FSRS later without touching the rest of the app.
"""

from __future__ import annotations

import time

from .db import Question

DAY = 86400.0
RELEARN_SECONDS = 30 * 60     # a missed question comes back after 30 minutes
SKIP_SECONDS = 60 * 60        # a skipped question comes back after an hour
TARGET_RETENTION = 0.9


def review(q: Question, verdict: str, now: float | None = None) -> Question:
    """Update q in place for verdict in {correct, partial, wrong, skipped} and return it."""
    now = now or time.time()
    if verdict == "skipped":
        q.due_at = now + SKIP_SECONDS
        return q

    if verdict == "correct":
        q.reps += 1
        if q.reps == 1:
            q.interval_days = 1.0
        elif q.reps == 2:
            q.interval_days = 3.0
        else:
            q.interval_days = round(max(q.interval_days, 1.0) * q.ease, 2)
        q.ease = min(3.0, q.ease + 0.05)
        q.due_at = now + q.interval_days * DAY
    elif verdict == "partial":
        q.interval_days = round(max(1.0, q.interval_days * 1.2), 2)
        q.ease = max(1.3, q.ease - 0.15)
        q.due_at = now + q.interval_days * DAY
    else:  # wrong
        q.lapses += 1
        q.reps = 0
        q.interval_days = 0.0
        q.ease = max(1.3, q.ease - 0.2)
        q.due_at = now + RELEARN_SECONDS

    q.last_review_at = now
    return q


def recall_probability(interval_days: float, last_review_at: float | None, now: float | None = None) -> float:
    """Rough chance the student still remembers: 90% exactly at the due date."""
    if not last_review_at:
        return 0.0
    now = now or time.time()
    elapsed_days = max(0.0, (now - last_review_at) / DAY)
    return TARGET_RETENTION ** (elapsed_days / max(interval_days, 0.25))


def describe_interval(seconds: float) -> str:
    from .i18n import count, tr
    if seconds < 3600:
        return tr("{n} min", n=max(1, round(seconds / 60)))
    if seconds < DAY:
        return tr("{n} h", n=round(seconds / 3600))
    return count(round(seconds / DAY), "day")
