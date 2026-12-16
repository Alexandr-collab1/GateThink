"""Settings: free local AI first, then tolls, then the optional paid Claude options."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

from .. import difficulty, hardware, i18n, llm, local_ai
from ..config import DEFAULT_LOCAL_MODEL
from ..i18n import tr
from .widgets import Card, label

if TYPE_CHECKING:
    from ..app import Controller


def _button(text: str, primary: bool = False) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("Primary" if primary else "Ghost")
    button.setMinimumHeight(42)
    return button


def _form() -> QFormLayout:
    form = QFormLayout()
    form.setHorizontalSpacing(24)
    form.setVerticalSpacing(14)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return form


def _spin(lo: int, hi: int, suffix: str = "") -> QSpinBox:
    box = QSpinBox()
    box.setRange(lo, hi)
    box.setSuffix(suffix)
    box.setMinimumWidth(140)
    editor = box.findChild(QLineEdit)
    if editor is not None:
        editor.setTextMargins(8, 0, 0, 0)    # the style sheet's padding does not reach the number
    return box


def memory_hint(total: int | None = None) -> str:
    """Which local model this computer's RAM can run (a small laptop freezes with the big one)."""
    total = hardware.total_memory() if total is None else total
    if total is None:
        return ""
    ram = f"{total / hardware.GIB:.1f}".rstrip("0").rstrip(".")
    model = hardware.recommended_model(total)
    if model is None:
        return tr("This computer has {ram} GB of RAM: too little for a local AI. Tollgate makes questions without it.", ram=ram)
    return tr("This computer has {ram} GB of RAM: use {model} or a smaller model.", ram=ram, model=model)


def local_ai_message(settings) -> str:
    s = local_ai.status(settings, fresh=True)
    model = settings.local_model.strip()
    if not s["running"]:
        return tr("✗ Ollama is not running. Install it for free from ollama.com (or start it), then run:\nollama pull {model}",
                  model=model)
    if not s["model_ready"]:
        return tr("✗ Ollama is running, but the model is not downloaded yet. Run:\nollama pull {model}", model=model)
    return tr("✓ Local AI is ready ({model}). Questions are made on this computer, for free.", model=model)


