"""XP, levels and streaks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

# By question difficulty (difficulty.EASY / MEDIUM / HARD). Missing an easy question costs the most.
XP_CORRECT = {1: 10, 2: 15, 3: 20}
XP_MISS = {1: 10, 2: 7, 3: 5}       # a wrong answer or "I don't know" takes this much
XP_FAST_BONUS = 5                    # a correct answer within the timer
XP_SKIP = -5                         # -10 when the day's cheaper skips are used up
FREE_MINUTES_PER_LEVEL = 1           # each level above 1 adds a minute of free time after a correct answer
MAX_FREE_BONUS = 10

TITLES = ["Novice", "Learner", "Apprentice", "Student", "Scholar", "Expert", "Master", "Sage", "Legend"]


def _level(level: int) -> int:
    return max(1, min(level, 3))


def xp_for(verdict: str, fast: bool, level: int = 1, balance: int | None = None) -> int:
    """XP for one toll. level: the question's difficulty. balance: the user's XP now; a loss never takes
    the total below 0 (otherwise later correct answers would silently pay off a hidden debt)."""
    level = _level(level)
    if verdict == "correct":
        value = XP_CORRECT[level] + (XP_FAST_BONUS if fast else 0)
    elif verdict == "partial":
        value = -(XP_MISS[level] // 2)
    elif verdict == "wrong":
        value = -XP_MISS[level]
    else:
        value = XP_SKIP
    return max(value, -balance) if balance is not None else value


def free_time_bonus(level_number: int) -> int:
    """Extra free minutes after a correct answer for the user's level: XP buys longer breaks."""
    return min(MAX_FREE_BONUS, FREE_MINUTES_PER_LEVEL * max(0, level_number - 1))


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
