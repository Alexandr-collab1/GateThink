"""Settings: free local AI first, then tolls, then the optional paid Claude options."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

from .. import llm, local_ai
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
    return box


def local_ai_message(settings) -> str:
    s = local_ai.status(settings, fresh=True)
    model = settings.local_model.strip()
    if not s["running"]:
        return ("✗ Ollama is not running. Install it for free from ollama.com (or start it), then run:\n"
                f"ollama pull {model}")
    if not s["model_ready"]:
        return f"✗ Ollama is running, but the model is not downloaded yet. Run:\nollama pull {model}"
    return f"✓ Local AI is ready ({model}). Questions are made on this computer, for free."


class SettingsPage(QWidget):
    _message = Signal(object, str)   # target label, text — delivered from worker threads

    def __init__(self, controller: "Controller"):
        super().__init__()
        self.c = controller
        self._message.connect(self._show_message)
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 8, 32, 32)
        root.setSpacing(14)
        root.addWidget(label("Settings", display=True, size=22))

        # ---- free local AI
        ai = Card(spacing=12, padding=24)
        ai.body.addWidget(label("Free AI questions (Ollama)", display=True, size=17))
        ai.body.addWidget(label("Ollama runs a small AI model on your own computer: no account, no payment, and your "
                                "files never leave the computer. Without it Tollgate still works, with simpler "
                                "questions made from the definitions in your files.", "Muted", 13, wrap=True))
        form = _form()
        self.use_local = QCheckBox("Use local AI when it is available")
        form.addRow(label("Local AI", "Muted"), self.use_local)
        self.local_model = QLineEdit()
        check_ai = _button("Check")
        check_ai.clicked.connect(self._check_local_ai)
        self.download = _button("Download model")
        self.download.clicked.connect(self._download_model)
        row = QHBoxLayout()
        row.addWidget(self.local_model, 1)
        row.addWidget(check_ai)
        row.addWidget(self.download)
        form.addRow(label("Model", "Muted"), row)
        self.ai_status = label("", "Muted", 13, wrap=True)
        self.ai_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addRow(QLabel(""), self.ai_status)
        ai.body.addLayout(form)
        root.addWidget(ai)

        # ---- study and tolls
        main = Card(spacing=12, padding=24)
        form = _form()
        self.folder = QLineEdit()
        browse = _button("Browse")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.folder, 1)
        row.addWidget(browse)
        form.addRow(label("Study folder", "Muted"), row)
        self.triggers = QLineEdit()
        self.triggers.setToolTip("Words in a window title that start a toll, separated by commas")
        form.addRow(label("Tolls appear on", "Muted"), self.triggers)
        self.daily_limit = _spin(1, 200)
        form.addRow(label("Tolls per day, at most", "Muted"), self.daily_limit)
        self.cooldown = _spin(1, 240, " min")
        form.addRow(label("Free time after a toll", "Muted"), self.cooldown)
        self.timer = _spin(5, 180, " s")
        form.addRow(label("Speed-bonus timer", "Muted"), self.timer)
        self.skips = _spin(0, 50)
        form.addRow(label("Skips per day", "Muted"), self.skips)
        self.choice_ratio = _spin(0, 100, " %")
        form.addRow(label("4-option tests among new questions", "Muted"), self.choice_ratio)
        self.per_chunk = _spin(1, 30)
        form.addRow(label("Questions per ~6000 characters", "Muted"), self.per_chunk)
        main.body.addLayout(form)
        root.addWidget(main)

        # ---- optional paid Claude
        paid = Card(spacing=12, padding=24)
        paid.body.addWidget(label("Optional: Claude (paid)", display=True, size=17))
        paid.body.addWidget(label("Only if you have a Claude API key or an access code for a Tollgate server. "
                                  "Leave empty to stay free.", "Muted", 13, wrap=True))
        form = _form()
        self.access_code = QLineEdit()
        self.access_code.setPlaceholderText("TG-XXXX-XXXX")
        check_code = _button("Check code")
        check_code.clicked.connect(self._check_code)
        row = QHBoxLayout()
        row.addWidget(self.access_code, 1)
        row.addWidget(check_code)
        form.addRow(label("Access code", "Muted"), row)
        self.code_status = label("", "Muted", 13, wrap=True)
        form.addRow(QLabel(""), self.code_status)
        self.server_url = QLineEdit()
        self.server_url.setPlaceholderText("https://…")
        form.addRow(label("Tollgate server", "Muted"), self.server_url)
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow(label("Own Claude API key", "Muted"), self.api_key)
        self.model = QLineEdit()
        form.addRow(label("Claude model", "Muted"), self.model)
        paid.body.addLayout(form)
        root.addWidget(paid)

        self.saved = label("", "Accent")
        save = _button("Save settings", primary=True)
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
        target.setText("Checking…")
        future = self.c.executor.submit(work)
        future.add_done_callback(lambda f: self._message.emit(
            target, f.result() if not f.exception() else f"✗ {f.exception()}"))

    def _check_local_ai(self) -> None:
        settings = replace(self.c.settings, local_model=self.local_model.text().strip(),
                           use_local_ai=self.use_local.isChecked())
        self._in_background(self.ai_status, lambda: local_ai_message(settings))

    def _download_model(self) -> None:
        settings = replace(self.c.settings, local_model=self.local_model.text().strip())
        self.download.setEnabled(False)
        self.ai_status.setText("Starting the download…")

        def work() -> str:
            try:
                local_ai.pull(settings, lambda text: self._message.emit(self.ai_status, text))
                return local_ai_message(settings)
            except local_ai.LocalAIError as e:
                return f"✗ {e}. Install Ollama for free from ollama.com, start it, then try again."

        def done(future) -> None:
            self._message.emit(self.ai_status, future.result() if not future.exception() else f"✗ {future.exception()}")
            self._message.emit(None, "")   # re-enables the button on the UI thread

        self.c.executor.submit(work).add_done_callback(done)

    def _check_code(self) -> None:
        settings = replace(self.c.settings, access_code=self.access_code.text().strip(),
                           server_url=self.server_url.text().strip(), api_key="")
        if not settings.access_code or not settings.server_url:
            self.code_status.setText("Enter the access code and the server address first.")
            return

        def work() -> str:
            try:
                left = llm.check_access(settings)
            except llm.LLMError as e:
                return f"✗ {e}"
            until = datetime.fromtimestamp(left["expires_at"]).strftime("%d.%m.%Y")
            return f"✓ Code works · {left['files']} file parts and {left['checks']} answer checks left · until {until}"

        self._in_background(self.code_status, work)

    def load(self) -> None:
        s = self.c.settings
        self.use_local.setChecked(s.use_local_ai)
        self.local_model.setText(s.local_model)
        self.folder.setText(s.study_folder)
        self.triggers.setText(", ".join(s.triggers))
        self.daily_limit.setValue(s.daily_limit)
        self.cooldown.setValue(s.cooldown_minutes)
        self.timer.setValue(s.timer_seconds)
        self.skips.setValue(s.skips_per_day)
        self.choice_ratio.setValue(round(s.choice_ratio * 100))
        self.per_chunk.setValue(s.questions_per_chunk)
        self.access_code.setText(s.access_code)
        self.server_url.setText(s.server_url)
        self.api_key.setText(s.api_key)
        self.model.setText(s.model)
        self.saved.setText("")
        self._check_local_ai()

    def _save(self) -> None:
        self.c.update_settings(
            use_local_ai=self.use_local.isChecked(),
            local_model=self.local_model.text().strip() or "qwen3.5:2b-q4_K_M",
            study_folder=self.folder.text().strip() or self.c.settings.study_folder,
            triggers=[t.strip() for t in self.triggers.text().split(",") if t.strip()],
            daily_limit=self.daily_limit.value(),
            cooldown_minutes=self.cooldown.value(),
            timer_seconds=self.timer.value(),
            skips_per_day=self.skips.value(),
            choice_ratio=self.choice_ratio.value() / 100,
            questions_per_chunk=self.per_chunk.value(),
            access_code=self.access_code.text().strip().upper(),
            server_url=self.server_url.text().strip(),
            api_key=self.api_key.text().strip(),
            model=self.model.text().strip() or "claude-opus-5-5",
        )
        self.saved.setText("Saved")
