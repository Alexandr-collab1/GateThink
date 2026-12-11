"""SQLite storage: materials, questions and answer history.

Every function opens its own short-lived connection, so the module is safe to
use from the UI thread and from background workers at the same time.
"""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Iterator

from .config import db_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS materials (
    id INTEGER PRIMARY KEY,
    path TEXT UNIQUE NOT NULL,
    subject TEXT NOT NULL,
    title TEXT NOT NULL,
    mtime REAL NOT NULL,
    added_at REAL NOT NULL,
    status TEXT NOT NULL,           -- processing | ready | empty | error
    error TEXT,
    generator TEXT,                 -- claude | offline | demo
    n_questions INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY,
    material_id INTEGER REFERENCES materials(id) ON DELETE CASCADE,
    subject TEXT NOT NULL,
    kind TEXT NOT NULL,             -- text | choice
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    options TEXT,                   -- JSON list of 4 strings for kind = choice
    correct_index INTEGER,
    explanation TEXT,
    source TEXT,
    created_at REAL NOT NULL,
    due_at REAL NOT NULL,
    interval_days REAL NOT NULL DEFAULT 0,
    ease REAL NOT NULL DEFAULT 2.5,
    reps INTEGER NOT NULL DEFAULT 0,
    lapses INTEGER NOT NULL DEFAULT 0,
    last_review_at REAL,
    suspended INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_questions_due ON questions(suspended, due_at);
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY,
    question_id INTEGER REFERENCES questions(id) ON DELETE SET NULL,
    at REAL NOT NULL,
    day TEXT NOT NULL,              -- local date YYYY-MM-DD
    verdict TEXT NOT NULL,          -- correct | partial | wrong | skipped
    user_answer TEXT,
    xp INTEGER NOT NULL,
    seconds REAL,
    trigger TEXT
);
CREATE INDEX IF NOT EXISTS idx_reviews_day ON reviews(day);
CREATE INDEX IF NOT EXISTS idx_questions_material ON questions(material_id);
CREATE INDEX IF NOT EXISTS idx_reviews_question ON reviews(question_id, verdict);
"""


@contextmanager
def connect(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(path or db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")   # WAL is set once in init(): it stays on in the file
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init() -> None:
    with connect() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)


# ---------------------------------------------------------------- questions


@dataclass
class Question:
    id: int
    material_id: int | None
    subject: str
    kind: str
    question: str
    answer: str
    options: list[str] | None
    correct_index: int | None
    explanation: str | None
    source: str | None
    due_at: float
    interval_days: float
    ease: float
    reps: int
    lapses: int
    last_review_at: float | None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Question":
        return cls(
            id=row["id"],
            material_id=row["material_id"],
            subject=row["subject"],
            kind=row["kind"],
            question=row["question"],
            answer=row["answer"],
            options=json.loads(row["options"]) if row["options"] else None,
            correct_index=row["correct_index"],
            explanation=row["explanation"],
            source=row["source"],
            due_at=row["due_at"],
            interval_days=row["interval_days"],
            ease=row["ease"],
            reps=row["reps"],
            lapses=row["lapses"],
            last_review_at=row["last_review_at"],
        )


def add_questions(material_id: int | None, subject: str, items: list[dict], now: float | None = None) -> int:
    """Insert generated questions. Each item: kind, question, answer, options?, correct_index?, explanation?, source?"""
    now = now or time.time()
    rows = []
    for i, item in enumerate(items):
        rows.append(
            (
                material_id,
                subject,
                item["kind"],
                item["question"],
                item["answer"],
                json.dumps(item["options"], ensure_ascii=False) if item.get("options") else None,
                item.get("correct_index"),
                item.get("explanation"),
                item.get("source"),
                now,
                now + i,  # keep the material's order when they become due
            )
        )
    with connect() as conn:
        conn.executemany(
            """INSERT INTO questions (material_id, subject, kind, question, answer, options,
                   correct_index, explanation, source, created_at, due_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            rows,
        )
    return len(rows)


