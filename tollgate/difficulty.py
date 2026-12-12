"""Question difficulty: a property of the question itself, decided when it is generated.

easy   — one fact, asked with the material's own words
medium — one fact, asked in other words (a cause, purpose, result or example the material states)
hard   — needs two facts from two different sentences of the material

The AI is asked for a mix of the three; generator.level_of() then measures every card from its text
(deterministic), so a card the model calls "hard" that only copies one sentence is stored as easy.
A small local model judges its own cards badly (see HANDOFF.md), so its label is never trusted.

Settings.difficulty picks which questions the tolls ask:
  "adaptive" — starts with easy questions; 3 correct answers in a row move to harder ones,
               2 mistakes in a row back to easier ones (Settings.adaptive_level)
  "easy" / "medium" / "hard" — only questions of that level (others only if there are none of it)
"""

from __future__ import annotations

EASY, MEDIUM, HARD = 1, 2, 3
NAMES = {EASY: "Easy", MEDIUM: "Medium", HARD: "Hard"}              # of one question (the toll's badge)
PLURAL = {EASY: "easy questions", MEDIUM: "medium questions", HARD: "hard questions"}
LABELS = {"easy": EASY, "medium": MEDIUM, "hard": HARD}            # the AI's "level" field, Settings.difficulty
MODES = ("adaptive", "easy", "medium", "hard")                     # Settings.difficulty
MODE_NAMES = {"adaptive": "Adaptive", "easy": "Easy only", "medium": "Medium only", "hard": "Hard only"}
MODE_HINTS = {
    "adaptive": "Starts with easy questions. 3 correct answers in a row bring harder questions, "
                "2 mistakes in a row bring easier ones.",
    "easy": "Only easy questions: a term, name, place or date, asked with the words of your material.",
    "medium": "Only medium questions: why, what for or what happens, or one fact asked in other words.",
    "hard": "Only hard questions: each needs two facts from different places of your material.",
}
UP_AFTER = 3        # correct answers in a row before the adaptive mode asks harder questions
DOWN_AFTER = 2      # mistakes in a row before it asks easier ones


def target(mode: str, adaptive_level: int) -> int:
    """The level of questions to ask now."""
    return LABELS.get(mode, min(max(adaptive_level, EASY), HARD))


def strict(mode: str) -> bool:
    """A fixed level asks only questions of that level; the adaptive mode takes the nearest level."""
    return mode in LABELS


def adapt(level: int, streak: int, verdict: str) -> tuple[int, int]:
    """The adaptive mode after an answer: (level, streak). streak > 0 counts correct answers in a row,
    streak < 0 mistakes in a row ("I don't know" is a mistake); "almost" and skips start over / change nothing."""
    if verdict == "correct":
        streak = max(streak, 0) + 1
    elif verdict == "wrong":
        streak = min(streak, 0) - 1
    elif verdict == "partial":
        streak = 0
    if streak >= UP_AFTER and level < HARD:
        return level + 1, 0
    if streak <= -DOWN_AFTER and level > EASY:
        return level - 1, 0
    return level, streak
