"""Small line icons drawn with QPainter, so the app ships without image files."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from . import theme


def _canvas(size: int) -> tuple[QPixmap, QPainter]:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 24.0, size / 24.0)   # draw on a 24x24 grid
    return pixmap, painter


def _pen(color: str, width: float = 2.0) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def gate(color: str = theme.ACCENT, size: int = 22) -> QPixmap:
    pixmap, p = _canvas(size)
    p.setPen(_pen(color))
    for x1, y1, x2, y2 in [(4, 21, 4, 4), (20, 21, 20, 4), (4, 9, 20, 9), (4, 14, 20, 14), (10, 9, 10, 14), (14, 9, 14, 14)]:
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    p.end()
    return pixmap


def lock(color: str = theme.MUTED, size: int = 18) -> QPixmap:
    pixmap, p = _canvas(size)
    p.setPen(_pen(color))
    p.drawRoundedRect(QRectF(5, 11, 14, 10), 2, 2)
    path = QPainterPath(QPointF(8, 11))
    path.lineTo(8, 7)
    path.arcTo(QRectF(8, 3, 8, 8), 180, -180)
    path.lineTo(16, 11)
    p.drawPath(path)
    p.end()
    return pixmap


def flame(color: str = theme.WARN, size: int = 18) -> QPixmap:
    pixmap, p = _canvas(size)
    p.setPen(_pen(color))
    path = QPainterPath(QPointF(12, 3))
    path.cubicTo(13, 6.5, 17, 8.5, 17, 13)
    path.arcTo(QRectF(7, 8, 10, 10), 0, -180)
    path.cubicTo(7, 10.8, 8, 9.4, 9, 8.4)
    path.cubicTo(9.2, 10, 10, 11, 11, 11.5)
    path.cubicTo(11, 9, 11, 6, 12, 3)
    p.drawPath(path)
    p.end()
    return pixmap


def check(color: str = theme.ACCENT_TEXT, size: int = 16) -> QPixmap:
    pixmap, p = _canvas(size)
    p.setPen(_pen(color, 3.0))
    path = QPainterPath(QPointF(5, 12.5))
    path.lineTo(10, 17.5)
    path.lineTo(19, 7)
    p.drawPath(path)
    p.end()
    return pixmap


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.ACCENT))
        p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.22, size * 0.22)
        p.scale(size / 24.0, size / 24.0)
        p.setPen(_pen(theme.ACCENT_TEXT, 2.4))
        for x1, y1, x2, y2 in [(6, 19, 6, 5), (18, 19, 18, 5), (6, 9.5, 18, 9.5), (6, 14, 18, 14)]:
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
        p.end()
        icon.addPixmap(pixmap)
    return icon
