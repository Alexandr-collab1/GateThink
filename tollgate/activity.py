"""Notice when a distracting window is in front (X11 and Windows; Wayland and macOS: not yet)."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys

from PySide6.QtCore import QObject, QTimer, Signal

from . import APP_NAME
from .config import Settings

log = logging.getLogger(__name__)

POLL_MS = 1500


def _x11_title() -> str | None:
    try:
        root = subprocess.run(["xprop", "-root", "_NET_ACTIVE_WINDOW"],
                              capture_output=True, text=True, timeout=1).stdout
        match = re.search(r"window id # (0x[0-9a-fA-F]+)", root)
        if not match or int(match.group(1), 16) == 0:
            return None
        info = subprocess.run(["xprop", "-id", match.group(1), "_NET_WM_NAME", "WM_NAME", "WM_CLASS"],
                              capture_output=True, text=True, timeout=1).stdout
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None
    values = re.findall(r'^\S+\([^)]*\) = (.*)$', info, re.MULTILINE)
    return " ".join(v.replace('"', "") for v in values) or None


def _windows_title() -> str | None:
    import ctypes

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value or None


def detection_supported() -> bool:
    if sys.platform.startswith("win"):
        return True
    if sys.platform == "darwin":
        return False
    return bool(os.environ.get("DISPLAY")) and os.environ.get("XDG_SESSION_TYPE") != "wayland"


def active_window_title() -> str | None:
    if sys.platform.startswith("win"):
        return _windows_title()
    if detection_supported():
        return _x11_title()
    return None


def matching_trigger(title: str, triggers: list[str]) -> str | None:
    lowered = title.casefold()
    for word in triggers:
        word = word.strip().casefold()
        if word and re.search(rf"(?<!\w){re.escape(word)}(?!\w)", lowered):
            return word
    return None


class ActivityWatcher(QObject):
    distraction = Signal(str, str)   # trigger word, window title

    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll)

    def start(self) -> None:
        if not detection_supported():
            log.warning("Active-window detection is not supported here; use 'Ask me now' or the timer.")
            return
        self._timer.start(POLL_MS)

    def stop(self) -> None:
        self._timer.stop()

    def _poll(self) -> None:
        title = active_window_title()
        if not title or APP_NAME.casefold() in title.casefold():
            return
        word = matching_trigger(title, self.settings.triggers)
        if word:
            self.distraction.emit(word, title)
