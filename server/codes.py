"""Access codes and their limits, stored in SQLite.

Only counters are stored. Study material and answers are never written to disk.
"""

from __future__ import annotations

import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

DB_PATH = Path(os.environ.get("TOLLGATE_SERVER_DB", Path(__file__).parent / "data" / "codes.db"))
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no 0/O or 1/I
KINDS = {"files": ("max_files", "used_files"), "checks": ("max_checks", "used_checks")}

SCHEMA = """
CREATE TABLE IF NOT EXISTS codes (
    code TEXT PRIMARY KEY,
    note TEXT,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    max_files INTEGER NOT NULL,     -- generation requests (about 6000 characters of material each)
    used_files INTEGER NOT NULL DEFAULT 0,
    max_checks INTEGER NOT NULL,    -- typed answers checked by Claude
    used_checks INTEGER NOT NULL DEFAULT 0,
    disabled INTEGER NOT NULL DEFAULT 0,
    last_used_at REAL
);
"""

_lock = threading.Lock()


class LimitReached(Exception):
    pass


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def new_code() -> str:
    part = lambda: "".join(secrets.choice(ALPHABET) for _ in range(4))  # noqa: E731
    return f"TG-{part()}-{part()}"


def create(note: str = "", files: int = 30, checks: int = 300, days: int = 14) -> str:
    now = time.time()
    with _lock, connect() as conn:
        while True:
            code = new_code()
            if not conn.execute("SELECT 1 FROM codes WHERE code = ?", (code,)).fetchone():
                break
        conn.execute(
            "INSERT INTO codes (code, note, created_at, expires_at, max_files, max_checks) VALUES (?, ?, ?, ?, ?, ?)",
            (code, note, now, now + days * 86400, files, checks),
        )
    return code


def normalize(code: str) -> str:
    return code.strip().upper()


def get(code: str) -> sqlite3.Row | None:
    with connect() as conn:
        return conn.execute("SELECT * FROM codes WHERE code = ?", (normalize(code),)).fetchone()


def is_active(row: sqlite3.Row | None, now: float | None = None) -> bool:
    return bool(row) and not row["disabled"] and row["expires_at"] > (now or time.time())


def consume(code: str, kind: str) -> None:
    """Use one unit of a limit, or raise LimitReached."""
    max_col, used_col = KINDS[kind]
    with _lock, connect() as conn:
        cur = conn.execute(
            f"UPDATE codes SET {used_col} = {used_col} + 1, last_used_at = ? "
            f"WHERE code = ? AND {used_col} < {max_col} AND disabled = 0 AND expires_at > ?",
            (time.time(), normalize(code), time.time()),
        )
        if cur.rowcount == 0:
            raise LimitReached(kind)


def refund(code: str, kind: str) -> None:
    """Give a unit back when the request failed on our side."""
    _, used_col = KINDS[kind]
    with _lock, connect() as conn:
        conn.execute(f"UPDATE codes SET {used_col} = MAX(0, {used_col} - 1) WHERE code = ?", (normalize(code),))


def remaining(row: sqlite3.Row) -> dict:
    return {
        "files": max(0, row["max_files"] - row["used_files"]),
        "checks": max(0, row["max_checks"] - row["used_checks"]),
        "expires_at": row["expires_at"],
    }


def add(code: str, files: int = 0, checks: int = 0, days: int = 0) -> bool:
    with _lock, connect() as conn:
        cur = conn.execute(
            "UPDATE codes SET max_files = max_files + ?, max_checks = max_checks + ?, "
            "expires_at = expires_at + ? WHERE code = ?",
            (files, checks, days * 86400, normalize(code)),
        )
        return cur.rowcount > 0


def set_disabled(code: str, disabled: bool = True) -> bool:
    with _lock, connect() as conn:
        cur = conn.execute("UPDATE codes SET disabled = ? WHERE code = ?", (int(disabled), normalize(code)))
        return cur.rowcount > 0


def all_codes() -> list[sqlite3.Row]:
    with connect() as conn:
        return conn.execute("SELECT * FROM codes ORDER BY created_at DESC").fetchall()
