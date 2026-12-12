"""Watch the study folder and turn new or changed files into questions in the background.

A "source" is what becomes one material in the database: one file, or a whole folder whose files
were combined (Settings.combined_folders), so its questions come from all of them together.
"""

from __future__ import annotations

import hashlib
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from . import db, hardware, llm
from .config import Settings
from .extract import SUPPORTED, Chunk, extract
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


@dataclass
class Source:
    path: Path                  # the file, or the folder for combined files
    subject: str
    signature: float            # changes when the file (or any file of the folder) changes
    files: list[Path] = field(default_factory=list)   # set only for a combined folder

    @property
    def combined(self) -> bool:
        return bool(self.files)

    @property
    def title(self) -> str:
        return f"{self.path.name}/" if self.combined else self.path.name


def folder_signature(files: list[Path]) -> float:
    """One number for a set of files: changes when a file is added, removed or edited."""
    h = hashlib.sha1()
    for f in sorted(files):
        try:
            st = f.stat()
        except OSError:
            continue
        h.update(f"{f.name}\0{st.st_mtime_ns}\0{st.st_size}\n".encode())
    return float(int(h.hexdigest()[:12], 16))    # 48 bits: exact in a float, fits the mtime column


def combined_chunks(files: list[Path]) -> tuple[list[Chunk], list[str]]:
    """Text of every file, labelled "file · page N" and interleaved, so each AI request sees several files."""
    per_file, failed = [], []
    for f in sorted(files):
        try:
            chunks = extract(f)
        except Exception as e:   # one broken file must not stop the others
            log.warning("Could not read %s (%s)", f, e)
            failed.append(f.name)
            continue
        if chunks:
            per_file.append([Chunk(f"{f.name} · {c.location}", c.text) for c in chunks])
    mixed: list[Chunk] = []
    for i in range(max((len(c) for c in per_file), default=0)):
        mixed.extend(chunks[i] for chunks in per_file if i < len(chunks))
    return mixed, failed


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
        self._avoid: dict[str, list[str]] = {}               # path -> previous questions not to repeat
        self.file_count = 0                                  # files found by the last scan (for the dashboard)
        self.waiting_for_power = 0                           # new files left for later: a laptop on battery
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

    def combined_folders(self) -> set[Path]:
        return {Path(f).expanduser() for f in self.settings.combined_folders}

    def sources(self, files: list[Path] | None = None) -> list[Source]:
        """Files become one source each; the files directly inside a combined folder become one source together."""
        root = self.settings.study_path
        files = self.files() if files is None else files
        combined = self.combined_folders()
        groups: dict[Path, list[Path]] = {}
        result = []
        for path in files:
            if path.parent in combined:
                groups.setdefault(path.parent, []).append(path)
                continue
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            result.append(Source(path, subject_for(path, root), mtime))
        for folder, members in groups.items():
            result.append(Source(folder, subject_for(folder / "_", root), folder_signature(members), members))
        return result

    def scan(self, force: bool = False) -> None:
        """force: the user asked for it (regenerate), so a laptop on battery does it too."""
        files = self.files()
        self.file_count = len(files)
        sources = self.sources(files)
        if db.forget_missing_materials({str(s.path) for s in sources}):
            self.changed.emit()
        known = {row["path"]: row for row in db.list_materials()}   # one query instead of one per file
        wait = not force and self._wait_for_power()
        waiting = 0
        for source in sources:
            key = str(source.path)
            row = known.get(key)
            if row and row["mtime"] == source.signature and row["status"] != "processing":
                continue
            if wait:
                waiting += 1
                continue
            with self._lock:
                if key in self._busy:
                    continue
                self._busy.add(key)
            self._pool.submit(self._process, source.path, source.subject, source.signature, source.files)
        if waiting != self.waiting_for_power:
            self.waiting_for_power = waiting
            self.changed.emit()

    def _wait_for_power(self) -> bool:
        """A laptop on battery makes no new questions with the local AI: it takes all the processor for minutes
        and drains the battery. The files are picked up by the first scan after the charger is plugged in."""
        if self.settings.ai_on_battery or not hardware.on_battery():
            return False
        return llm.mode(self.settings) == "local"

    def busy(self) -> bool:
        """True while files are being turned into questions (the local AI then answers other requests slowly)."""
        with self._lock:
            return bool(self._busy)

    def is_busy(self, path: str) -> bool:
        with self._lock:
            return path in self._busy

    def progress(self) -> dict[str, tuple[int, int]]:
        """Files the AI is working on right now: path -> (parts done, parts in total)."""
        with self._lock:
            return dict(self._progress)

    def _report(self, path: Path, done: int, total: int) -> None:
        with self._lock:
            self._progress[str(path)] = (done, total)
        self.changed.emit()

    def regenerate(self, material_ids: int | list[int]) -> int:
        """Make new questions for files (or combined folders), different from the current ones where possible.

        Files that are being processed right now are left alone. Returns how many will be redone.
        """
        ids = [material_ids] if isinstance(material_ids, int) else list(material_ids)
        redo = 0
        for material_id in ids:
            row = db.material_by_id(material_id)
            if row is None or row["generator"] == "demo" or self.is_busy(row["path"]):
                continue
            with self._lock:
                self._avoid[row["path"]] = db.question_texts(material_id)
            db.delete_material(material_id)
            redo += 1
        self.changed.emit()
        if redo:
            self.scan(force=True)
        return redo

    def _process(self, path: Path, subject: str, mtime: float, files: list[Path] | None = None) -> None:
        title = f"{path.name}/" if files else path.name
        with self._lock:
            avoid = self._avoid.pop(str(path), [])
        material_id = db.start_material(str(path), subject, title, mtime)
        self.material_started.emit(title)
        self.changed.emit()   # show the file as "processing" right away, not only when it is done
        try:
            failed: list[str] = []
            if files:
                chunks, failed = combined_chunks(files)
            else:
                chunks = extract(path)
            if not chunks:
                db.finish_material(material_id, "empty", error="No text found (scanned images are not supported yet)")
                self.material_failed.emit(title, "no text found")
                return
            items, generator, note = generate(chunks, subject, title, self.settings,
                                              progress=lambda done, total: self._report(path, done, total),
                                              avoid=avoid, combined=bool(files))
            if failed:
                note = "; ".join(filter(None, [note, "could not read " + ", ".join(failed)]))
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