class SettingsPage(QWidget):
    _message = Signal(object, str)   # target label, text — delivered from worker threads

    def __init__(self, controller: "Controller"):
        super().__init__()
        self.c = controller
        self._message.connect(self._show_message)
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 8, 32, 32)
        root.setSpacing(14)
        root.addWidget(label(tr("Settings"), "Eyebrow", caps=True))

        # ---- interface language
        lang = Card(spacing=12, padding=24)
        form = _form()
        self.language = QComboBox()
        for code, name in i18n.LANGUAGES.items():
            self.language.addItem(name, code)
        self.language.setMinimumWidth(220)
        form.addRow(label(tr("Interface language"), "Muted"), self.language)
        lang.body.addLayout(form)
        root.addWidget(lang)

        # ---- who makes the questions: our own network (default) or the local AI
        ai = Card(spacing=12, padding=24)
        ai.body.addWidget(label(tr("Who makes the questions"), display=True, size=17))
        ai.body.addWidget(label(tr("Tollgate’s own neural network is built in: a few kilobytes, no download, works on "
                                   "any computer. Its questions are simpler: a gap in a sentence of your notes or "
                                   "“Who / What …?”. Ollama runs a bigger AI model on your own computer (free, a few "
                                   "GB to download): its questions are richer, but it is slower and needs 8 GB of RAM."),
                                "Muted", 13, wrap=True))
        form = _form()
        self.engine = QComboBox()
        self.engine.addItem(tr("Tollgate’s own neural network (built in)"), "neural")
        self.engine.addItem(tr("Local AI (Ollama)"), "ollama")
        self.engine.setMinimumWidth(320)
        self.engine.setToolTip(tr("Files already made into questions keep them. To remake a file with the other "
                                  "engine, select it in Materials and press “Regenerate selected”."))
        self.engine.currentIndexChanged.connect(lambda _: self._show_engine())
        form.addRow(label(tr("Questions by"), "Muted"), self.engine)
        self.local_model = QLineEdit()
        check_ai = _button(tr("Check"))
        check_ai.clicked.connect(self._check_local_ai)
        check_ai.setToolTip(tr("Check whether Ollama is running and the model is downloaded"))
        self.download = _button(tr("Download model"))
        self.download.clicked.connect(self._download_model)
        row = QHBoxLayout()
        row.addWidget(self.local_model, 1)
        row.addWidget(check_ai)
        row.addWidget(self.download)
        form.addRow(label(tr("Model"), "Muted"), row)
        form.addRow(QLabel(""), label(memory_hint(), "Dim", 12, wrap=True))
        self.ai_on_battery = QCheckBox(tr("Make AI questions on battery too"))
        self.ai_on_battery.setToolTip(tr("Off: a laptop on battery leaves new files for when the charger is plugged in. "
                                         "The local AI keeps the processor busy for minutes and drains the battery."))
        form.addRow(label(tr("Laptop"), "Muted"), self.ai_on_battery)
        self.ai_status = label("", "Muted", 13, wrap=True)
        self.ai_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addRow(QLabel(""), self.ai_status)
        ai.body.addLayout(form)
        root.addWidget(ai)

        # ---- study and tolls
        main = Card(spacing=12, padding=24)
        form = _form()
        self.folder = QLineEdit()
        browse = _button(tr("Browse"))
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.folder, 1)
        row.addWidget(browse)
        form.addRow(label(tr("Study folder"), "Muted"), row)
        self.triggers = QLineEdit()
        self.triggers.setToolTip(tr("Words in a window title that start a toll, separated by commas"))
        form.addRow(label(tr("Tolls appear on"), "Muted"), self.triggers)
        self.daily_limit = _spin(1, 200)
        form.addRow(label(tr("Tolls per day, at most"), "Muted"), self.daily_limit)
        self.cooldown = _spin(1, 240, tr(" min"))
        form.addRow(label(tr("Free time after a toll"), "Muted"), self.cooldown)
        self.timer = _spin(5, 180, tr(" s"))
        form.addRow(label(tr("Speed-bonus timer"), "Muted"), self.timer)
        self.skips = _spin(0, 50)
        form.addRow(label(tr("Skips per day"), "Muted"), self.skips)
        self.lock = QCheckBox(tr("Keep the site locked after Skip or “I don’t know”"))
        self.lock.setToolTip(tr("On: skipping, “I don’t know” or an empty answer gives no free time. The next question "
                                "comes at once, until you answer one correctly. The daily limit does not open the site "
                                "then; only Pause does."))
        form.addRow(label(tr("No answer"), "Muted"), self.lock)
        self.lock_wrong = _spin(0, 20)
        self.lock_wrong.setSpecialValueText(tr("never"))
        self.lock_wrong.setToolTip(tr("This many missed answers in a row (wrong, “I don’t know” or Skip, “Ask me now” "
                                      "questions too) lock the sites (YouTube, TikTok…) until you answer a question "
                                      "correctly. 0 = never."))
        form.addRow(label(tr("Lock after wrong answers in a row"), "Muted"), self.lock_wrong)
        self.difficulty = QComboBox()
        for mode in difficulty.MODES:
            self.difficulty.addItem(tr(difficulty.MODE_NAMES[mode]), mode)
        self.difficulty.setMinimumWidth(320)
        self.difficulty.setToolTip("\n".join(tr(difficulty.MODE_HINTS[mode]) for mode in difficulty.MODES))
        form.addRow(label(tr("Question difficulty"), "Muted"), self.difficulty)
        self.choice_ratio = _spin(0, 100, " %")
        form.addRow(label(tr("4-option tests among new questions"), "Muted"), self.choice_ratio)
        self.per_chunk = _spin(1, 30)
        form.addRow(label(tr("Questions per ~6000 characters"), "Muted"), self.per_chunk)
        self.regenerate_after = _spin(0, 500)
        self.regenerate_after.setSpecialValueText(tr("never"))
        self.regenerate_after.setToolTip(tr("When this many questions from a file are answered correctly (or all of them, "
                                            "if it has fewer), the file gets new questions. 0 = never."))
        form.addRow(label(tr("New questions after correct answers"), "Muted"), self.regenerate_after)
        main.body.addLayout(form)
        root.addWidget(main)

        # ---- optional paid Claude
        paid = Card(spacing=12, padding=24)
        paid.body.addWidget(label(tr("Optional: Claude (paid)"), display=True, size=17))
        paid.body.addWidget(label(tr("Only if you have a Claude API key or an access code for a Tollgate server. "
                                     "Leave empty to stay free."), "Muted", 13, wrap=True))
        form = _form()
        self.access_code = QLineEdit()
        self.access_code.setPlaceholderText("TG-XXXX-XXXX")
        check_code = _button(tr("Check code"))
        check_code.clicked.connect(self._check_code)
        row = QHBoxLayout()
        row.addWidget(self.access_code, 1)
        row.addWidget(check_code)
        form.addRow(label(tr("Access code"), "Muted"), row)
        self.code_status = label("", "Muted", 13, wrap=True)
        form.addRow(QLabel(""), self.code_status)
        self.server_url = QLineEdit()
        self.server_url.setPlaceholderText("https://…")
        form.addRow(label(tr("Tollgate server"), "Muted"), self.server_url)
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow(label(tr("Own Claude API key"), "Muted"), self.api_key)
        self.model = QLineEdit()
        form.addRow(label(tr("Claude model"), "Muted"), self.model)
        paid.body.addLayout(form)
        root.addWidget(paid)

        self.saved = label("", "Accent")
        save = _button(tr("Save settings"), primary=True)
        save.clicked.connect(self._save)
        bottom = QHBoxLayout()
        bottom.addWidget(self.saved)
        bottom.addStretch(1)
        bottom.addWidget(save)
        root.addLayout(bottom)
        root.addStretch(1)

    # ------------------------------------------------------------ actions

    def _show_message(self, target: QLabel | None, text: str) -> None:
        if target is None:              # end of a model download
            self.download.setEnabled(True)
            self.c.refresh()            # picks up the new model and regenerates built-in questions
        else:
            target.setText(text)

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Choose your study folder", self.folder.text())
        if path:
            self.folder.setText(path)

    def _in_background(self, target: QLabel, work) -> None:
        target.setText(tr("Checking…"))
        future = self.c.executor.submit(work)
        future.add_done_callback(lambda f: self._message.emit(
            target, f.result() if not f.exception() else f"✗ {f.exception()}"))

    def _check_local_ai(self) -> None:
        settings = replace(self.c.settings, local_model=self.local_model.text().strip(), ai_engine="ollama")
        self._in_background(self.ai_status, lambda: local_ai_message(settings))

    def _show_engine(self) -> None:
        """The status line for the chosen engine: our network needs no check; Ollama is asked in the background."""
        if self.engine.currentData() == "ollama":
            self._check_local_ai()
        else:
            self.ai_status.setText(tr("✓ Tollgate’s own neural network makes the questions: built in, works without "
                                      "Ollama. “Check” tells whether Ollama is ready, if you want to switch."))

    def _download_model(self) -> None:
        settings = replace(self.c.settings, local_model=self.local_model.text().strip())
        self.download.setEnabled(False)
        self.ai_status.setText(tr("Starting the download…"))

        def work() -> str:
            try:
                local_ai.pull(settings, lambda text: self._message.emit(self.ai_status, text))
                return local_ai_message(settings)
            except local_ai.LocalAIError as e:
                return tr("✗ {error}. Install Ollama for free from ollama.com, start it, then try again.", error=e)

        def done(future) -> None:
            self._message.emit(self.ai_status, future.result() if not future.exception() else f"✗ {future.exception()}")
            self._message.emit(None, "")   # re-enables the button on the UI thread

        self.c.executor.submit(work).add_done_callback(done)

    def _check_code(self) -> None:
        settings = replace(self.c.settings, access_code=self.access_code.text().strip(),
                           server_url=self.server_url.text().strip(), api_key="")
        if not settings.access_code or not settings.server_url:
            self.code_status.setText(tr("Enter the access code and the server address first."))
            return

        def work() -> str:
            try:
                left = llm.check_access(settings)
            except llm.LLMError as e:
                return f"✗ {e}"
            until = datetime.fromtimestamp(left["expires_at"]).strftime("%d.%m.%Y")
            return tr("✓ Code works · {files} file parts and {checks} answer checks left · until {until}", files=left["files"], checks=left["checks"], until=until)

        self._in_background(self.code_status, work)

    def load(self) -> None:
        s = self.c.settings
        self.language.setCurrentIndex(max(0, self.language.findData(s.ui_language or i18n.current())))
        self.engine.blockSignals(True)      # the status line is shown once, at the end
        self.engine.setCurrentIndex(max(0, self.engine.findData(s.ai_engine)))
        self.engine.blockSignals(False)
        self.ai_on_battery.setChecked(s.ai_on_battery)
        self.local_model.setText(s.local_model)
        self.folder.setText(s.study_folder)
        self.triggers.setText(", ".join(s.triggers))
        self.daily_limit.setValue(s.daily_limit)
        self.cooldown.setValue(s.cooldown_minutes)
        self.timer.setValue(s.timer_seconds)
        self.skips.setValue(s.skips_per_day)
        self.lock.setChecked(s.lock_until_answered)
        self.lock_wrong.setValue(s.lock_after_wrong)
        self.difficulty.setCurrentIndex(max(0, self.difficulty.findData(s.difficulty)))
        self.choice_ratio.setValue(round(s.choice_ratio * 100))
        self.per_chunk.setValue(s.questions_per_chunk)
        self.regenerate_after.setValue(s.regenerate_after_correct)
        self.access_code.setText(s.access_code)
        self.server_url.setText(s.server_url)
        self.api_key.setText(s.api_key)
        self.model.setText(s.model)
        self.saved.setText("")
        self._show_engine()

    def _save(self) -> None:
        self.c.update_settings(
            ui_language=self.language.currentData(),
            ai_engine=self.engine.currentData(),
            ai_on_battery=self.ai_on_battery.isChecked(),
            local_model=self.local_model.text().strip() or DEFAULT_LOCAL_MODEL,
            study_folder=self.folder.text().strip() or self.c.settings.study_folder,
            triggers=[t.strip() for t in self.triggers.text().split(",") if t.strip()],
            daily_limit=self.daily_limit.value(),
            cooldown_minutes=self.cooldown.value(),
            timer_seconds=self.timer.value(),
            skips_per_day=self.skips.value(),
            lock_until_answered=self.lock.isChecked(),
            lock_after_wrong=self.lock_wrong.value(),
            difficulty=self.difficulty.currentData(),
            choice_ratio=self.choice_ratio.value() / 100,
            questions_per_chunk=self.per_chunk.value(),
            regenerate_after_correct=self.regenerate_after.value(),
            access_code=self.access_code.text().strip().upper(),
            server_url=self.server_url.text().strip(),
            api_key=self.api_key.text().strip(),
            model=self.model.text().strip() or "claude-opus-5-5",
        )
        self.saved.setText(tr("Saved"))
