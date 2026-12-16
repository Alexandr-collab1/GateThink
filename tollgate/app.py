"""Wires everything together: settings, database, folder scanner, window watcher, toll and dashboard."""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from . import activity, db, difficulty, gamify, grader, i18n, llm, scheduler
from .config import Settings
from .i18n import count, tr
from .generator import demo_questions
from .neural import net as neural
from .scanner import MaterialScanner
from .ui.dashboard import Dashboard
from .ui.toll_window import TollContext, TollWindow
from .ui.tray import Tray

log = logging.getLogger(__name__)

DEMO_PATH = "demo://tollgate"


def lock_enabled(settings: Settings) -> bool:
    """Either rule can lock the sites: no answer (Skip, "I don't know") or N wrong answers in a row."""
    return settings.lock_until_answered or settings.lock_after_wrong > 0


def sites_locked(settings: Settings) -> bool:
    """Distracting sites stay locked until a correct answer: after no answer, or after N wrong answers in a row."""
    return lock_enabled(settings) and settings.locked


def gave_up(result: dict) -> bool:
    """Skip, "I don't know" or an empty answer: the user did not try."""
    return result["verdict"] == "skipped" or (result["verdict"] == "wrong" and not (result.get("user_answer") or "").strip())


def wrong_in_row(settings: Settings, result: dict) -> int:
    """Missed answers in a row after this one, from any toll ("Ask me now" too): a wrong answer, "I don't know",
    an empty answer and Skip all count. A correct (or almost correct) answer starts again from 0."""
    if result["verdict"] in ("correct", "partial"):
        return 0
    return settings.wrong_in_row + 1


def lock_after(settings: Settings, result: dict) -> bool:
    """Are the sites locked after this toll? The N-th wrong answer in a row (Settings.lock_after_wrong) locks them,
    from any toll; on a site's toll Skip, "I don't know" or an empty answer locks them at once. A correct (or almost
    correct) answer opens them; any other answer keeps a lock that is on."""
    if not lock_enabled(settings) or result["verdict"] in ("correct", "partial"):
        return False
    if settings.lock_until_answered and result.get("trigger") and gave_up(result):
        return True
    if settings.lock_after_wrong > 0 and wrong_in_row(settings, result) >= settings.lock_after_wrong:
        return True
    return settings.locked


