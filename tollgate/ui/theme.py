"""Light "device" theme: a grey case, keys with a hard lower edge, a dark display for numbers.

After Teenage Engineering's synthesizers and Braun calculators (variant C on the design canvas):
monospaced type, one orange key for the main action, blue for a correct answer.
"""

from __future__ import annotations

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication, QWidget

BG = "#DCDCD7"            # the case
CARD = "#E8E8E4"          # a panel on the case
SURFACE = "#F6F6F3"       # key faces, fields
SURFACE_2 = "#D2D2CC"     # pressed / selected rows
BORDER = "#BDBDB7"
BORDER_HOVER = "#77776F"
KEY_EDGE = "#A9A9A3"      # the lower edge that makes a button look like a key
TRACK = "#CFCFCB"
TEXT = "#111111"
MUTED = "#3A3A36"
DIM = "#5E5E58"
ACCENT = "#FF5A1F"        # orange: the main key, progress on the display
ACCENT_HOVER = "#FF7140"
ACCENT_EDGE = "#B23A00"
ACCENT_TEXT = "#111111"
GOOD = "#1F55B8"          # blue: a correct answer
GOOD_EDGE = "#123A80"
WARN = "#A8320C"          # rust: a wrong answer, warnings
WARN_EDGE = "#6E1F06"
SCREEN = "#161616"        # the dark display
SCREEN_TEXT = "#EDEDE8"
SCREEN_DIM = "#A9A9A3"
SCREEN_ACCENT = "#FF7A3D"
HEAT = ["#CFCFCB", "#A9A9A3", "#77776F", "#3A3A36", "#111111"]

MONO_FAMILIES = ["Ubuntu Sans Mono", "Ubuntu Mono", "JetBrains Mono", "Cascadia Mono", "Consolas", "Menlo",
                 "DejaVu Sans Mono", "Liberation Mono", "Courier New"]
DISPLAY_FAMILIES = MONO_FAMILIES
BODY_FAMILIES = MONO_FAMILIES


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
QToolTip {{ background: {SCREEN}; color: {SCREEN_TEXT}; border: none; padding: 6px 8px; }}

QFrame#Card {{ background: {CARD}; border: none; border-radius: 8px; }}
QFrame#Card QLabel, QFrame#Card QWidget#Transparent, QFrame#Card QCheckBox {{ background: transparent; }}
QWidget#Transparent {{ background: transparent; }}
QFrame#Result {{ background: {SURFACE}; border: 2px solid {TEXT}; border-radius: 8px; }}
QFrame#Result QLabel {{ background: transparent; }}
QFrame#Divider {{ background: {BORDER}; max-height: 1px; min-height: 1px; border: none; }}

QFrame#Screen {{ background: {SCREEN}; border: none; border-radius: 6px; }}
QFrame#Screen QLabel, QFrame#Screen QWidget#Transparent {{ background: transparent; color: {SCREEN_TEXT}; }}
QFrame#Screen QLabel#ScreenDim {{ color: {SCREEN_DIM}; }}
QFrame#Screen QLabel#ScreenAccent {{ color: {SCREEN_ACCENT}; }}

QLabel {{ background: transparent; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel#Dim {{ color: {DIM}; }}
QLabel#Accent {{ color: {TEXT}; font-weight: 700; }}
QLabel#Good {{ color: {GOOD}; font-weight: 700; }}
QLabel#Warn {{ color: {WARN}; font-weight: 700; }}
QLabel#Eyebrow {{ color: {MUTED}; font-size: 12px; font-weight: 700; }}
QLabel#KindBadge {{ color: {MUTED}; border: 1px solid {DIM}; border-radius: 3px; padding: 3px 8px;
                    font-size: 12px; font-weight: 700; }}
QLabel#LevelBadge {{ background: {TEXT}; color: {CARD}; border-radius: 3px; padding: 4px 8px;
                     font-size: 12px; font-weight: 700; }}
QLabel#LevelBadge[level="3"] {{ background: {ACCENT}; color: {ACCENT_TEXT}; }}
QLabel#Chip {{ background: {CARD}; color: {MUTED}; border: 1px solid {BORDER}; border-radius: 3px; padding: 5px 10px; font-size: 12px; }}

QPushButton {{ background: {SURFACE}; color: {TEXT}; border: none; border-bottom: 3px solid {KEY_EDGE}; border-radius: 6px;
               padding: 9px 16px; font-weight: 500; }}
QPushButton:hover {{ background: #FFFFFF; }}
QPushButton:pressed, QPushButton:checked {{ border-bottom-width: 1px; margin-top: 2px; }}
QPushButton:focus {{ border-bottom-color: {TEXT}; }}
QPushButton:disabled {{ color: {DIM}; background: {CARD}; border-bottom-color: {BORDER}; }}
QPushButton#Primary {{ background: {ACCENT}; color: {ACCENT_TEXT}; border-bottom-color: {ACCENT_EDGE}; font-weight: 700; }}
QPushButton#Primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#Primary:focus {{ border-bottom-color: {TEXT}; }}
QPushButton#Primary:disabled {{ background: #E9B8A3; color: {MUTED}; border-bottom-color: #C99580; }}
QPushButton#Dark {{ background: {MUTED}; color: {SURFACE}; border-bottom-color: {SCREEN}; font-weight: 700; }}
QPushButton#Dark:hover {{ background: #4A4A45; }}
QPushButton#Dark:disabled {{ background: {TRACK}; color: {DIM}; border-bottom-color: {BORDER}; }}
QPushButton#Ghost {{ font-weight: 500; }}
QPushButton#Segment {{ padding: 9px 16px; font-weight: 700; }}
QPushButton#Segment:checked {{ background: {ACCENT}; color: {ACCENT_TEXT}; border-bottom-color: {ACCENT_EDGE}; }}
QPushButton#Nav {{ background: transparent; color: {TEXT}; border: 1px solid {BORDER_HOVER}; border-radius: 4px;
                   padding: 8px 14px; font-weight: 700; margin-top: 0; }}
