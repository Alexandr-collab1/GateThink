"""Reusable widgets: cards, labels, progress bars, the activity heatmap."""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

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
          display: bool = False, wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    if display:
        lab.setFont(theme.display_font(size or 20, QFont.Weight.Bold if bold else QFont.Weight.DemiBold))
    elif size or bold:
        font = lab.font()
        if size:
            font.setPixelSize(size)
        if bold:
            font.setWeight(QFont.Weight.DemiBold)
        lab.setFont(font)
    lab.setWordWrap(wrap)
    return lab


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
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        total = self.weeks * 7
        start = date.today() - timedelta(days=total - 1)
        step = self.CELL + self.GAP
        for i in range(total):
            day = (start + timedelta(days=i)).isoformat()
            p.setBrush(QColor(theme.HEAT[self._level(self.counts.get(day, 0))]))
            x, y = (i // 7) * step, (i % 7) * step
            p.drawRoundedRect(QRectF(x, y, self.CELL, self.CELL), 4, 4)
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
        swatch.setStyleSheet(f"background: {color}; border-radius: 3px;")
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
