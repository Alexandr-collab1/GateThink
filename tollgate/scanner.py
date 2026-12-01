"""Watch the study folder and turn new or changed files into questions in the background."""

from __future__ import annotations

import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from . import db
from .config import Settings
from .extract import SUPPORTED, extract
from .generator import generate

log = logging.getLogger(__name__)

SCAN_INTERVAL_MS = 60_000


def subject_for(path: Path, root: Path) -> str:
    """The first folder under the study folder is the subject: ~/Study/Biology/x.pdf -> Biology."""
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        return "General"
    return parts[0] if len(parts) > 1 else "General"


class MaterialScanner(QObject):
    material_started = Signal(str)                 # title
    material_done = Signal(str, int, str)          # title, number of questions, generator
    material_failed = Signal(str, str)             # title, error (or why Claude was not used)
    changed = Signal()

    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="scanner")
        self._busy: set[str] = set()
        self._lock = threading.Lock()
        self._progress: dict[str, tuple[int, int]] = {}   # path -> (parts done, parts in total)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.scan)

    def start(self) -> None:
        self.scan()
        self._timer.start(SCAN_INTERVAL_MS)

    def stop(self) -> None:
        self._timer.stop()
        self._pool.shutdown(wait=False, cancel_futures=True)

    def files(self) -> list[Path]:
        root = self.settings.study_path
        if not root.is_dir():
            return []
        found = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for name in filenames:
                if name.startswith((".", "~$")):
                    continue
                path = Path(dirpath) / name
                if path.suffix.lower() in SUPPORTED:
                    found.append(path)
        return found

    def scan(self) -> None:
        root = self.settings.study_path
        files = self.files()
        if db.forget_missing_materials({str(p) for p in files}):
            self.changed.emit()
        for path in files:
            key = str(path)
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            row = db.material_by_path(key)
            if row and row["mtime"] == mtime and row["status"] != "processing":
                continue
            with self._lock:
                if key in self._busy:
                    continue
                self._busy.add(key)
            self._pool.submit(self._process, path, subject_for(path, root), mtime)

    def progress(self) -> dict[str, tuple[int, int]]:
        """Files the AI is working on right now: path -> (parts done, parts in total)."""
        with self._lock:
            return dict(self._progress)

    def _report(self, path: Path, done: int, total: int) -> None:
        with self._lock:
            self._progress[str(path)] = (done, total)
        self.changed.emit()

    def regenerate(self, material_id: int) -> None:
        for row in db.list_materials():
            if row["id"] == material_id and row["generator"] != "demo":
                db.delete_material(material_id)
        self.changed.emit()
        self.scan()

    def _process(self, path: Path, subject: str, mtime: float) -> None:
        title = path.name
        material_id = db.start_material(str(path), subject, title, mtime)
        self.material_started.emit(title)
        self.changed.emit()   # show the file as "processing" right away, not only when it is done
        try:
            chunks = extract(path)
            if not chunks:
                db.finish_material(material_id, "empty", error="No text found (scanned images are not supported yet)")
                self.material_failed.emit(title, "no text found")
                return
            items, generator, note = generate(chunks, subject, title, self.settings,
                                              progress=lambda done, total: self._report(path, done, total))
            n = db.add_questions(material_id, subject, items)
            db.finish_material(material_id, "ready" if n else "empty", n, generator, error=note)
            self.material_done.emit(title, n, generator)
            if note:
                self.material_failed.emit(title, note)
        except Exception as e:  # keep the scanner alive whatever a single file does
            log.exception("Failed to process %s", path)
            db.finish_material(material_id, "error", error=str(e))
            self.material_failed.emit(title, str(e))
        finally:
            with self._lock:
                self._busy.discard(str(path))
                self._progress.pop(str(path), None)
            self.changed.emit()