class Controller(QObject):
    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.settings = Settings.load()
        i18n.set_language(self.settings.ui_language or i18n.system_default())
        self.settings.study_path.mkdir(parents=True, exist_ok=True)
        db.init()
        self._seed_demo()

        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="grader")
        self.toll: TollWindow | None = None
        # no tolls until then: the free time after the last toll (a restart does not reset it)
        self.free_until = db.last_review_time() + self.settings.cooldown_minutes * 60

        self.dashboard = Dashboard(self)
        self.tray = Tray(self) if QSystemTrayIcon.isSystemTrayAvailable() else None
        if self.tray:
            self.tray.show()
        app.setQuitOnLastWindowClosed(self.tray is None)

        self.scanner = MaterialScanner(self.settings)
        self.scanner.material_done.connect(self._material_done)
        self.scanner.material_failed.connect(self._material_failed)
        self.scanner.changed.connect(self.refresh)

        self.activity = activity.ActivityWatcher(self.settings)
        self.activity.distraction.connect(self.on_distraction)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(150)
        self._refresh_timer.timeout.connect(self.refresh_now)

        self._clock = QTimer(self)          # keeps "due" counts and the pause state fresh
        self._clock.timeout.connect(self.refresh)
        self._clock.start(60_000)

    # ------------------------------------------------------------ lifecycle

    def start(self, show_dashboard: bool = True) -> None:
        self.scanner.start()
        self.activity.start()
        self.refresh()
        if show_dashboard or not self.tray:
            self.show_dashboard()

    def quit(self) -> None:
        self.activity.stop()
        self.scanner.stop()
        self.executor.shutdown(wait=False, cancel_futures=True)
        if self.tray:
            self.tray.hide()
        self.app.quit()

    def keep_running_in_tray(self) -> bool:
        return self.tray is not None

    def show_dashboard(self) -> None:
        self.dashboard.show()
        self.refresh_now()
        self.dashboard.raise_()
        self.dashboard.activateWindow()

    def _seed_demo(self, replace: bool = False) -> None:
        """Demo questions in the interface language; replace=True swaps them after a language change."""
        existing = db.material_by_path(DEMO_PATH)
        if replace and existing:
            db.delete_material(existing["id"])
        elif db.question_count() > 0 or existing or db.list_materials():
            # the user's own files exist (maybe still being processed): no demo, even if they have 0 questions yet
            return
        lang = i18n.current()
        subject, title = ("Демо", "Демо-питання") if lang == "uk" else ("Demo", "Demo questions")
        material_id = db.start_material(DEMO_PATH, subject, title, 0)
        n = db.add_questions(material_id, subject, demo_questions(lang))
        db.finish_material(material_id, "ready", n, "demo")

    # ------------------------------------------------------------ tolls

    def _toll_allowed(self, now: float) -> bool:
        if self.toll is not None:
            return False
        if self.settings.paused_until > now:
            return False
        if sites_locked(self.settings):
            return True         # no answer last time: no free time, and the daily limit does not open the site
        if now < self.free_until:
            return False
        return self._today()["tolls"] < self.settings.daily_limit

    def on_distraction(self, trigger: str, title: str) -> None:
        now = time.time()
        if self._toll_allowed(now):
            log.info("Toll for %r (%s)", trigger, title)
            self.show_toll(trigger, force=False)

    def ask_now(self) -> None:
        if self.toll is None:
            self.show_toll(None, force=True)

    def show_toll(self, trigger: str | None, force: bool) -> None:
        mode = self.settings.difficulty
        question = db.next_question(force=force, off=self.settings.disabled_sources,
                                    level=difficulty.target(mode, self.settings.adaptive_level),
                                    strict=difficulty.strict(mode))
        if question is None:
            if force:
                busy = [row["title"] for row in db.list_materials() if row["status"] == "processing"]
                if busy:
                    self._tell(tr("Still making questions from {title}. They will appear when it is done.", title=busy[0]))
                elif db.question_count():
                    self._tell(tr("Questions from all your sources are turned off. Turn some on in Materials."))
                else:
                    self._tell(tr("No questions yet. Add study files to your folder."))
            return
        today = self._today()
        ctx = TollContext(
            trigger=trigger,
            level=gamify.level_for(db.total_xp()),
            streak=gamify.streak(db.answered_per_day(400)),
            tolls_today=today["tolls"],
            skips_left=max(0, self.settings.skips_per_day - today["skipped"]),
            timer_seconds=self.settings.timer_seconds,
            unlock_minutes=self.settings.cooldown_minutes,
            adaptive=(self.settings.adaptive_level, self.settings.adaptive_streak) if mode == "adaptive" else None,
            lock=self.settings.lock_until_answered,
            locked=sites_locked(self.settings),
            lock_after_wrong=self.settings.lock_after_wrong,
            wrong_in_row=self.settings.wrong_in_row,
        )
        settings = replace(self.settings)  # snapshot for the worker thread
        self.toll = TollWindow(question, ctx, lambda q, a: grader.grade_text(q, a, settings, ai=not self.scanner.busy()), self.executor)
        self.toll.finished.connect(lambda result, q=question: self._toll_finished(q, result))
        self.toll.present()

    def _toll_finished(self, question, result: dict) -> None:
        now = time.time()
        scheduler.review(question, result["verdict"], now)
        db.update_schedule(question)
        xp = max(result["xp"], -db.total_xp())          # a loss never takes the total below 0
        db.add_review(question.id, result["verdict"], xp, result["user_answer"],
                      result["seconds"], result["trigger"], now)
        missed = result["verdict"] not in ("correct", "partial")
        if result["trigger"] or not missed:
            # a site's toll opens the site for a while; "Ask me now" buys free time only with a correct answer
            self.free_until = now + result.get("free_minutes", self.settings.cooldown_minutes) * 60
        locked, wrong = lock_after(self.settings, result), wrong_in_row(self.settings, result)
        if locked:
            self.free_until = now           # the next toll comes as soon as the site is in front again
        if (locked, wrong) != (self.settings.locked, self.settings.wrong_in_row):
            if locked != self.settings.locked:
                log.info("Sites %s", "locked until a correct answer" if locked else "unlocked")
            self.settings.locked, self.settings.wrong_in_row = locked, wrong
            self.settings.save()
        if self.settings.difficulty == "adaptive" and result["verdict"] != "skipped":
            level, streak = difficulty.adapt(self.settings.adaptive_level, self.settings.adaptive_streak,
                                             result["verdict"])
            if (level, streak) != (self.settings.adaptive_level, self.settings.adaptive_streak):
                self.settings.adaptive_level, self.settings.adaptive_streak = level, streak
                self.settings.save()
        if result["verdict"] == "correct" and question.material_id is not None:
            self._new_questions_when_learned(question.material_id)
        # The signal comes from inside the window's own click handler: let Qt delete it
        # later instead of dropping the last Python reference here (that would free it mid-call).
        finished_window, self.toll = self.toll, None
        if finished_window is not None:
            finished_window.deleteLater()
            self._retired_toll = finished_window
        self.refresh()

    # ------------------------------------------------------------ actions

    def _today(self) -> dict:
        """Today's tolls since the last "Reset today" (the daily limit and free skips use this)."""
        return db.day_summary(since=self.settings.day_reset_at)

    def reset_today(self) -> None:
        """Start the day's count again from 0: the daily limit and free skips are available again.
        Answers, XP, streak and the heatmap are kept."""
        self.settings.day_reset_at = time.time()
        self.settings.save()
        self.refresh()

    def set_difficulty(self, mode: str) -> None:
        """Question difficulty from the Home page, the tray or Settings: applies to the next toll."""
        if mode not in difficulty.MODES or mode == self.settings.difficulty:
            return
        self.settings.difficulty = mode
        self.settings.save()
        self.refresh()

    def set_sources_enabled(self, material_ids: list[int], enabled: bool) -> None:
        """Turn questions from these files (or combined folders, or the demo) on or off. Nothing is deleted:
        turned-off questions keep their schedule and come back when the source is turned on again."""
        paths = {row["path"] for row in map(db.material_by_id, material_ids) if row is not None}
        off = [p for p in self.settings.disabled_sources if p not in paths]
        if not enabled:
            off += sorted(paths)
        if off != self.settings.disabled_sources:
            self.settings.disabled_sources = off
            self.settings.save()
        self.refresh()

    def toggle_pause(self) -> None:
        if self.settings.paused_until > time.time():
            self.settings.paused_until = 0.0
        else:
            self.settings.paused_until = time.time() + 3600
        self.settings.save()
        self.refresh()

    def update_settings(self, **values) -> None:
        folder_changed = values.get("study_folder") != self.settings.study_folder
        new_language = values.get("ui_language")
        language_changed = bool(new_language) and new_language != i18n.current()
        for key, value in values.items():
            setattr(self.settings, key, value)
        self.settings.save()
        self.settings.study_path.mkdir(parents=True, exist_ok=True)
        if folder_changed:
            self.scanner.scan()
        if language_changed:
            i18n.set_language(new_language)
            self._seed_demo(replace=True)
            # rebuild after the Save click returns: the old window must not be deleted inside its own handler
            QTimer.singleShot(0, self._rebuild_ui)
        self.refresh()

    def _rebuild_ui(self) -> None:
        old = self.dashboard
        self.dashboard = Dashboard(self)
        self.dashboard.resize(old.size())
        self.dashboard.nav.button(2).click()
        self.dashboard.settings_page.saved.setText(tr("Saved"))
        if self.tray:
            self.tray.retranslate()
        self.dashboard.show()
        old.hide()
        # Keep the old window alive (hidden): its background checks may still report back to it.
        # Language changes are rare, so the memory cost is negligible.
        self._retired_dashboards = getattr(self, "_retired_dashboards", []) + [old]

    def _upgrade_when_ai_appears(self, mode: str) -> None:
        """When AI becomes available (Ollama started, code or key added), redo files that got built-in questions."""
        previous, self._last_mode = getattr(self, "_last_mode", mode), mode
        if previous == "offline" and mode != "offline":
            redo = [row for row in db.list_materials() if row["generator"] in ("offline", "neural")]
            for row in redo:
                db.delete_material(row["id"])
            if redo:
                log.info("AI is available now (%s): regenerating %d files", mode, len(redo))
                self.scanner.scan()

    def open_study_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.settings.study_path)))

    def rescan(self) -> None:
        self.scanner.scan()

    def regenerate(self, material_ids: list[int]) -> int:
        """New questions for these files; returns how many are being redone (the Materials page says it)."""
        return self.scanner.regenerate(material_ids)

    def toggle_combined(self, material_id: int) -> None:
        """Combine the files of this file's folder into one set of questions, or separate a combined folder again.

        The files' current questions are replaced (XP and history stay)."""
        row = db.material_by_id(material_id)
        if row is None or row["generator"] == "demo":
            return
        path = Path(row["path"])
        folders = list(self.settings.combined_folders)
        if str(path) in folders:                      # a combined folder: separate it
            folders.remove(str(path))
            message = tr("{folder}: each file gets its own questions again.", folder=path.name)
        else:
            folders.append(str(path.parent))
            message = tr("{folder}: making questions from all its files together.", folder=path.parent.name)
        self.settings.combined_folders = folders
        self.settings.save()
        self.scanner.scan(force=True)               # asked for now, even on battery
        self.refresh()
        self._tell(message)

    def _new_questions_when_learned(self, material_id: int) -> None:
        """The user answered enough of a file's questions correctly: replace them with new ones."""
        if not db.wants_new_questions(material_id, self.settings.regenerate_after_correct):
            return
        row = db.material_by_id(material_id)
        log.info("All %d questions of %s learned: making new ones", row["n_questions"], row["title"])
        learned = db.learned_counts().get(material_id, 0)
        # start first: without a tray _tell() is a dialog that waits for OK
        self.scanner.regenerate(material_id)
        self._tell(tr("You know {title} well: {questions} answered correctly. Making new questions from it.",
                      title=row["title"], questions=count(learned, "question")))

    def remove_demo(self) -> None:
        row = db.material_by_path(DEMO_PATH)
        if row:
            db.delete_material(row["id"])
        self.refresh()

    def _material_done(self, title: str, n: int, generator: str) -> None:
        if self.tray and n:
            by = {"claude": "Claude", "local AI": tr("local AI"),
                  "neural": tr("own neural network")}.get(generator, tr("built-in generator"))
            self.tray.notify(tr("New questions"), tr("{title}: {questions} ({by})", title=title,
                                                      questions=count(n, "question"), by=by))

    def _material_failed(self, title: str, error: str) -> None:
        if self.tray:
            self.tray.notify("Tollgate", f"{title}: {error}")

    def _tell(self, message: str) -> None:
        """A short message: a tray notification, or a dialog when there is no tray."""
        if self.tray:
            self.tray.notify("Tollgate", message)
        else:
            QMessageBox.information(self.dashboard, "Tollgate", message)

    def _processing_lines(self, materials: list) -> list[str]:
        """'Making questions from X (part 2 of 7)' for every file that is still being processed."""
        progress = self.scanner.progress()
        lines = []
        for row in materials:
            if row["status"] != "processing":
                continue
            done, total = progress.get(row["path"], (0, 0))
            lines.append(tr("Making questions from {title} (part {n} of {total})", title=row["title"],
                            n=done + 1, total=total) if total
                         else tr("Making questions from {title}", title=row["title"]))
        return lines

    # ------------------------------------------------------------ dashboard data

    def snapshot(self, materials: list | None = None) -> dict:
        now = time.time()
        materials = db.list_materials() if materials is None else materials
        per_day = db.answered_per_day(400)
        subjects: dict[str, dict] = {}
        due_total = 0
        off = set(self.settings.disabled_sources)
        for row in db.all_questions_for_subject_stats(now):     # one query for mastery and due counts
            s = subjects.setdefault(row["subject"], {"name": row["subject"], "questions": 0, "recall": 0.0, "due": 0,
                                                     "off": 0,
                                                     "levels": {difficulty.EASY: 0, difficulty.MEDIUM: 0, difficulty.HARD: 0}})
            if row["path"] in off:          # a turned-off source: not asked, not counted as waiting
                s["off"] += 1
                continue
            s["questions"] += 1
            s["levels"][row["level"]] = s["levels"].get(row["level"], 0) + 1
            s["due"] += row["due"]
            due_total += row["due"]
            s["recall"] += scheduler.recall_probability(row["interval_days"], row["last_review_at"], now)
        subject_list = sorted(
            ({**s, "mastery": s["recall"] / s["questions"] if s["questions"] else 0.0} for s in subjects.values()),
            key=lambda s: s["name"].casefold(),
        )

        mode = llm.mode(self.settings)
        questions_by = {
            "direct": tr("Claude ({model}), your own API key", model=self.settings.model),
            "server": tr("Claude via the Tollgate server, access code {code}", code=self.settings.access_code[-4:]),
            "local": tr("free local AI ({model}) — your files stay on this computer", model=self.settings.local_model),
            "offline": tr("Tollgate’s own neural network — built in, works without Ollama") if neural.load()
            else tr("built-in generator — for better questions turn on free local AI in Settings"),
        }[mode]
        n_files = self.scanner.file_count        # from the last scan: no folder walk on every refresh
        top = db.top_trigger_today()
        processing = self._processing_lines(materials)
        if self.scanner.waiting_for_power:
            processing.append(tr("On battery: {files} wait for the charger to become questions.",
                                 files=count(self.scanner.waiting_for_power, "file")))
        lines = [
            *processing,
            tr("Study folder: {folder} ({files})", folder=self.settings.study_folder, files=count(n_files, "file")),
            tr("Questions by: {by}", by=questions_by),
            tr("Tolls appear on: {sites}", sites=", ".join(self.settings.triggers)),
            tr("Window detection: on") if activity.detection_supported()
            else tr("Window detection: not available on this system yet — use “Ask me now”"),
        ]
        if sites_locked(self.settings):
            lines.insert(0, tr("Sites are locked until you answer a question correctly."))
        if top:
            lines.append(tr("Most tolls today: {site} ({n})", site=top[0], n=top[1]))
        return {
            "level": gamify.level_for(db.total_xp()),
            "streak": gamify.streak(per_day),
            "today": self._today(),
            "due": due_total,
            "daily_limit": self.settings.daily_limit,
            "heat": per_day,
            "total_answered": db.total_answered(),
            "subjects": subject_list,
            "paused_until": self.settings.paused_until,
            "status_lines": lines,
            "folder": self.settings.study_folder,
            "progress": self.scanner.progress(),
            "learned": db.learned_counts(),
            "learn_threshold": self.settings.regenerate_after_correct,
            "difficulty": self.settings.difficulty,
            "adaptive_level": self.settings.adaptive_level,
            "disabled": off,
            "processing": processing,
        }

    def refresh(self) -> None:
        """Coalesce bursts of updates (the scanner reports every part of every file) into one redraw."""
        if not self._refresh_timer.isActive():
            self._refresh_timer.start()

    def refresh_now(self) -> None:
        self._refresh_timer.stop()
        self._upgrade_when_ai_appears(llm.mode(self.settings))
        if self.tray:
            self.tray.set_paused(self.settings.paused_until > time.time())
            self.tray.set_difficulty(self.settings.difficulty)
        if not self.dashboard.isVisible():
            return          # in the tray: nothing to draw; show_dashboard() redraws
        materials = db.list_materials()
        self.dashboard.refresh(self.snapshot(materials), materials)
