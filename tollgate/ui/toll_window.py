"""The full-screen "toll": one question before the distracting site opens.

Two kinds of question: a 4-option test, or a typed answer that is checked
locally first and by Claude when the wording differs from the reference.
"""

from __future__ import annotations

import copy
from concurrent.futures import Executor
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QElapsedTimer, Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QVBoxLayout, QWidget)

from .. import gamify, scheduler
from ..i18n import count, tr
from ..db import Question
from ..grader import Grade, grade_choice
from . import icons, theme
from .widgets import Card, icon_label, label, progress

LETTERS = "ABCD"
NICE_NAMES = {"youtube": "YouTube", "reddit": "Reddit", "tiktok": "TikTok", "instagram": "Instagram",
              "facebook": "Facebook", "twitter": "Twitter", "x.com": "X", "netflix": "Netflix",
              "twitch": "Twitch", "steam": "Steam"}


def nice_name(trigger: str | None) -> str | None:
    if not trigger:
        return None
    return NICE_NAMES.get(trigger.casefold(), trigger)


@dataclass
class TollContext:
    trigger: str | None          # None when the user asked for a question themselves
    level: gamify.Level
    streak: int
    tolls_today: int
    skips_left: int
    timer_seconds: int
    unlock_minutes: int


class OptionButton(QPushButton):
    def __init__(self, index: int, text: str):
        super().__init__()
        self.setObjectName("Option")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(76)
        self.setAccessibleName(f"{LETTERS[index]}: {text}")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(14)
        self.badge = QLabel(LETTERS[index])
        self.badge.setObjectName("Badge")
        self.badge.setFixedSize(34, 34)
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text = QLabel(text)
        self.text.setObjectName("OptionText")
        self.text.setWordWrap(True)
        layout.addWidget(self.badge)
        layout.addWidget(self.text, 1)

    def set_state(self, state: str) -> None:
        for w in (self, self.badge, self.text):
            w.setProperty("state", state)
            theme.repolish(w)