def next_question(now: float | None = None, force: bool = False) -> Question | None:
    """The most overdue question; with force=True the soonest one even if not due yet."""
    now = now or time.time()
    with connect() as conn:
        if force:
            row = conn.execute(
                "SELECT * FROM questions WHERE suspended = 0 ORDER BY due_at LIMIT 1"
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM questions WHERE suspended = 0 AND due_at <= ? ORDER BY due_at LIMIT 1",
                (now,),
            ).fetchone()
    return Question.from_row(row) if row else None


def update_schedule(q: Question) -> None:
    with connect() as conn:
        conn.execute(
            """UPDATE questions SET due_at = ?, interval_days = ?, ease = ?, reps = ?, lapses = ?,
                   last_review_at = ? WHERE id = ?""",
            (q.due_at, q.interval_days, q.ease, q.reps, q.lapses, q.last_review_at, q.id),
        )


def add_review(question_id: int, verdict: str, xp: int, user_answer: str | None,
               seconds: float | None, trigger: str | None, now: float | None = None) -> None:
    now = now or time.time()
    with connect() as conn:
        conn.execute(
            """INSERT INTO reviews (question_id, at, day, verdict, user_answer, xp, seconds, trigger)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (question_id, now, date.fromtimestamp(now).isoformat(), verdict, user_answer, xp, seconds, trigger),
        )


def all_questions_for_subject_stats(now: float | None = None) -> list[sqlite3.Row]:
    """Every active question's subject and schedule; `due` is 1 when it is due at `now`."""
    now = now or time.time()
    with connect() as conn:
        return conn.execute(
            "SELECT subject, interval_days, last_review_at, reps, due_at <= ? AS due FROM questions WHERE suspended = 0",
            (now,),
        ).fetchall()


# ---------------------------------------------------------------- materials


def material_by_path(path: str) -> sqlite3.Row | None:
    with connect() as conn:
        return conn.execute("SELECT * FROM materials WHERE path = ?", (path,)).fetchone()


def start_material(path: str, subject: str, title: str, mtime: float) -> int:
    """Create the material row (or reset it when the file changed) and remove its old questions."""
    now = time.time()
    with connect() as conn:
        existing = conn.execute("SELECT id FROM materials WHERE path = ?", (path,)).fetchone()
        if existing:
            conn.execute("DELETE FROM questions WHERE material_id = ?", (existing["id"],))
            conn.execute(
                """UPDATE materials SET subject = ?, title = ?, mtime = ?, status = 'processing',
                       error = NULL, n_questions = 0 WHERE id = ?""",
                (subject, title, mtime, existing["id"]),
            )
            return existing["id"]
        cur = conn.execute(
            """INSERT INTO materials (path, subject, title, mtime, added_at, status)
               VALUES (?, ?, ?, ?, ?, 'processing')""",
            (path, subject, title, mtime, now),
        )
        return cur.lastrowid


def finish_material(material_id: int, status: str, n_questions: int = 0,
                    generator: str | None = None, error: str | None = None) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE materials SET status = ?, n_questions = ?, generator = ?, error = ? WHERE id = ?",
            (status, n_questions, generator, error, material_id),
        )


def list_materials() -> list[sqlite3.Row]:
    with connect() as conn:
        return conn.execute("SELECT * FROM materials ORDER BY added_at DESC").fetchall()


def delete_material(material_id: int) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM questions WHERE material_id = ?", (material_id,))
        conn.execute("DELETE FROM materials WHERE id = ?", (material_id,))


def forget_missing_materials(existing_paths: set[str]) -> int:
    """Remove materials whose files were deleted from the study folder (demo stays)."""
    with connect() as conn:
        rows = conn.execute("SELECT id, path FROM materials WHERE generator IS NOT 'demo'").fetchall()
        gone = [(r["id"],) for r in rows if r["path"] not in existing_paths]
        conn.executemany("DELETE FROM questions WHERE material_id = ?", gone)
        conn.executemany("DELETE FROM materials WHERE id = ?", gone)
    return len(gone)


