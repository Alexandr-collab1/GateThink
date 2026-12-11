"""Main window: progress (home), study materials and settings."""

from __future__ import annotations

import time
from datetime import date, datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QMainWindow, QPushButton, QScrollArea, QStackedWidget, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import db
from ..i18n import count, tr
from . import icons
from .settings_page import SettingsPage
from .widgets import Card, Heatmap, clear_layout, heat_legend, icon_label, label, progress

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
        root.setSpacing(16)

        cards = QHBoxLayout()
        cards.setSpacing(16)

        level = Card()
        level.body.addWidget(label(tr("Level"), "Muted", 13))
        self.level_number = label("1", display=True, size=40, bold=True)
        self.level_title = label("Novice", size=15, bold=True)
        level.body.addLayout(self._baseline(self.level_number, self.level_title))
        self.level_bar = progress(0)
        level.body.addWidget(self.level_bar)
        self.level_hint = label("", "Muted", 13)
        level.body.addWidget(self.level_hint)
        cards.addWidget(level, 1)

        streak = Card()
        streak.body.addWidget(label(tr("Streak"), "Muted", 13))
        self.streak_value = label("0 days", display=True, size=40, bold=True)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(icon_label(icons.flame(size=32)))
        row.addWidget(self.streak_value)
        row.addStretch(1)
        streak.body.addLayout(row)
        self.streak_hint = label("", "Muted", 13, wrap=True)
        streak.body.addWidget(self.streak_hint)
        cards.addWidget(streak, 1)

        today = Card()
        today.body.addWidget(label(tr("Today"), "Muted", 13))
        self.today_value = label("0", display=True, size=40, bold=True)
        self.today_sub = label("answered", "Muted", 15)
        today.body.addLayout(self._baseline(self.today_value, self.today_sub))
        self.today_bar = progress(0)
        today.body.addWidget(self.today_bar)
        self.today_hint = label("", "Muted", 13, wrap=True)
        today.body.addWidget(self.today_hint)
        reset = _ghost(tr("Reset today"))
        reset.setMinimumHeight(32)
        reset.setToolTip(tr("Count today's tolls from 0 again: the daily limit and free skips start over. "
                            "XP, streak and history stay."))
        reset.clicked.connect(self.c.reset_today)
        today.body.addWidget(reset, 0, Qt.AlignmentFlag.AlignLeft)
        cards.addWidget(today, 1)
        root.addLayout(cards)

        middle = QHBoxLayout()
        middle.setSpacing(16)
        heat = Card(spacing=14)
        head = QHBoxLayout()
        head.addWidget(label(tr("Last 12 weeks"), display=True, size=18))
        head.addStretch(1)
        self.total_label = label("", "Muted", 13)
        head.addWidget(self.total_label)
        heat.body.addLayout(head)
        self.heatmap = Heatmap(12)
        heat.body.addWidget(self.heatmap)
        heat.body.addWidget(heat_legend())
        middle.addWidget(heat, 3)

        status = Card(spacing=10)
        status.body.addWidget(label(tr("STATUS"), "Eyebrow"))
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

        root.addWidget(label(tr("Subjects"), display=True, size=18))
        self.subjects = QGridLayout()
        self.subjects.setSpacing(12)
        root.addLayout(self.subjects)
        root.addStretch(1)

    @staticmethod
    def _baseline(big: QLabel, small: QLabel) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(big, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(small, 0, Qt.AlignmentFlag.AlignBottom)
        row.addStretch(1)
        return row

    def refresh(self, s: dict) -> None:
        lvl = s["level"]
        self.level_number.setText(str(lvl.number))
        self.level_title.setText(tr(lvl.title))
        self.level_bar.setValue(int(lvl.progress * 1000))
        self.level_hint.setText(tr("{xp} / {ceiling} XP to Level {next}", xp=lvl.xp, ceiling=lvl.ceiling, next=lvl.number + 1))

        self.streak_value.setText(count(s["streak"], "day"))
        if s["heat"].get(date.today().isoformat()):   # not s["today"]: "Reset today" keeps the streak
            self.streak_hint.setText(tr("Done for today. Keep it going tomorrow."))
        elif s["streak"]:
            self.streak_hint.setText(tr("Answer 1 question today to keep it."))
        else:
            self.streak_hint.setText(tr("Answer a question to start a streak."))

        today = s["today"]
        self.today_value.setText(str(today["answered"]))
        self.today_sub.setText(tr("answered · {n} skipped", n=today["skipped"]))
        self.today_bar.setValue(int(min(1.0, today["tolls"] / max(1, s["daily_limit"])) * 1000))
        self.today_hint.setText(tr("{due} questions waiting · limit {limit} tolls a day", due=s["due"], limit=s["daily_limit"]))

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
            card.body.addWidget(label(subj["name"], size=15, bold=True))
            card.body.addWidget(label(tr("{questions} questions · {due} due", questions=subj["questions"], due=subj["due"]), "Muted", 13))
            row = QHBoxLayout()
            row.addWidget(progress(subj["mastery"]), 1)
            row.addWidget(label(f"{round(subj['mastery'] * 100)}%", display=True, size=15, bold=True))
            card.body.addLayout(row)
            card.body.addWidget(label(tr("mastery"), "Muted", 12))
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
        root.addWidget(label(tr("Materials"), display=True, size=22))
        root.addWidget(label(tr("Put PDF, PPTX, DOCX, TXT or MD files into your study folder. Each subfolder is a subject, for example "
                                "Study/Biology/lecture-4.pdf. New files are picked up within a minute."), "Muted", 14, wrap=True))

        actions = QHBoxLayout()
        self.folder_label = label("", "Chip")
        actions.addWidget(self.folder_label)
        actions.addStretch(1)
        for text, slot in [("Open folder", self.c.open_study_folder), ("Rescan now", self.c.rescan),
                           ("Regenerate selected", self._regenerate), ("Combine folder", self._combine),
                           ("Remove demo questions", self.c.remove_demo)]:
            button = _ghost(tr(text))
            button.clicked.connect(slot)
            actions.addWidget(button)
            if text == "Regenerate selected":
                button.setToolTip(tr("New questions for the selected files, different from the current ones. "
                                     "XP and history stay."))
            if text == "Combine folder":
                self.combine_btn = button
                button.setToolTip(tr("Make questions from all files of the selected file's folder together "
                                     "(for example a lecture, a textbook chapter and notes on one topic). "
                                     "Select a combined folder to separate it again."))
        root.addLayout(actions)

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
        root.addWidget(self.table, 1)

    def _selected_ids(self) -> list[int]:
        rows = sorted({i.row() for i in self.table.selectedItems()})
        return [self.table.item(r, 0).data(Qt.ItemDataRole.UserRole) for r in rows]

    def _update_combine_label(self) -> None:
        item = self.table.item(self.table.currentRow(), 0) if self.table.selectedItems() else None
        combined = item is not None and bool(item.data(Qt.ItemDataRole.UserRole + 1))
        self.combine_btn.setText(tr("Separate folder") if combined else tr("Combine folder"))

    def refresh(self, materials: list, folder: str, progress: dict | None = None,
                learned: dict | None = None, threshold: int = 0) -> None:
        self.folder_label.setText(folder)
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
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, m["id"])
                item.setData(Qt.ItemDataRole.UserRole + 1, combined)
                self.table.setItem(r, col, item)
        self._update_combine_label()

    def _regenerate(self) -> None:
        ids = self._selected_ids()
        if ids:
            self.c.regenerate(ids)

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
        self.resize(1200, 840)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QHBoxLayout()
        header.setContentsMargins(32, 22, 32, 14)
        header.setSpacing(8)
        header.addWidget(icon_label(icons.gate(size=26)))
        header.addWidget(label("Tollgate", "Accent", display=True, size=21))
        header.addSpacing(24)
        self.nav = QButtonGroup(self)
        self.stack = QStackedWidget()
        self.home = HomePage(controller)
        self.materials = MaterialsPage(controller)
        self.settings_page = SettingsPage(controller)
        for i, (name, page) in enumerate([("Home", self.home), ("Materials", self.materials),
                                          ("Settings", self.settings_page)]):
            button = QPushButton(tr(name))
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
                               snapshot.get("learned"), snapshot.get("learn_threshold", 0))

    def closeEvent(self, event) -> None:
        if self.c.keep_running_in_tray():
            event.ignore()
            self.hide()
        else:
            event.accept()
            self.c.quit()
