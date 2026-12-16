"""The full-screen "toll": one question before the distracting site opens.

Two kinds of question: a 4-option test, or a typed answer that is checked locally first and by
the AI when the wording differs from the reference. Each question has its own difficulty
(easy / medium / hard, decided when it was generated), which sets the XP it gives or takes.
"""

from __future__ import annotations

import copy
from concurrent.futures import Executor
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QElapsedTimer, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication, QKeyEvent
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from .. import difficulty, gamify, scheduler
from ..i18n import count, tr
from ..db import Question
from ..grader import Grade, grade_choice
from . import icons, theme
from .widgets import Card, KeyButton, Screen, TickBar, label, progress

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
    adaptive: tuple[int, int] | None = None   # (level, streak) of the adaptive mode; None for a fixed difficulty
    lock: bool = False           # Settings.lock_until_answered: no answer keeps the site locked
    locked: bool = False         # the sites are locked now: only a correct answer opens them
    lock_after_wrong: int = 0    # Settings.lock_after_wrong: this many wrong answers in a row lock the sites (0 = off)
    wrong_in_row: int = 0        # Settings.wrong_in_row: wrong answers in a row before this toll

    @property
    def wrong_left(self) -> int:
        """Wrong answers in a row still allowed before the sites lock (1 = this one locks); 0 = the rule is off."""
        return max(1, self.lock_after_wrong - self.wrong_in_row) if self.lock_after_wrong > 0 else 0


