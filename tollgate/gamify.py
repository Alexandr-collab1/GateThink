"""XP, levels and streaks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

XP_CORRECT = 10
XP_FAST_BONUS = 5
XP_PARTIAL = 0   # XP only for a correct answer
XP_WRONG = 0
XP_SKIP = -5

TITLES = ["Novice", "Learner", "Apprentice", "Student", "Scholar", "Expert", "Master", "Sage", "Legend"]


def xp_for(verdict: str, fast: bool) -> int:
    if verdict == "correct":
        return XP_CORRECT + (XP_FAST_BONUS if fast else 0)
    if verdict == "partial":
        return XP_PARTIAL
    if verdict == "wrong":
        return XP_WRONG
    return XP_SKIP


def level_threshold(level: int) -> int:
    """Total XP needed to reach a level: 0, 100, 300, 600, 1000, ..."""
    return 50 * level * (level - 1)


@dataclass
class Level:
    number: int
    title: str
    xp: int
    floor: int
    ceiling: int

    @property
    def progress(self) -> float:
        span = self.ceiling - self.floor
        return (self.xp - self.floor) / span if span else 1.0


def level_for(xp: int) -> Level:
    n = 1
    while level_threshold(n + 1) <= xp:
        n += 1
    title = TITLES[min(n - 1, len(TITLES) - 1)]
    return Level(n, title, xp, level_threshold(n), level_threshold(n + 1))


def streak(per_day: dict[str, int], today: date | None = None) -> int:
    """Consecutive days with at least one answer. Today not done yet keeps yesterday's streak alive."""
    today = today or date.today()
    day = today if per_day.get(today.isoformat(), 0) > 0 else today - timedelta(days=1)
    count = 0
    while per_day.get(day.isoformat(), 0) > 0:
        count += 1
        day -= timedelta(days=1)
    return count