def material_by_id(material_id: int) -> sqlite3.Row | None:
    with connect() as conn:
        return conn.execute("SELECT * FROM materials WHERE id = ?", (material_id,)).fetchone()


def question_texts(material_id: int) -> list[str]:
    with connect() as conn:
        return [r[0] for r in conn.execute("SELECT question FROM questions WHERE material_id = ?", (material_id,))]


def learned_counts() -> dict[int, int]:
    """material id -> how many of its current questions were answered correctly at least once."""
    with connect() as conn:
        rows = conn.execute(
            """SELECT q.material_id AS mid, COUNT(DISTINCT q.id) AS n FROM questions q
               JOIN reviews r ON r.question_id = q.id
               WHERE r.verdict = 'correct' AND q.material_id IS NOT NULL GROUP BY q.material_id"""
        ).fetchall()
    return {r["mid"]: r["n"] for r in rows}


def learned_target(n_questions: int, threshold: int) -> int:
    """Correctly answered questions a file needs before it gets new ones; 0 = never."""
    return min(threshold, n_questions) if threshold > 0 and n_questions > 0 else 0


def wants_new_questions(material_id: int, threshold: int) -> bool:
    """True when the user knows this file's questions well enough to get new ones."""
    row = material_by_id(material_id)
    if row is None or row["status"] != "ready" or row["generator"] == "demo":
        return False
    target = learned_target(row["n_questions"], threshold)
    return bool(target) and learned_counts().get(material_id, 0) >= target


def question_count() -> int:
    with connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]


# ---------------------------------------------------------------- stats


def due_count(now: float | None = None) -> int:
    now = now or time.time()
    with connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM questions WHERE suspended = 0 AND due_at <= ?", (now,)
        ).fetchone()[0]


def total_xp() -> int:
    with connect() as conn:
        value = conn.execute("SELECT COALESCE(SUM(xp), 0) FROM reviews").fetchone()[0]
    return max(0, int(value))


def day_summary(day: str | None = None, since: float = 0.0) -> dict:
    """Answers, skips and tolls of a day. since: count only reviews from this unix time on
    (after "Reset today" the day's limit and skips start again; XP and history stay)."""
    day = day or date.today().isoformat()
    with connect() as conn:
        rows = conn.execute(
            """SELECT verdict, COUNT(*) AS n, COALESCE(SUM(xp), 0) AS xp FROM reviews
               WHERE day = ? AND at >= ? GROUP BY verdict""",
            (day, since),
        ).fetchall()
    by = {r["verdict"]: r["n"] for r in rows}
    answered = by.get("correct", 0) + by.get("partial", 0) + by.get("wrong", 0)
    return {
        "answered": answered,
        "correct": by.get("correct", 0),
        "skipped": by.get("skipped", 0),
        "tolls": answered + by.get("skipped", 0),
        "xp": sum(r["xp"] for r in rows),
    }


def answered_per_day(days: int) -> dict[str, int]:
    start = (date.today() - timedelta(days=days - 1)).isoformat()
    with connect() as conn:
        rows = conn.execute(
            """SELECT day, COUNT(*) AS n FROM reviews
               WHERE day >= ? AND verdict != 'skipped' GROUP BY day""",
            (start,),
        ).fetchall()
    return {r["day"]: r["n"] for r in rows}


def last_review_time() -> float:
    with connect() as conn:
        value = conn.execute("SELECT MAX(at) FROM reviews").fetchone()[0]
    return float(value or 0.0)


def total_answered() -> int:
    with connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM reviews WHERE verdict != 'skipped'").fetchone()[0]


def top_trigger_today() -> tuple[str, int] | None:
    with connect() as conn:
        row = conn.execute(
            """SELECT trigger, COUNT(*) AS n FROM reviews WHERE day = ? AND trigger IS NOT NULL
               GROUP BY trigger ORDER BY n DESC LIMIT 1""",
            (date.today().isoformat(),),
        ).fetchone()
    return (row["trigger"], row["n"]) if row else None
