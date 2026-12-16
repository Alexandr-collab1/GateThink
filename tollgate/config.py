"""Paths and user settings (stored as JSON in the app data folder)."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from . import APP_NAME, hardware
from .difficulty import MODES

# Address of your Tollgate server (see SERVER.md). Put it here before building the
# app for testers, so they only have to type their access code.
DEFAULT_SERVER_URL = ""

ENGINES = ("neural", "ollama")     # Settings.ai_engine

DEFAULT_TRIGGERS = [
    "youtube",
    "reddit",
    "tiktok",
    "instagram",
    "facebook",
    "twitter",
    "x.com",
    "netflix",
    "twitch",
    "steam",
]


def app_dir() -> Path:
    """Folder for the database and settings, per platform."""
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    path = base / APP_NAME.lower()
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    return app_dir() / "tollgate.db"


def settings_path() -> Path:
    return app_dir() / "settings.json"


# 4B: far fewer made-up facts than 2B in 20 real runs (see HANDOFF.md); ~3.4 GB, fits 8 GB of VRAM
DEFAULT_LOCAL_MODEL = hardware.MODEL_BIG
OLD_DEFAULT_LOCAL_MODELS = {hardware.MODEL_SMALL}


@dataclass
class Settings:
    ui_language: str = ""            # "en" or "uk"; empty = from the system language
    study_folder: str = str(Path.home() / "Study")
    triggers: list[str] = field(default_factory=lambda: list(DEFAULT_TRIGGERS))
    daily_limit: int = 18            # max tolls per day
    cooldown_minutes: int = 10       # free time after a toll before the next one
    timer_seconds: int = 30          # answer within this time for a speed bonus
    skips_per_day: int = 3
    lock_until_answered: bool = True     # after Skip, "I don't know" or an empty answer the site stays locked: the next
                                         # toll comes at once, until a question is answered correctly
    lock_after_wrong: int = 3        # this many wrong answers in a row on a site's toll lock the sites too (0 = never)
    wrong_in_row: int = 0            # wrong answers in a row on sites' tolls so far (a correct one starts it again)
    locked: bool = False             # that lock is on now (kept across restarts)
    choice_ratio: float = 0.5        # share of new questions that are 4-option tests
    difficulty: str = "adaptive"     # adaptive | easy | medium | hard: which questions tolls ask (difficulty.py)
    adaptive_level: int = 1          # adaptive mode: the level asked now (1 easy, 2 medium, 3 hard)
    adaptive_streak: int = 0         # adaptive mode: > 0 correct answers in a row, < 0 mistakes in a row
    questions_per_chunk: int = 6     # questions generated per ~6000 characters of material
    regenerate_after_correct: int = 18   # new questions for a file once this many of its questions were
                                         # answered correctly (all of them, if it has fewer); 0 = never
    combined_folders: list[str] = field(default_factory=list)   # folders whose files make questions together
    disabled_sources: list[str] = field(default_factory=list)   # material paths (files, combined folders, demo)
                                                                # whose questions are not asked; kept by path because
                                                                # regenerating a file replaces its database row
    ai_engine: str = "neural"        # who makes questions: "neural" (Tollgate's own network, built in, the default)
                                     # or "ollama" (local AI, when it is installed); a Claude key or code goes first
    ai_on_battery: bool = False      # a laptop on battery makes no new AI questions (they wait for the charger)
    local_model: str = DEFAULT_LOCAL_MODEL
    ollama_url: str = "http://localhost:11434"
    model: str = "claude-opus-5-5"   # only used with your own Claude API key or a Tollgate server
    api_key: str = ""                # optional; otherwise ANTHROPIC_API_KEY / `ant auth login`
    server_url: str = DEFAULT_SERVER_URL   # Tollgate server for testers without their own key
    access_code: str = ""            # tester's code for that server, e.g. TG-ABCD-EFGH
    paused_until: float = 0.0        # unix time; tolls are off until then
    day_reset_at: float = 0.0        # unix time of "Reset today": earlier tolls of that day no longer count

    @classmethod
    def load(cls) -> "Settings":
        path = settings_path()
        if not path.exists():
            settings = cls()
            model = hardware.recommended_model()      # a laptop with 8 GB gets the small model, not a frozen PC
            settings.local_model = model or hardware.MODEL_SMALL
            settings.save()
            return settings
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
        known = {f.name for f in fields(cls)}
        settings = cls(**{k: v for k, v in data.items() if k in known})
        if not settings.server_url:
            settings.server_url = DEFAULT_SERVER_URL
        if settings.ai_engine not in ENGINES:
            settings.ai_engine = "neural"
        if settings.difficulty not in MODES:
            settings.difficulty = "adaptive"
        if settings.adaptive_level not in (1, 2, 3):
            settings.adaptive_level, settings.adaptive_streak = 1, 0
        if settings.local_model in OLD_DEFAULT_LOCAL_MODELS and hardware.recommended_model() == DEFAULT_LOCAL_MODEL:
            settings.local_model = DEFAULT_LOCAL_MODEL     # nobody chose it, and the RAM fits the bigger one
        return settings

    def save(self) -> None:
        path = settings_path()
        path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
        try:
            os.chmod(path, 0o600)  # may hold an API key
        except OSError:
            pass

    @property
    def study_path(self) -> Path:
        return Path(self.study_folder).expanduser()
