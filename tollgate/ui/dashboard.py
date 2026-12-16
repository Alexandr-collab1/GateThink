"""Main window: progress (home), study materials and settings."""

from __future__ import annotations

import time
from datetime import date, datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QGridLayout, QHBoxLayout, QHeaderView,
                               QMainWindow, QPushButton, QScrollArea, QStackedWidget, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import db, difficulty, gamify
from ..i18n import count, tr
from . import icons, theme
from .settings_page import SettingsPage
from .widgets import Card, Heatmap, Screen, clear_layout, heat_legend, icon_label, label, progress

if TYPE_CHECKING:
    from ..app import Controller


def _scroll(page: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(page)
    return area


def _primary(text: str) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("Primary")
    button.setMinimumHeight(42)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def _ghost(text: str) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("Ghost")
    button.setMinimumHeight(42)
    return button


# ---------------------------------------------------------------- home


class HomePage(QWidget):
    def __init__(self, controller: "Controller"):
        super().__init__()
        self.c = controller
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 8, 32, 32)
        root.setSpacing(18)

        # the display: level, streak, today
        screen = Screen(padding=24, spacing=32)
        screen.setMinimumHeight(150)

        level = self._readout(screen, tr("Level"), bar=True)
        self.level_title = level["head"]
        self.level_number = level["value"]
        self.level_number.setObjectName("ScreenAccent")
        self.level_bar = level["bar"]
        self.level_hint = level["sub"]

        streak = self._readout(screen, tr("Streak"))
        self.streak_value = streak["value"]
        self.streak_hint = streak["sub"]

        today = self._readout(screen, tr("Today"), bar=True)
        self.today_value = today["value"]
        self.today_bar = today["bar"]
        self.today_sub = today["sub"]
        self.today_hint = label("", "ScreenDim", 13, wrap=True)
        today["box"].insertWidget(today["box"].count() - 1, self.today_hint)
        root.addWidget(screen)

        perks = QHBoxLayout()
        perks.setSpacing(16)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        self.level_perk = label("", "Accent", 14, wrap=True)
        texts.addWidget(self.level_perk)
        texts.addWidget(label(tr("Correct +{e} / +{m} / +{h} XP (easy / medium / hard) · wrong or “I don’t know” "
                                 "−{le} / −{lm} / −{lh} · skip −{skip}",
                                 e=gamify.XP_CORRECT[1], m=gamify.XP_CORRECT[2], h=gamify.XP_CORRECT[3],
                                 le=gamify.XP_MISS[1], lm=gamify.XP_MISS[2], lh=gamify.XP_MISS[3],
                                 skip=-gamify.XP_SKIP), "Dim", 12, wrap=True))
        perks.addLayout(texts, 1)
        reset = _ghost(tr("Reset today"))
        reset.setToolTip(tr("Count today's tolls from 0 again: the daily limit and free skips start over. "
                            "XP, streak and history stay."))
        reset.clicked.connect(self.c.reset_today)
        perks.addWidget(reset, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(perks)

        # question difficulty: one click, applies to the next question (also in the tray menu and Settings)
        root.addWidget(label(tr("Question difficulty"), "Eyebrow", caps=True))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.difficulty = QButtonGroup(self)
        self.difficulty.setExclusive(True)
        self._modes = list(difficulty.MODES)
        for i, mode in enumerate(self._modes):
            button = QPushButton(tr(difficulty.MODE_NAMES[mode]))
            button.setObjectName("Segment")
            button.setCheckable(True)
            button.setMinimumHeight(46)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.difficulty.addButton(button, i)
            row.addWidget(button)
        self.difficulty.idClicked.connect(lambda i: self.c.set_difficulty(self._modes[i]))
        row.addStretch(1)
        root.addLayout(row)
        self.difficulty_hint = label("", "Muted", 13, wrap=True)
        root.addWidget(self.difficulty_hint)

        middle = QHBoxLayout()
        middle.setSpacing(16)
        heat = Card(spacing=14)
        head = QHBoxLayout()
        head.addWidget(label(tr("Last 12 weeks"), "Eyebrow", caps=True))
        head.addStretch(1)
        self.total_label = label("", "Muted", 13)
        head.addWidget(self.total_label)
        heat.body.addLayout(head)
        self.heatmap = Heatmap(12)
        heat.body.addWidget(self.heatmap)
        heat.body.addWidget(heat_legend())
        middle.addWidget(heat, 3)

        status = Card(spacing=10)
        status.body.addWidget(label(tr("STATUS"), "Eyebrow", caps=True))
        self.status_state = label("", display=True, size=20)
        status.body.addWidget(self.status_state)
        self.status_lines = label("", "Muted", 13, wrap=True)
        status.body.addWidget(self.status_lines)
        status.body.addStretch(1)
        buttons = QHBoxLayout()
        ask = _primary(tr("Ask me now"))
        ask.clicked.connect(self.c.ask_now)
        self.pause_btn = _ghost(tr("Pause 1 h"))
        self.pause_btn.clicked.connect(self.c.toggle_pause)
        buttons.addWidget(ask)
        buttons.addWidget(self.pause_btn)
        buttons.addStretch(1)
        status.body.addLayout(buttons)
        middle.addWidget(status, 2)
        root.addLayout(middle)

        root.addWidget(label(tr("Subjects"), "Eyebrow", caps=True))
        self.subjects = QGridLayout()
        self.subjects.setSpacing(12)
        root.addLayout(self.subjects)
        root.addStretch(1)

    @staticmethod
    def _readout(screen: Screen, title: str, bar: bool = False) -> dict:
        """One column of the display: a small label, a big number, a meter, a line under it."""
        box = QVBoxLayout()
        box.setSpacing(6)
        head = label(title, "ScreenDim", 12, caps=True)
        value = label("0")
        value.setFont(theme.display_font(52, QFont.Weight.Medium))
        meter = progress(0, thin=True) if bar else None
        sub = label("", size=13, wrap=True)
        for w in (head, value, meter, sub):
            if w is not None:
                box.addWidget(w)
        box.addStretch(1)
        screen.body.addLayout(box, 1)
        return {"box": box, "head": head, "value": value, "bar": meter, "sub": sub}

    def refresh(self, s: dict) -> None:
        lvl = s["level"]
        self.level_number.setText(f"{lvl.number:02d}")
        self.level_title.setText(f"{tr('Level')} · {tr(lvl.title)}")
        self.level_bar.setValue(int(lvl.progress * 1000))
        self.level_hint.setText(tr("{xp} / {ceiling} XP to Level {next}", xp=lvl.xp, ceiling=lvl.ceiling, next=lvl.number + 1))
        perk = gamify.free_time_bonus(lvl.number)
        self.level_perk.setText(tr("Level perk: +{n} min of free time after a correct answer", n=perk) if perk else
                                tr("Level 2 adds a minute of free time after every correct answer"))

        self.streak_value.setText(f"{s['streak']:02d}")
        days = count(s["streak"], "day")
        if s["heat"].get(date.today().isoformat()):   # not s["today"]: "Reset today" keeps the streak
            self.streak_hint.setText(f"{days} · {tr('Done for today. Keep it going tomorrow.')}")
        elif s["streak"]:
            self.streak_hint.setText(f"{days} · {tr('Answer 1 question today to keep it.')}")
        else:
            self.streak_hint.setText(tr("Answer a question to start a streak."))

        today = s["today"]
        self.today_value.setText(f"{today['answered']:02d}")
        self.today_sub.setText(tr("answered · {n} skipped", n=today["skipped"]))
        self.today_bar.setValue(int(min(1.0, today["tolls"] / max(1, s["daily_limit"])) * 1000))
        self.today_hint.setText(tr("{due} questions waiting · limit {limit} tolls a day", due=s["due"], limit=s["daily_limit"]))

        mode = s.get("difficulty", "adaptive")
        if mode in self._modes:
            self.difficulty.button(self._modes.index(mode)).setChecked(True)   # does not emit idClicked
            hint = tr(difficulty.MODE_HINTS[mode])
            if mode == "adaptive":
                now = tr(difficulty.PLURAL[s.get("adaptive_level", 1)])
                hint = tr("Now: {level}.", level=now) + " " + hint
            elif s.get("subjects") and not sum(subj["levels"].get(difficulty.LABELS[mode], 0) for subj in s["subjects"]):
                # a small local model writes few hard questions; the toll then takes the nearest level
                hint += " " + tr("None of your questions is “{level}” yet, so you get the closest ones.",
                                 level=tr(difficulty.NAMES[difficulty.LABELS[mode]]))
            self.difficulty_hint.setText(hint)

        self.total_label.setText(tr("{n} questions answered", n=s["total_answered"]))
        self.heatmap.set_counts(s["heat"])

        if s["paused_until"] > time.time():
            until = datetime.fromtimestamp(s["paused_until"]).strftime("%H:%M")
            self.status_state.setText(tr("Paused until {time}", time=until))
            self.pause_btn.setText(tr("Resume"))
        else:
            self.status_state.setText(tr("Tolls are on"))
            self.pause_btn.setText(tr("Pause 1 h"))
        self.status_lines.setText("\n".join(s["status_lines"]))

        clear_layout(self.subjects)
        if not s["subjects"]:
            hint = (tr("Your files are being turned into questions. Subjects appear here when they are ready.")
                    if s.get("processing") else
                    tr("Put PDF, PPTX or DOCX files into your study folder. Each subfolder becomes a subject."))
            self.subjects.addWidget(label(hint, "Muted", 14, wrap=True), 0, 0)
        for i, subj in enumerate(s["subjects"]):
            card = Card(spacing=8, padding=16)
            card.body.addWidget(label(subj["name"], size=15, bold=True, caps=True))
            card.body.addWidget(label(tr("{questions} questions · {due} due", questions=subj["questions"], due=subj["due"]), "Muted", 13))
            if subj.get("off"):
                card.body.addWidget(label(tr("Turned off: {n} (Materials)", n=subj["off"]), "Warn", 12))
            row = QHBoxLayout()
            row.addWidget(progress(subj["mastery"]), 1)
            row.addWidget(label(f"{round(subj['mastery'] * 100)}%", size=15, bold=True))
            card.body.addLayout(row)
            card.body.addWidget(label(tr("mastery"), "Muted", 12))
            levels = subj["levels"]
            card.body.addWidget(label(tr("Easy {easy} · medium {medium} · hard {hard}", easy=levels.get(1, 0),
                                         medium=levels.get(2, 0), hard=levels.get(3, 0)), "Muted", 12))
            self.subjects.addWidget(card, i // 3, i % 3)


# ---------------------------------------------------------------- materials


class MaterialsPage(QWidget):
    COLUMNS = ["File", "Subject", "Questions", "Learned", "Made by", "Status", "Added"]

    def __init__(self, controller: "Controller"):
        super().__init__()
        self.c = controller
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 8, 32, 32)
        root.setSpacing(14)
        root.addWidget(label(tr("Materials"), "Eyebrow", caps=True))
        root.addWidget(label(tr("Put PDF, PPTX, DOCX, TXT or MD files into your study folder. Each subfolder is a subject, for example "
                                "Study/Biology/lecture-4.pdf. New files are picked up within a minute."), "Muted", 14, wrap=True))

        # two rows, so the window still fits a 1366-pixel screen: the folder, then actions on the selected files
        folder_row = QHBoxLayout()
        self.folder_label = label("", "Chip")
        folder_row.addWidget(self.folder_label)
        folder_row.addStretch(1)
        actions = QHBoxLayout()
        for row, text, slot in [(folder_row, "Open folder", self.c.open_study_folder),
                                (folder_row, "Rescan now", self.c.rescan),
                                (actions, "Turn off selected", self._toggle_selected),
                                (actions, "Regenerate selected", self._regenerate),
                                (actions, "Combine folder", self._combine),
                                (actions, "Remove demo questions", self.c.remove_demo)]:
            button = _ghost(tr(text))
            button.clicked.connect(slot)
            if text == "Remove demo questions":
                actions.addStretch(1)
            row.addWidget(button)
            if text == "Regenerate selected":
                button.setToolTip(tr("New questions for the selected files, different from the current ones. "
                                     "XP and history stay."))
            if text == "Turn off selected":
                self.toggle_btn = button
                button.setToolTip(tr("Stop asking questions from the selected files, or ask them again. "
                                     "Nothing is deleted: the questions keep their progress."))
            if text == "Combine folder":
                self.combine_btn = button
                button.setToolTip(tr("Make questions from all files of the selected file's folder together "
                                     "(for example a lecture, a textbook chapter and notes on one topic). "
                                     "Select a combined folder to separate it again."))
        root.addLayout(folder_row)
        root.addLayout(actions)
        root.addWidget(label(tr("Untick a file to stop getting questions from it. To regenerate, click a file's "
                                "name to select it (Ctrl+click for several)."), "Dim", 13, wrap=True))
        self.note = label("", "Muted", 13, wrap=True)       # what the last action did
        self.note.hide()
        root.addWidget(self.note)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels([tr(c) for c in self.COLUMNS])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, len(self.COLUMNS)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._update_combine_label)
        self.table.itemChanged.connect(self._checked)
        root.addWidget(self.table, 1)
        self._off: set[str] = set()

    def _selected_ids(self) -> list[int]:
        rows = sorted({i.row() for i in self.table.selectedItems()})
        return [self.table.item(r, 0).data(Qt.ItemDataRole.UserRole) for r in rows]

    def _update_combine_label(self) -> None:
        item = self.table.item(self.table.currentRow(), 0) if self.table.selectedItems() else None
        combined = item is not None and bool(item.data(Qt.ItemDataRole.UserRole + 1))
        self.combine_btn.setText(tr("Separate folder") if combined else tr("Combine folder"))
        self.toggle_btn.setText(tr("Turn on selected") if self._all_selected_off() else tr("Turn off selected"))

    def _selected_rows(self) -> list[int]:
        return sorted({i.row() for i in self.table.selectedItems()})

    def _all_selected_off(self) -> bool:
        rows = self._selected_rows()
        return bool(rows) and all(self.table.item(r, 0).checkState() == Qt.CheckState.Unchecked for r in rows)

    def _toggle_selected(self) -> None:
        ids = self._selected_ids()
        if ids:
            self.c.set_sources_enabled(ids, enabled=self._all_selected_off())

    def _checked(self, item: QTableWidgetItem) -> None:
        """The user ticked or unticked a source (refresh() fills the table with signals blocked)."""
        if item.column() == 0:
            self.c.set_sources_enabled([item.data(Qt.ItemDataRole.UserRole)],
                                       enabled=item.checkState() == Qt.CheckState.Checked)

    def refresh(self, materials: list, folder: str, progress: dict | None = None,
                learned: dict | None = None, threshold: int = 0, off: set[str] | None = None) -> None:
        self.folder_label.setText(folder)
        self._off = off or set()
        self.table.blockSignals(True)          # filling the checkboxes is not the user ticking them
        self.table.setRowCount(len(materials))
        for r, m in enumerate(materials):
            status = tr(m["status"]) if not m["error"] else f"{tr(m['status'])}: {m['error']}"
            if m["status"] == "processing" and progress and m["path"] in progress:
                done, total = progress[m["path"]]
                status = tr("processing: part {n} of {total}", n=done + 1, total=total)
            target = db.learned_target(m["n_questions"], threshold)
            # "12 / 18": correctly answered questions of this file; at the target it gets new ones
            learned_text = (f"{(learned or {}).get(m['id'], 0)} / {target}"
                            if target and m["status"] == "ready" and m["generator"] != "demo" else "—")
            values = [m["title"], m["subject"], str(m["n_questions"]), learned_text, tr(m["generator"]) if m["generator"] else "—", status,
                      datetime.fromtimestamp(m["added_at"]).strftime("%d.%m.%Y %H:%M")]
            combined = m["title"].endswith("/")       # a folder whose files make questions together
            turned_off = m["path"] in self._off
            if turned_off:
                values[5] = f"{tr('off')} · {values[5]}"
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, m["id"])
                item.setData(Qt.ItemDataRole.UserRole + 1, combined)
                if col == 0:
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(Qt.CheckState.Unchecked if turned_off else Qt.CheckState.Checked)
                    item.setToolTip(tr("Ask questions from this source"))
                if turned_off:
                    item.setForeground(QColor(theme.DIM))
                self.table.setItem(r, col, item)
        self.table.blockSignals(False)
        self._update_combine_label()

    def _say(self, text: str) -> None:
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def _regenerate(self) -> None:
        ids = self._selected_ids()
        if not ids:
            self._say(tr("Select a file first: click its name in the table, then press “Regenerate selected”."))
            return
        redo = self.c.regenerate(ids)
        self._say(tr("Making new questions ({files}). The file shows “processing” until they are ready.",
                     files=count(redo, "file")) if redo else
                  tr("Nothing to regenerate: demo questions are fixed, and files that are being processed now "
                     "are left alone."))

    def _combine(self) -> None:
        item = self.table.item(self.table.currentRow(), 0) if self.table.selectedItems() else None
        if item is not None:
            self.c.toggle_combined(item.data(Qt.ItemDataRole.UserRole))