class TollWindow(QWidget):
    finished = Signal(dict)   # verdict, user_answer, seconds, xp, trigger
    _graded = Signal(object)  # Grade, delivered from the worker thread

    def __init__(self, question: Question, ctx: TollContext,
                 grade_text: Callable[[Question, str], Grade], executor: Executor):
        super().__init__()
        self.q = question
        self.ctx = ctx
        self._grade_text = grade_text
        self._executor = executor
        self._done = False
        self._result: dict | None = None
        self._clock = QElapsedTimer()
        self._graded.connect(self._on_graded)

        self.setWindowTitle("Tollgate")
        self.setWindowIcon(icons.app_icon())
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint)
        self._build()

        self._ticker = QTimer(self)
        self._ticker.timeout.connect(self._tick)

    # ------------------------------------------------------------ layout

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._top_bar())
        root.addWidget(self._divider())

        center = QHBoxLayout()
        center.addStretch(1)
        column = QWidget()
        column.setMaximumWidth(920)
        column.setMinimumWidth(640)
        self.column = QVBoxLayout(column)
        self.column.setSpacing(26)
        center.addWidget(column, 8)
        center.addStretch(1)

        root.addStretch(1)
        root.addLayout(center)
        root.addStretch(1)
        root.addWidget(self._divider())
        root.addWidget(self._bottom_bar())

        # meta: TOLL · kind · source
        meta = QHBoxLayout()
        meta.setSpacing(12)
        meta.addStretch(1)
        badge = label(tr("TOLL"), "TollBadge")
        meta.addWidget(badge)
        kind = label(tr("CHOOSE ONE") if self.q.kind == "choice" else tr("WRITE THE ANSWER"), "KindBadge")
        meta.addWidget(kind)
        if self.q.source:
            meta.addWidget(label(self.q.source, "Muted", 14))
        meta.addStretch(1)
        self.column.addLayout(meta)

        question = label(self.q.question, display=True, size=38, wrap=True)
        question.setAlignment(Qt.AlignmentFlag.AlignCenter)
        question.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.column.addWidget(question)

        timer_row = QHBoxLayout()
        timer_row.setSpacing(12)
        timer_row.addStretch(1)
        self.timer_bar = progress(1.0, thin=True)
        self.timer_bar.setMaximumWidth(560)
        self.timer_label = label(tr("{s} s · speed bonus", s=self.ctx.timer_seconds), "Muted", 13)
        self.timer_label.setMinimumWidth(130)
        timer_row.addWidget(self.timer_bar, 1)
        timer_row.addWidget(self.timer_label)
        timer_row.addStretch(1)
        self.column.addLayout(timer_row)

        if self.q.kind == "choice" and self.q.options:
            self._build_choice()
        else:
            self._build_text()

        self.checking = label(tr("Checking your answer…"), "Muted", 15)
        self.checking.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.checking.hide()
        self.column.addWidget(self.checking)

        self.result_card = Card(spacing=8, padding=20)
        self.result_title = label(display=True, size=22, bold=True)
        self.result_detail = label(wrap=True, size=16)
        self.result_note = label("", "Muted", 14, wrap=True)
        self.continue_btn = QPushButton(tr("Continue"))
        self.continue_btn.setObjectName("Primary")
        self.continue_btn.setMinimumHeight(46)
        self.continue_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.continue_btn.clicked.connect(self._finish)
        bottom = QHBoxLayout()
        bottom.addWidget(self.result_note, 1)
        bottom.addWidget(self.continue_btn)
        self.result_card.body.addWidget(self.result_title)
        self.result_card.body.addWidget(self.result_detail)
        self.result_card.body.addLayout(bottom)
        self.result_card.hide()
        self.column.addWidget(self.result_card)

    def _build_text(self) -> None:
        self.input = QLineEdit()
        self.input.setObjectName("AnswerInput")
        self.input.setPlaceholderText(tr("Type your answer and press Enter"))
        self.input.setMinimumHeight(62)
        self.input.returnPressed.connect(self._check_text)
        self.column.addWidget(self.input)

        buttons = QHBoxLayout()
        self.dont_know = QPushButton(tr("I don’t know"))
        self.dont_know.setObjectName("Ghost")
        self.dont_know.setMinimumHeight(46)
        self.dont_know.clicked.connect(lambda: self._submit_text(""))
        self.check_btn = QPushButton(tr("Check  ⏎"))
        self.check_btn.setObjectName("Primary")
        self.check_btn.setMinimumHeight(46)
        self.check_btn.setMinimumWidth(150)
        self.check_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check_btn.clicked.connect(self._check_text)
        buttons.addWidget(self.dont_know)
        buttons.addStretch(1)
        buttons.addWidget(self.check_btn)
        self.column.addLayout(buttons)

    def _build_choice(self) -> None:
        grid = QGridLayout()
        grid.setSpacing(14)
        self.options: list[OptionButton] = []
        for i, text in enumerate(self.q.options[:4]):
            button = OptionButton(i, text)
            button.clicked.connect(lambda _=False, i=i: self._pick(i))
            grid.addWidget(button, i // 2, i % 2)
            self.options.append(button)
        self.column.addLayout(grid)
        hint = label(tr("Click an option or press A–D"), "Dim", 13)
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.column.addWidget(hint)

    def _top_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(60)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(32, 0, 32, 0)
        layout.setSpacing(10)
        name = nice_name(self.ctx.trigger)
        layout.addWidget(icon_label(icons.lock()))
        layout.addWidget(label(tr("{name} is locked until you answer", name=name) if name else tr("Quick question"), "Muted", 14))
        layout.addStretch(1)
        lvl = self.ctx.level
        layout.addWidget(label(tr("Level {n}", n=lvl.number), display=True, size=14))
        bar_xp = progress(lvl.progress, thin=True)
        bar_xp.setFixedWidth(140)
        layout.addWidget(bar_xp)
        layout.addWidget(label(f"{lvl.xp} / {lvl.ceiling} XP", "Muted", 13))
        return bar

    def _bottom_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("BottomBar")
        bar.setFixedHeight(64)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(32, 0, 32, 0)
        layout.setSpacing(10)
        layout.addWidget(icon_label(icons.flame()))
        streak = tr("Streak: {days}", days=count(self.ctx.streak, "day")) if self.ctx.streak else tr("Start a streak today")
        layout.addWidget(label(streak, "Warn", 14))
        layout.addSpacing(16)
        layout.addWidget(label(tr("Today: {tolls}", tolls=count(self.ctx.tolls_today, "toll")), "Muted", 14))
        layout.addStretch(1)
        self.skip_cost = abs(gamify.XP_SKIP) * (1 if self.ctx.skips_left > 0 else 2)
        text = (tr("Skip — costs {cost} XP · {left} left today", cost=self.skip_cost, left=self.ctx.skips_left)
                if self.ctx.skips_left > 0 else tr("Skip anyway — costs {cost} XP", cost=self.skip_cost))
        self.skip_btn = QPushButton(text)
        self.skip_btn.setObjectName("Ghost")
        self.skip_btn.setMinimumHeight(44)
        self.skip_btn.clicked.connect(self._skip)
        layout.addWidget(self.skip_btn)
        return bar

    @staticmethod
    def _divider() -> QFrame:
        line = QFrame()
        line.setObjectName("Divider")
        return line

    # ------------------------------------------------------------ behaviour

    def present(self) -> None:
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self._clock.start()
        self._ticker.start(100)
        if self.q.kind != "choice":
            QTimer.singleShot(50, self.input.setFocus)

    def _seconds(self) -> float:
        return self._clock.elapsed() / 1000.0

    def _tick(self) -> None:
        left = max(0.0, self.ctx.timer_seconds - self._seconds())
        self.timer_bar.setValue(int(left / max(1, self.ctx.timer_seconds) * 1000))
        if left <= 0:
            self.timer_label.setText(tr("No speed bonus"))
            self._ticker.stop()
        else:
            self.timer_label.setText(tr("{s} s · speed bonus", s=int(left) + 1))

    def _check_text(self) -> None:
        if self._result is None and self.input.isEnabled():
            self._submit_text(self.input.text().strip())

    def _submit_text(self, answer: str) -> None:
        self._ticker.stop()
        self._answer = answer
        self._elapsed = self._seconds()
        for w in (self.input, self.check_btn, self.dont_know, self.skip_btn):
            w.setEnabled(False)
        if not answer:
            self._on_graded(Grade("wrong", "", "local"))
            return
        self.checking.show()
        future = self._executor.submit(self._grade_text, self.q, answer)
        future.add_done_callback(self._deliver)

    def _deliver(self, future) -> None:
        """Runs on the worker thread; hands the grade to the UI thread."""
        grade = future.result() if not future.exception() else Grade("wrong", tr("Could not check the answer."), "local")
        try:
            self._graded.emit(grade)
        except RuntimeError:
            pass  # the window was closed while the answer was being checked

    def _on_graded(self, grade: Grade) -> None:
        if self._done:
            return
        self.checking.hide()
        detail = grade.feedback
        if not detail and grade.verdict != "correct":
            detail = tr("Answer: {answer}", answer=self.q.answer)
        self._show_result(grade.verdict, self._answer, self._elapsed, detail)

    def _pick(self, index: int) -> None:
        if self._result is not None:
            return
        self._ticker.stop()
        grade = grade_choice(self.q, index)
        for i, button in enumerate(self.options):
            if i == self.q.correct_index:
                button.set_state("correct")
            elif i == index:
                button.set_state("wrong")
            else:
                button.set_state("dim")
            button.setEnabled(False)
        self.skip_btn.setEnabled(False)
        detail = "" if grade.verdict == "correct" else tr("Answer: {answer}", answer=f"{LETTERS[self.q.correct_index]} — {self.q.answer}")
        self._show_result(grade.verdict, self.q.options[index], self._seconds(), detail)

    def _show_result(self, verdict: str, user_answer: str, seconds: float, detail: str) -> None:
        fast = verdict == "correct" and seconds <= self.ctx.timer_seconds
        xp = gamify.xp_for(verdict, fast)
        titles = {"correct": ("Correct", "Accent"), "partial": ("Almost", "Warn"), "wrong": ("Not this time", "Warn")}
        title, style = titles[verdict]
        if xp > 0:
            bonus = f" · {tr('speed bonus')}" if fast else ""
            self.result_title.setText(f"{tr(title)} · +{xp} XP{bonus}")
        else:   # XP only for correct answers
            self.result_title.setText(f"{tr(title)} · {tr('no XP')}")
        self.result_title.setObjectName(style)
        theme.repolish(self.result_title)

        lines = [detail] if detail else []
        if self.q.explanation:
            lines.append(self.q.explanation)
        self.result_detail.setText("\n".join(lines))
        self.result_detail.setVisible(bool(lines))

        preview = scheduler.review(copy.copy(self.q), verdict)
        next_in = scheduler.describe_interval(preview.due_at - (preview.last_review_at or 0))
        name = nice_name(self.ctx.trigger)
        unlock = tr("{name} is open for {minutes} min. ", name=name, minutes=self.ctx.unlock_minutes) if name else ""
        self.result_note.setText(unlock + tr("Next review in {when}.", when=next_in))

        self._result = {"verdict": verdict, "user_answer": user_answer, "seconds": round(seconds, 1),
                        "xp": xp, "trigger": self.ctx.trigger}
        self.result_card.show()
        self.continue_btn.setFocus()

    def _skip(self) -> None:
        if self._result is not None:
            return
        self._result = {"verdict": "skipped", "user_answer": None, "seconds": round(self._seconds(), 1),
                        "xp": -self.skip_cost, "trigger": self.ctx.trigger}
        self._finish()

    def _finish(self) -> None:
        if self._done:
            return
        self._done = True
        self._ticker.stop()
        result = self._result or {"verdict": "skipped", "user_answer": None, "seconds": round(self._seconds(), 1),
                                  "xp": -self.skip_cost, "trigger": self.ctx.trigger}
        self.finished.emit(result)
        self.close()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if self._result is not None and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._finish()
            return
        if self.q.kind == "choice" and self._result is None:
            keys = {Qt.Key.Key_A: 0, Qt.Key.Key_B: 1, Qt.Key.Key_C: 2, Qt.Key.Key_D: 3,
                    Qt.Key.Key_1: 0, Qt.Key.Key_2: 1, Qt.Key.Key_3: 2, Qt.Key.Key_4: 3}
            if key in keys and keys[key] < len(self.options):
                self._pick(keys[key])
                return
        if key == Qt.Key.Key_Escape:
            return  # the toll can be skipped with the button, not dismissed by accident
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        if not self._done:
            self._finish()
        super().closeEvent(event)
