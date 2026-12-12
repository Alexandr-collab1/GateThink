"""Reusable widgets: panels, labels, keys, progress bars, the timer ticks, the activity heatmap."""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from ..i18n import tr
from . import theme


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None, spacing: int = 12, padding: int = 20):
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding - 2, padding, padding)
        self.body.setSpacing(spacing)


def label(text: str = "", name: str | None = None, size: int | None = None, bold: bool = False,
          display: bool = False, wrap: bool = False, caps: bool = False) -> QLabel:
    """caps: small capitals with a little letter spacing, like the printed labels on a device."""
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    if display:
        lab.setFont(theme.display_font(size or 20, QFont.Weight.Bold if bold else QFont.Weight.DemiBold))
    elif size or bold or caps:
        font = lab.font()
        if size:
            font.setPixelSize(size)
        if bold:
            font.setWeight(QFont.Weight.DemiBold)
        lab.setFont(font)
    if caps:
        font = lab.font()
        font.setCapitalization(QFont.Capitalization.AllUppercase)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.8)
        lab.setFont(font)
    lab.setWordWrap(wrap)
    return lab


class Screen(QFrame):
    """The dark display: numbers that matter (XP, level, timer) sit here."""

    def __init__(self, parent: QWidget | None = None, padding: int = 18, spacing: int = 24):
        super().__init__(parent)
        self.setObjectName("Screen")
        self.body = QHBoxLayout(self)
        self.body.setContentsMargins(padding, padding - 4, padding, padding - 4)
        self.body.setSpacing(spacing)


class KeyButton(QPushButton):
    """A button drawn like a hardware key: a small printed hint above the action ("ENTER", "−7 XP")."""

    def __init__(self, text: str, hint: str = "", name: str | None = None, width: int = 150, height: int = 84):
        super().__init__()
        if name:
            self.setObjectName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(width, height)
        self.setAccessibleName(f"{text} ({hint})" if hint else text)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(0)
        self.hint = label(hint, "KeyHint", caps=True)
        self.label = label(text, size=15, bold=True)
        layout.addWidget(self.hint)
        layout.addStretch(1)
        layout.addWidget(self.label)

    def set_text(self, text: str, hint: str | None = None) -> None:
        self.label.setText(text)
        if hint is not None:
            self.hint.setText(hint)


class TickBar(QWidget):
    """A row of short ticks, like the level meter of a synthesizer; value 0–1000 as in QProgressBar."""

    def __init__(self, ticks: int = 30, parent: QWidget | None = None):
        super().__init__(parent)
        self.ticks = ticks
        self._value = 1000
        self.setFixedHeight(10)
        self.setMinimumWidth(ticks * 6)

    def setValue(self, value: int) -> None:
        self._value = max(0, min(1000, value))
        self.update()

    def value(self) -> int:
        return self._value

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setPen(Qt.PenStyle.NoPen)
        gap = 3.0
        width = (self.width() - gap * (self.ticks - 1)) / self.ticks
        lit = round(self.ticks * self._value / 1000)
        for i in range(self.ticks):
            p.setBrush(QColor(theme.TEXT if i < lit else theme.TRACK))
            p.drawRect(QRectF(i * (width + gap), 0, width, self.height()))
        p.end()


def icon_label(pixmap: QPixmap) -> QLabel:
    lab = QLabel()
    lab.setPixmap(pixmap)
    lab.setFixedSize(pixmap.size())
    return lab


def progress(value: float, warn: bool = False, thin: bool = False) -> QProgressBar:
    bar = QProgressBar()
    bar.setRange(0, 1000)
    bar.setValue(int(max(0.0, min(1.0, value)) * 1000))
    bar.setTextVisible(False)
    if warn:
        bar.setObjectName("Warn")
    elif thin:
        bar.setObjectName("Thin")
    return bar


def row(*widgets: QWidget, spacing: int = 10, stretch_at: int | None = None) -> QWidget:
    holder = QWidget()
    holder.setObjectName("Transparent")
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    for i, w in enumerate(widgets):
        if i == stretch_at:
            layout.addStretch(1)
        layout.addWidget(w)
    if stretch_at is not None and stretch_at >= len(widgets):
        layout.addStretch(1)
    return holder


class Heatmap(QWidget):
    """Answers per day for the last N weeks, one column per week, today in the last cell."""

    CELL = 16
    GAP = 5

    def __init__(self, weeks: int = 12, parent: QWidget | None = None):
        super().__init__(parent)
        self.weeks = weeks
        self.counts: dict[str, int] = {}
        self.setMinimumSize(self.sizeHint())

    def sizeHint(self) -> QSize:
        step = self.CELL + self.GAP
        return QSize(self.weeks * step - self.GAP, 7 * step - self.GAP)

    def set_counts(self, counts: dict[str, int]) -> None:
        self.counts = counts
        self.update()

    @staticmethod
    def _level(n: int) -> int:
        if n <= 0:
            return 0
        if n <= 2:
            return 1
        if n <= 5:
            return 2
        if n <= 9:
            return 3
        return 4

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setPen(Qt.PenStyle.NoPen)
        total = self.weeks * 7
        start = date.today() - timedelta(days=total - 1)
        step = self.CELL + self.GAP
        for i in range(total):
            day = (start + timedelta(days=i)).isoformat()
            p.setBrush(QColor(theme.HEAT[self._level(self.counts.get(day, 0))]))
            x, y = (i // 7) * step, (i % 7) * step
            p.drawRect(QRectF(x, y, self.CELL, self.CELL))
        p.end()


def heat_legend() -> QWidget:
    holder = QWidget()
    holder.setObjectName("Transparent")
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    layout.addWidget(label(tr("Less"), "Muted", 12))
    for color in theme.HEAT:
        swatch = QLabel()
        swatch.setFixedSize(12, 12)
        swatch.setStyleSheet(f"background: {color};")
        layout.addWidget(swatch)
    layout.addWidget(label(tr("More"), "Muted", 12))
    layout.addStretch(1)
    return holder


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout():
            clear_layout(item.layout())
