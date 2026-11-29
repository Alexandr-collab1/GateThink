"""Dark game-style theme (variant B from the design canvas)."""

from __future__ import annotations

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication, QWidget

BG = "#0E1116"
SURFACE = "#171B23"
SURFACE_2 = "#1C212B"
BORDER = "#2A303C"
BORDER_HOVER = "#3A4150"
TRACK = "#232836"
TEXT = "#F2F4F8"
MUTED = "#A3ACBD"
DIM = "#6B7385"
ACCENT = "#C8F65D"        # lime: correct, progress, primary actions
ACCENT_TEXT = "#0E1116"
WARN = "#FFB36B"          # orange: wrong answers, streaks, boss
HEAT = ["#1C212B", "#33441F", "#557A26", "#8FBF3C", "#C8F65D"]

DISPLAY_FAMILIES = ["Space Grotesk", "Inter", "Ubuntu", "Noto Sans", "DejaVu Sans", "Segoe UI", "Arial"]
BODY_FAMILIES = ["Inter", "Ubuntu", "Noto Sans", "Segoe UI", "DejaVu Sans", "Arial"]


def _first_available(candidates: list[str]) -> str:
    installed = set(QFontDatabase.families())
    for name in candidates:
        if name in installed:
            return name
    return QApplication.font().family()


def display_font(size: int, weight: QFont.Weight = QFont.Weight.Bold) -> QFont:
    font = QFont(_first_available(DISPLAY_FAMILIES))
    font.setPixelSize(size)
    font.setWeight(weight)
    return font


def repolish(widget: QWidget) -> None:
    """Re-apply the stylesheet after changing a dynamic property used in a selector."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


STYLESHEET = f"""
QWidget {{ background: {BG}; color: {TEXT}; }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px; }}

QFrame#Card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 16px; }}
QFrame#Card QLabel, QFrame#Card QWidget#Transparent {{ background: transparent; }}
QWidget#Transparent {{ background: transparent; }}
QFrame#Card QCheckBox {{ background: transparent; }}
QFrame#TopBar, QFrame#BottomBar {{ background: {BG}; border: none; }}
QFrame#Divider {{ background: {BORDER}; max-height: 1px; min-height: 1px; border: none; }}

QLabel {{ background: transparent; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel#Dim {{ color: {DIM}; }}
QLabel#Accent {{ color: {ACCENT}; font-weight: 600; }}
QLabel#Warn {{ color: {WARN}; font-weight: 600; }}
QLabel#Eyebrow {{ color: {WARN}; font-size: 12px; font-weight: 700; letter-spacing: 1px; }}
QLabel#TollBadge {{ background: {ACCENT}; color: {ACCENT_TEXT}; border-radius: 6px; padding: 4px 10px;
                    font-weight: 800; font-size: 13px; letter-spacing: 2px; }}
QLabel#KindBadge {{ background: {SURFACE_2}; color: {MUTED}; border: 1px solid {BORDER}; border-radius: 6px;
                    padding: 3px 8px; font-size: 12px; font-weight: 600; }}
QLabel#Badge {{ background: {TRACK}; color: {TEXT}; border-radius: 8px; font-weight: 700; font-size: 15px; }}
QLabel#Badge[state="correct"] {{ background: {ACCENT}; color: {ACCENT_TEXT}; }}
QLabel#Badge[state="wrong"] {{ background: {WARN}; color: {ACCENT_TEXT}; }}
QLabel#Chip {{ background: {SURFACE_2}; color: {MUTED}; border: 1px solid {BORDER}; border-radius: 12px; padding: 4px 10px; font-size: 12px; }}

QPushButton {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; border-radius: 10px;
               padding: 10px 16px; font-weight: 500; }}
QPushButton:hover {{ border-color: {BORDER_HOVER}; }}
QPushButton:focus {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: {DIM}; }}
QPushButton#Primary {{ background: {ACCENT}; color: {ACCENT_TEXT}; border: none; font-weight: 700; }}
QPushButton#Primary:hover {{ background: #D6FF7A; }}
QPushButton#Primary:disabled {{ background: #4A5A2A; color: #1C212B; }}
QPushButton#Ghost {{ background: transparent; color: {MUTED}; border: 1px solid {BORDER}; }}
QPushButton#Ghost:hover {{ color: {TEXT}; }}
QPushButton#Nav {{ background: transparent; color: {MUTED}; border: none; padding: 9px 14px; font-weight: 600; }}
QPushButton#Nav:checked {{ background: {SURFACE_2}; color: {TEXT}; }}
QPushButton#Nav:hover {{ color: {TEXT}; }}

QPushButton#Option {{ background: {SURFACE}; border: 2px solid {BORDER}; border-radius: 14px; padding: 0; text-align: left; }}
QPushButton#Option:hover {{ border-color: {BORDER_HOVER}; }}
QPushButton#Option:focus {{ border-color: {MUTED}; }}
QPushButton#Option[state="correct"] {{ border-color: {ACCENT}; background: #1F2A17; }}
QPushButton#Option[state="wrong"] {{ border-color: {WARN}; background: #2B2119; }}
QPushButton#Option[state="dim"] {{ border-color: {SURFACE_2}; }}
QLabel#OptionText {{ font-size: 17px; }}
QLabel#OptionText[state="dim"] {{ color: {DIM}; }}

QLineEdit, QSpinBox, QComboBox {{ background: {SURFACE}; color: {TEXT}; border: 1px solid {BORDER}; border-radius: 10px;
               padding: 8px 12px; selection-background-color: {ACCENT}; selection-color: {ACCENT_TEXT}; }}
QLineEdit:focus, QSpinBox:focus {{ border-color: {ACCENT}; }}
QLineEdit#AnswerInput {{ border: 2px solid {BORDER}; border-radius: 14px; padding: 14px 18px; font-size: 20px; }}
QLineEdit#AnswerInput:focus {{ border-color: {ACCENT}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 18px; border: none; background: transparent; }}

QProgressBar {{ background: {TRACK}; border: none; border-radius: 4px; max-height: 8px; min-height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QProgressBar#Warn::chunk {{ background: {WARN}; }}
QProgressBar#Thin {{ max-height: 6px; min-height: 6px; border-radius: 3px; }}

QScrollArea {{ border: none; background: {BG}; }}
QScrollBar:vertical {{ background: {BG}; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}

QTableWidget {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; gridline-color: {BORDER};
               selection-background-color: {SURFACE_2}; selection-color: {TEXT}; }}
QHeaderView::section {{ background: {SURFACE}; color: {MUTED}; border: none; border-bottom: 1px solid {BORDER}; padding: 8px; font-weight: 600; }}
QTableWidget::item {{ padding: 6px; }}

QMenu {{ background: {SURFACE}; border: 1px solid {BORDER}; padding: 6px; }}
QMenu::item {{ padding: 8px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {SURFACE_2}; }}
"""


def apply(app: QApplication) -> None:
    font = QFont(_first_available(BODY_FAMILIES))
    font.setPixelSize(14)
    app.setFont(font)
    app.setStyleSheet(STYLESHEET)