# ---------------------------------------------------------------- window


class Dashboard(QMainWindow):
    def __init__(self, controller: "Controller"):
        super().__init__()
        self.c = controller
        self.setWindowTitle("Tollgate")
        self.setWindowIcon(icons.app_icon())
        screen = QGuiApplication.primaryScreen()
        if screen is not None:      # a 1366×768 laptop: the window fits the screen instead of hanging off it
            room = screen.availableGeometry()
            self.resize(min(1200, room.width() - 40), min(840, room.height() - 60))
        else:
            self.resize(1200, 840)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QHBoxLayout()
        header.setContentsMargins(32, 22, 32, 14)
        header.setSpacing(8)
        header.addWidget(icon_label(icons.app_icon().pixmap(26, 26)))
        header.addWidget(label("Tollgate", display=True, size=20))
        header.addSpacing(24)
        self.nav = QButtonGroup(self)
        self.stack = QStackedWidget()
        self.home = HomePage(controller)
        self.materials = MaterialsPage(controller)
        self.settings_page = SettingsPage(controller)
        for i, (name, page) in enumerate([("Home", self.home), ("Materials", self.materials),
                                          ("Settings", self.settings_page)]):
            button = QPushButton(tr(name).upper())
            button.setObjectName("Nav")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.nav.addButton(button, i)
            header.addWidget(button)
            self.stack.addWidget(page if page is self.materials else _scroll(page))
        self.nav.button(0).setChecked(True)
        self.nav.idClicked.connect(self._go)
        header.addStretch(1)
        ask = _primary(tr("Ask me now"))
        ask.clicked.connect(controller.ask_now)
        header.addWidget(ask)
        root.addLayout(header)
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)

    def _go(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        if index == 2:
            self.settings_page.load()
        self.c.refresh()

    def refresh(self, snapshot: dict, materials: list) -> None:
        self.home.refresh(snapshot)
        self.materials.refresh(materials, snapshot["folder"], snapshot.get("progress"),
                               snapshot.get("learned"), snapshot.get("learn_threshold", 0), snapshot.get("disabled"))

    def closeEvent(self, event) -> None:
        if self.c.keep_running_in_tray():
            event.ignore()
            self.hide()
        else:
            event.accept()
            self.c.quit()