class OptionButton(QPushButton):
    """One of four answers, drawn as a key: the letter and number that pick it, then the answer."""

    def __init__(self, index: int, text: str):
        super().__init__()
        self.setObjectName("Option")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(96)
        self.setAccessibleName(f"{LETTERS[index]}: {text}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 14)
        layout.setSpacing(6)
        self.badge = label(f"{LETTERS[index]} · {index + 1}", "KeyHint", caps=True)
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
    finished = Signal(dict)   # verdict, user_answer, seconds, xp, trigger, difficulty
    _graded = Signal(object)  # Grade, delivered from the worker thread

    def __init__(self, question: Question, ctx: TollContext,
                 grade_text: Callable[[Question, str], Grade], executor: Executor):
        super().__init__()
        self.q = question
        self.ctx = ctx
        self.level = min(max(question.level or difficulty.MEDIUM, difficulty.EASY), difficulty.HARD)
        self.as_choice = question.kind == "choice" and bool(question.options)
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
        # a laptop screen (1366×768, or 1920×1080 at 150 %): smaller type and keys, so a two-line question,
        # four options and the result still fit without scrolling
        screen = QGuiApplication.primaryScreen()
        self.compact = screen is not None and screen.availableGeometry().height() < 860
        root = QVBoxLayout(self)
        root.setContentsMargins(*((24, 20, 24, 18) if self.compact else (28, 28, 28, 24)))
        root.setSpacing(10 if self.compact else 14)
        root.addWidget(self._screen())
        self.timer_bar = TickBar(30)
        self.timer_bar.setAccessibleName(tr("speed bonus"))
        root.addWidget(self.timer_bar)

        center = QHBoxLayout()
        center.addSpacing(24)
        column = QWidget()
        column.setMaximumWidth(1040)
        column.setMinimumWidth(640)
        self.column = QVBoxLayout(column)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(16 if self.compact else 26)
        center.addWidget(column, 8)
        center.addStretch(1)

        root.addStretch(1)
        root.addLayout(center)
        root.addStretch(1)
        root.addWidget(self._keys())

        # meta: level · kind · source
        meta = QHBoxLayout()
        meta.setSpacing(10)
        meta.addWidget(self._level_badge())
        meta.addWidget(label(tr("CHOOSE ONE") if self.as_choice else tr("WRITE THE ANSWER"), "KindBadge", caps=True))
        if self.q.source:
            meta.addWidget(label(self.q.source, "Muted", 13, caps=True))
        meta.addStretch(1)
        self.column.addLayout(meta)

        if self.q.context:      # the section, the worked example, the sentence before: what the question is about
            context = label(self.q.context, "Muted", 15 if self.compact else 18, wrap=True)
            context.setTextFormat(Qt.TextFormat.PlainText)       # "a < 1" is math, not a tag
            context.setAccessibleName(tr("Context: {context}", context=self.q.context))
            self.column.addWidget(context)

        size = 30 if self.compact else 40
        question = label(self.q.question, display=True, size=size, wrap=True)
        question.setFont(theme.display_font(size, QFont.Weight.Medium))
        question.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.column.addWidget(question)

        if self.as_choice:
            self._build_choice()
        else:
            self._build_text()

        self.checking = label(tr("Checking your answer…"), "Muted", 15)
        self.checking.hide()
        self.column.addWidget(self.checking)

        self.result_card = Card(spacing=8, padding=20)
        self.result_card.setObjectName("Result")
        self.result_title = label(display=True, size=22, bold=True)
        self.result_detail = label(wrap=True, size=16)
        self.result_note = label("", "Muted", 14, wrap=True)
        self.continue_btn = KeyButton(tr("Continue"), "Enter", "Primary", width=170, height=64 if self.compact else 72)
        self.continue_btn.clicked.connect(self._finish)
        bottom = QHBoxLayout()
        bottom.setSpacing(16)
        bottom.addWidget(self.result_note, 1)
        bottom.addWidget(self.continue_btn, 0, Qt.AlignmentFlag.AlignBottom)
        self.result_card.body.addWidget(self.result_title)
        self.result_card.body.addWidget(self.result_detail)
        self.result_card.body.addLayout(bottom)
        self.result_card.hide()
        self.column.addWidget(self.result_card)

    def _build_text(self) -> None:
        self.input = QLineEdit()
        self.input.setObjectName("AnswerInput")
        self.input.setPlaceholderText(tr("Type your answer and press Enter"))
        self.input.setAccessibleName(tr("Type your answer and press Enter"))
        self.input.setMinimumHeight(56 if self.compact else 66)
        self.input.returnPressed.connect(self._check_text)
        self.column.addWidget(self.input)

    def _build_choice(self) -> None:
        grid = QGridLayout()
        grid.setSpacing(14)
        self.options: list[OptionButton] = []
        for i, text in enumerate(self.q.options[:4]):
            button = OptionButton(i, text)
            if self.compact:
                button.setMinimumHeight(76)
            button.clicked.connect(lambda _=False, i=i: self._pick(i))
            grid.addWidget(button, i // 2, i % 2)
            self.options.append(button)
        self.column.addLayout(grid)
        self.column.addWidget(label(tr("Click an option or press A–D"), "Dim", 13))

    def _level_badge(self) -> QLabel:
        """EASY / MEDIUM / HARD; hard is the orange one."""
        name = tr(difficulty.NAMES[self.level])
        badge = label(name, "LevelBadge", caps=True)
        badge.setProperty("level", self.level)
        badge.setToolTip(tr("Correct: +{gain} XP · wrong or “I don’t know”: −{loss} XP",
                            gain=gamify.XP_CORRECT[self.level], loss=gamify.XP_MISS[self.level]))
        badge.setAccessibleName(tr("Difficulty: {level}", level=name))
        return badge

    def _screen(self) -> QWidget:
        """The dark display: what is locked, the level and XP, the speed-bonus seconds."""
        screen = Screen()
        screen.setFixedHeight(56)
        name = nice_name(self.ctx.trigger)
        if name and self.ctx.locked:
            heading = tr("{name} stays locked until a correct answer", name=name)
        elif name:
            heading = tr("{name} is locked until you answer", name=name)
        else:
            heading = tr("Quick question")
        screen.body.addWidget(label(heading, size=14, caps=True))
        screen.body.addStretch(1)
        lvl = self.ctx.level
        screen.body.addWidget(label(tr("Level {n}", n=lvl.number), "ScreenDim", 14, caps=True))
        bar_xp = progress(lvl.progress, thin=True)
        bar_xp.setFixedWidth(120)
        screen.body.addWidget(bar_xp)
        screen.body.addWidget(label(f"{lvl.xp} / {lvl.ceiling} XP", "ScreenAccent", 14, caps=True))
        self.timer_label = label(tr("{s} s · speed bonus", s=self.ctx.timer_seconds), size=14, caps=True)
        self.timer_label.setMinimumWidth(220)
        self.timer_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        screen.body.addWidget(self.timer_label)
        return screen

    def _keys(self) -> QWidget:
        """The keys under the question: check (typed answers), I don't know, skip; streak and today on the right.
        Hidden once the answer is graded: then the result has its own Continue key."""
        self.keys = QWidget()
        self.keys.setObjectName("Transparent")
        row = QHBoxLayout(self.keys)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        lvl = self.ctx.level
        height = 68 if self.compact else 84
        loss = min(gamify.XP_MISS[self.level], lvl.xp)
        if not self.as_choice:
            self.check_btn = KeyButton(tr("Check"), f"Enter · +{gamify.XP_CORRECT[self.level]} XP", "Primary", height=height)
            self.check_btn.clicked.connect(self._check_text)
            row.addWidget(self.check_btn)
        self.dont_know = KeyButton(tr("I don’t know"), f"−{loss} XP" if loss else tr("no XP"), height=height)
        self.dont_know.clicked.connect(lambda: self._pick(None) if self.as_choice else self._submit_text(""))
        row.addWidget(self.dont_know)

        self.skip_cost = abs(gamify.XP_SKIP) * (1 if self.ctx.skips_left > 0 else 2)
        can_pay = lvl.xp >= self.skip_cost      # a skip is bought with XP
        if not can_pay:
            text, key, hint = (tr("Skip needs {cost} XP — you have {xp}", cost=self.skip_cost, xp=lvl.xp),
                               tr("Skip"), tr("needs {cost} XP", cost=self.skip_cost))
        elif self.ctx.skips_left > 0:
            text, key, hint = (tr("Skip — costs {cost} XP · {left} left today", cost=self.skip_cost, left=self.ctx.skips_left),
                               tr("Skip"), tr("−{cost} XP · {left} left", cost=self.skip_cost, left=self.ctx.skips_left))
        else:
            text, key, hint = (tr("Skip anyway — costs {cost} XP", cost=self.skip_cost),
                               tr("Skip anyway"), f"−{self.skip_cost} XP")
        self.skip_btn = KeyButton(key, hint, "Dark", width=170, height=height)
        if self._locks_on_give_up():
            text += "\n" + tr("{name} stays locked: the next question comes at once.", name=nice_name(self.ctx.trigger))
        self.skip_btn.setToolTip(text if can_pay else
                                 text + "\n" + tr("Earn XP with correct answers to buy skips. Or press “I don’t know”."))
        self.skip_btn.setEnabled(can_pay)
        self.skip_btn.clicked.connect(self._skip)
        row.addWidget(self.skip_btn)
        row.addStretch(1)

        streak = tr("Streak: {days}", days=count(self.ctx.streak, "day")) if self.ctx.streak else tr("Start a streak today")
        today = tr("Today: {tolls}", tolls=count(self.ctx.tolls_today, "toll"))
        info = label(f"{streak}\n{today}", "Muted", 13, caps=True)
        info.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        row.addWidget(info, 0, Qt.AlignmentFlag.AlignBottom)
        return self.keys

    # ------------------------------------------------------------ behaviour

    def present(self) -> None:
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self._clock.start()
        self._ticker.start(100)
        if not self.as_choice:
            QTimer.singleShot(50, self.input.setFocus)

    def _locks_on_give_up(self) -> bool:
        return self.ctx.lock and self.ctx.trigger is not None

    def _keeps_locked(self, verdict: str, user_answer: str) -> bool:
        """The sites are (or stay) locked after this answer: no free time. The same rules as app.lock_after:
        the last allowed wrong answer in a row (any toll), no answer on a site's toll, any miss while locked."""
        if verdict in ("correct", "partial"):
            return False
        if self.ctx.locked or self.ctx.wrong_left == 1:
            return True
        return self._locks_on_give_up() and (verdict == "skipped" or not (user_answer or "").strip())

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
        detail = grade.feedback          # only "Could not check the answer."; the AI's own words are not shown
        if grade.verdict != "correct":
            answer = tr("Answer: {answer}", answer=self.q.answer)
            detail = f"{detail}\n{answer}" if detail else answer
        self._show_result(grade.verdict, self._answer, self._elapsed, detail)

    def _pick(self, index: int | None) -> None:
        """index None: "I don't know" on a test."""
        if self._result is not None:
            return
        self._ticker.stop()
        grade = grade_choice(self.q, index) if index is not None else Grade("wrong", "", "local")
        for i, button in enumerate(self.options):
            if i == self.q.correct_index:
                button.set_state("correct")
            elif i == index:
                button.set_state("wrong")
            else:
                button.set_state("dim")
            button.setEnabled(False)
        self.skip_btn.setEnabled(False)
        self.dont_know.setEnabled(False)
        right = self.q.correct_index
        detail = "" if grade.verdict == "correct" else tr("Answer: {answer}", answer=f"{LETTERS[right]} — {self.q.options[right]}")
        self._show_result(grade.verdict, self.q.options[index] if index is not None else "", self._seconds(), detail)

    def _show_result(self, verdict: str, user_answer: str, seconds: float, detail: str) -> None:
        fast = verdict == "correct" and seconds <= self.ctx.timer_seconds
        before = self.ctx.level
        xp = gamify.xp_for(verdict, fast, self.level, balance=before.xp)
        after = gamify.level_for(before.xp + xp)
        titles = {"correct": ("Correct", "Good"), "partial": ("Almost", "Warn"), "wrong": ("Not this time", "Warn")}
        title, style = titles[verdict]
        if xp > 0:
            bonus = f" · {tr('speed bonus')}" if fast else ""
            self.result_title.setText(f"{tr(title)} · +{xp} XP{bonus}")
        elif xp < 0:
            self.result_title.setText(f"{tr(title)} · −{-xp} XP")
        else:   # nothing left to lose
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
        # a correct answer buys longer free time: a minute more for every level the user's XP reached
        perk = gamify.free_time_bonus(after.number) if verdict == "correct" else 0
        free = self.ctx.unlock_minutes + perk
        name = nice_name(self.ctx.trigger)
        notes = []
        if self._keeps_locked(verdict, user_answer):
            free = 0
            just_locked = not self.ctx.locked and self.ctx.wrong_left == 1
            if just_locked and name:
                notes.append(tr("Missed answers in a row: {n}. {name} is locked until you answer a question correctly.",
                                n=self.ctx.lock_after_wrong, name=name))
            elif just_locked:
                notes.append(tr("Missed answers in a row: {n}. YouTube, TikTok and the other sites are locked until "
                                "you answer a question correctly.", n=self.ctx.lock_after_wrong))
            elif name:
                notes.append(tr("{name} stays locked: answer the next question correctly to open it.", name=name))
            else:
                notes.append(tr("The sites stay locked: answer a question correctly to open them."))
        elif self.ctx.wrong_left > 1:
            if name:
                notes.append(tr("{name} is open for {minutes} min.", name=name, minutes=free))
            notes.append(tr("Missed answers in a row left before the sites lock: {n}.", n=self.ctx.wrong_left - 1))
        elif name and perk:
            notes.append(tr("{name} is open for {minutes} min (+{perk} for Level {level}).",
                            name=name, minutes=free, perk=perk, level=after.number))
        elif name:
            notes.append(tr("{name} is open for {minutes} min.", name=name, minutes=free))
        notes.append(tr("Next review in {when}.", when=next_in))
        if after.number > before.number:
            notes.append(tr("Level up: Level {n}, {perk} min more free time after a correct answer.",
                            n=after.number, perk=gamify.free_time_bonus(after.number)))
        elif after.number < before.number:
            notes.append(tr("Level down: Level {n}.", n=after.number))
        if self.ctx.adaptive:
            level, streak = self.ctx.adaptive
            new_level, _ = difficulty.adapt(level, streak, verdict)
            if new_level > level:
                notes.append(tr("{n} correct in a row: harder questions from now on.", n=difficulty.UP_AFTER))
            elif new_level < level:
                notes.append(tr("{n} mistakes in a row: easier questions for now.", n=difficulty.DOWN_AFTER))
        self.result_note.setText(" ".join(notes))

        self._result = {"verdict": verdict, "user_answer": user_answer, "seconds": round(seconds, 1),
                        "xp": xp, "trigger": self.ctx.trigger, "free_minutes": free}
        self.keys.hide()
        self.result_card.show()
        self.continue_btn.setFocus()

    def _skipped(self) -> dict:
        return {"verdict": "skipped", "user_answer": None, "seconds": round(self._seconds(), 1),
                "xp": max(-self.skip_cost, -self.ctx.level.xp), "trigger": self.ctx.trigger,
                "free_minutes": 0 if self._keeps_locked("skipped", "") else self.ctx.unlock_minutes}

    def _skip(self) -> None:
        if self._result is not None:
            return
        self._result = self._skipped()
        self._finish()

    def _finish(self) -> None:
        if self._done:
            return
        self._done = True
        self._ticker.stop()
        self.finished.emit(self._result or self._skipped())
        self.close()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if self._result is not None and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._finish()
            return
        if self.as_choice and self._result is None:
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