QPushButton#Nav:hover {{ background: {CARD}; }}
QPushButton#Nav:checked {{ background: {TEXT}; color: {CARD}; border-color: {TEXT}; }}

QPushButton QLabel {{ background: transparent; color: {TEXT}; }}
QPushButton QLabel#KeyHint {{ color: {MUTED}; font-size: 11px; font-weight: 700; }}
QPushButton QLabel:disabled {{ color: {DIM}; }}
QPushButton#Dark QLabel {{ color: {SURFACE}; }}
QPushButton#Dark QLabel#KeyHint {{ color: {TRACK}; }}
QPushButton#Dark QLabel:disabled {{ color: {DIM}; }}
QPushButton#Primary QLabel#KeyHint {{ color: {TEXT}; }}

QPushButton#Option {{ background: {SURFACE}; border-radius: 8px; padding: 0; text-align: left; }}
QPushButton#Option:focus {{ border: 2px solid {TEXT}; border-bottom: 3px solid {TEXT}; }}
QPushButton#Option[state="correct"] {{ background: {GOOD}; border-bottom-color: {GOOD_EDGE}; }}
QPushButton#Option[state="wrong"] {{ background: {WARN}; border-bottom-color: {WARN_EDGE}; }}
QPushButton#Option[state="dim"] {{ background: {CARD}; border-bottom-color: {BORDER}; }}
QLabel#OptionText {{ font-size: 18px; }}
QLabel#OptionText[state="correct"], QLabel#OptionText[state="wrong"],
QLabel#KeyHint[state="correct"], QLabel#KeyHint[state="wrong"] {{ color: #FFFFFF; }}
QLabel#OptionText[state="dim"], QLabel#KeyHint[state="dim"] {{ color: {DIM}; }}

QLineEdit, QSpinBox, QComboBox {{ background: {SURFACE}; color: {TEXT}; border: 1px solid {BORDER_HOVER}; border-radius: 4px;
               padding: 7px 10px; selection-background-color: {ACCENT}; selection-color: {ACCENT_TEXT}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border: 2px solid {TEXT}; padding: 6px 9px; }}
QLineEdit#AnswerInput {{ border: 2px solid {TEXT}; border-radius: 6px; padding: 14px 18px; font-size: 24px; }}
QLineEdit#AnswerInput:focus {{ border-color: {ACCENT_EDGE}; padding: 14px 18px; }}
QLineEdit:disabled {{ color: {DIM}; background: {CARD}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator, QTableWidget::indicator {{ width: 16px; height: 16px; border: 1px solid {MUTED}; border-radius: 2px;
                                                background: {SURFACE}; }}
QCheckBox::indicator:checked, QTableWidget::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT_EDGE}; }}
QComboBox QAbstractItemView {{ background: {SURFACE}; selection-background-color: {ACCENT}; selection-color: {ACCENT_TEXT}; }}

QProgressBar {{ background: {TRACK}; border: none; border-radius: 0; max-height: 8px; min-height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {TEXT}; }}
QProgressBar#Warn::chunk {{ background: {WARN}; }}
QProgressBar#Thin {{ max-height: 6px; min-height: 6px; }}
QFrame#Screen QProgressBar {{ background: #3A3A36; }}
QFrame#Screen QProgressBar::chunk {{ background: {SCREEN_ACCENT}; }}

QScrollArea {{ border: none; background: {BG}; }}
QScrollBar:vertical {{ background: {BG}; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {KEY_EDGE}; border-radius: 0; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}

QTableWidget {{ background: {CARD}; border: none; border-radius: 8px; gridline-color: {BORDER};
               selection-background-color: {SURFACE_2}; selection-color: {TEXT}; }}
QHeaderView::section {{ background: {CARD}; color: {MUTED}; border: none; border-bottom: 1px solid {BORDER_HOVER}; padding: 8px;
                        font-weight: 700; }}
QTableWidget::item {{ padding: 6px; border-bottom: 1px dashed {BORDER}; }}

QMenu {{ background: {SURFACE}; border: 1px solid {BORDER_HOVER}; padding: 4px; }}
QMenu::item {{ padding: 8px 18px; border-radius: 3px; }}
QMenu::item:selected {{ background: {ACCENT}; color: {ACCENT_TEXT}; }}
"""


def _images() -> str:
    """Style sheets take images only from files: the tick of a checked box, drawn once per start."""
    from ..config import app_dir
    from . import icons
    tick = app_dir() / "check.png"
    icons.check(size=32).save(str(tick))
    return f'QCheckBox::indicator:checked, QTableWidget::indicator:checked {{ image: url("{tick.as_posix()}"); }}\n'


def apply(app: QApplication) -> None:
    font = QFont(_first_available(BODY_FAMILIES))
    font.setPixelSize(14)
    app.setFont(font)
    try:
        images = _images()
    except OSError:
        images = ""               # no tick; the box is still filled
    app.setStyleSheet(STYLESHEET + images)
