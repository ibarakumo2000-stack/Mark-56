"""Shared visual language for the Mark 56 command centre.

The palette stays in gui.theme so live accent changes repaint the whole app.
This module centralises typography, component helpers and the application-wide
Qt stylesheet; individual panels may still add their specialised HUD styling.
"""
from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import QColor, QFont, QPolygonF

from gui.theme import C, _mono, _sans


DISPLAY_FAMILIES = [
    "Bahnschrift", "Segoe UI", "SF Pro Display", "Helvetica Neue",
    "Inter", "Roboto", "Ubuntu", "Noto Sans", "DejaVu Sans",
]
MONO_FAMILIES = [
    "Cascadia Mono", "JetBrains Mono", "SF Mono", "Menlo",
    "Consolas", "DejaVu Sans Mono", "Liberation Mono", "Courier New",
]


def hud_font(size: float, weight=QFont.Weight.Medium, italic: bool = False) -> QFont:
    font = QFont(_sans())
    font.setPointSizeF(max(6.0, float(size)))
    font.setWeight(weight)
    font.setItalic(bool(italic))
    return font


def mono_font(size: float, weight=QFont.Weight.Normal) -> QFont:
    font = QFont(_mono())
    font.setPointSizeF(max(6.0, float(size)))
    font.setWeight(weight)
    return font


def px_font(px: float, weight=QFont.Weight.Normal, mono: bool = False,
            spacing: float = 0.0) -> QFont:
    font = QFont(_mono() if mono else _sans())
    font.setPixelSize(max(1, int(px)))
    font.setWeight(weight)
    if spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, float(spacing))
    return font


def blend(col, amount: float, base=None) -> QColor:
    foreground = QColor(col)
    background = QColor(base if base is not None else C.BG)
    k = max(0.0, min(1.0, float(amount)))
    return QColor(
        int(background.red() + (foreground.red() - background.red()) * k),
        int(background.green() + (foreground.green() - background.green()) * k),
        int(background.blue() + (foreground.blue() - background.blue()) * k),
    )


def with_alpha(col, alpha: float) -> QColor:
    result = QColor(col)
    result.setAlphaF(max(0.0, min(1.0, float(alpha))))
    return result


def chamfer(rect: QRectF, cut: float, corners=("tl", "br")) -> QPolygonF:
    r = QRectF(rect)
    c = max(0.0, min(float(cut), r.width() / 2, r.height() / 2))
    tl = "tl" in corners
    tr = "tr" in corners
    br = "br" in corners
    bl = "bl" in corners
    points = [
        (r.left() + (c if tl else 0), r.top()),
        (r.right() - (c if tr else 0), r.top()),
        (r.right(), r.top() + (c if tr else 0)),
        (r.right(), r.bottom() - (c if br else 0)),
        (r.right() - (c if br else 0), r.bottom()),
        (r.left() + (c if bl else 0), r.bottom()),
        (r.left(), r.bottom() - (c if bl else 0)),
        (r.left(), r.top() + (c if tl else 0)),
    ]
    return QPolygonF([QPointF(x, y) for x, y in points])


def btn_css(kind: str = "dim", align: str = "left") -> str:
    primary = kind in {"primary", "on"}
    quiet = kind in {"quiet", "dim", "off"}
    background = (
        f"qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {C.PANEL2},stop:1 {C.DARK})"
        if primary else C.PANEL2
    )
    foreground = C.PRI if primary else C.TEXT_MED if quiet else C.WHITE
    border = C.PRI_DIM if primary else C.BORDER
    return f"""
        QPushButton {{
            color: {foreground}; background: {background};
            border: 1px solid {border}; border-radius: 9px;
            padding: 7px 12px; text-align: {align}; font-weight: 600;
        }}
        QPushButton:hover {{ color: {C.WHITE}; border-color: {C.PRI}; background: {C.PRI_GHO}; }}
        QPushButton:pressed {{ background: {C.PANEL}; border-color: {C.PRI_DIM}; }}
        QPushButton:disabled {{ color: {C.TEXT_DIM}; border-color: {C.BORDER}; }}
    """


def scroll_css() -> str:
    return f"""
        QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
        QScrollBar::handle:vertical {{ background: {C.BORDER_B}; border-radius: 4px; min-height: 24px; }}
        QScrollBar::handle:vertical:hover {{ background: {C.PRI_DIM}; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
        QScrollBar::handle:horizontal {{ background: {C.BORDER_B}; border-radius: 4px; min-width: 24px; }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    """


def application_stylesheet() -> str:
    """Consistent premium controls, rebuilt from the live accent palette."""
    sans, mono = _sans(), _mono()
    return f"""
        QWidget {{ color: {C.TEXT}; font-family: "{sans}"; }}
        QToolTip {{
            color: {C.WHITE}; background: {C.PANEL};
            border: 1px solid {C.BORDER_B}; border-radius: 6px; padding: 6px 9px;
        }}
        QLineEdit, QTextEdit, QPlainTextEdit, QComboBox,
        QSpinBox, QDoubleSpinBox, QDateEdit, QTimeEdit {{
            color: {C.WHITE}; background: {C.PANEL2};
            border: 1px solid {C.BORDER}; border-radius: 8px;
            padding: 7px 9px; selection-background-color: {C.PRI_GHO};
            selection-color: {C.WHITE};
        }}
        QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
        QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
            border: 1px solid {C.PRI};
        }}
        QLineEdit:disabled, QTextEdit:disabled, QComboBox:disabled {{
            color: {C.TEXT_DIM}; background: {C.BG};
        }}
        QComboBox::drop-down {{ border: none; width: 26px; }}
        QComboBox QAbstractItemView {{
            color: {C.WHITE}; background: {C.PANEL};
            border: 1px solid {C.BORDER_B}; selection-background-color: {C.PRI_GHO};
            outline: none; padding: 4px;
        }}
        QPushButton {{
            color: {C.WHITE}; background: {C.PANEL2};
            border: 1px solid {C.BORDER}; border-radius: 8px;
            padding: 7px 11px; min-height: 22px; font-weight: 600;
        }}
        QPushButton:hover {{ color: {C.WHITE}; border-color: {C.PRI_DIM}; background: {C.PRI_GHO}; }}
        QPushButton:pressed {{ background: {C.PANEL}; border-color: {C.PRI}; }}
        QPushButton:focus {{ border: 1px solid {C.PRI}; }}
        QPushButton:disabled {{ color: {C.TEXT_DIM}; background: {C.DARK}; border-color: {C.BORDER}; }}
        QCheckBox, QRadioButton {{ spacing: 8px; color: {C.TEXT_MED}; }}
        QCheckBox::indicator, QRadioButton::indicator {{
            width: 15px; height: 15px; border: 1px solid {C.BORDER_B};
            background: {C.PANEL2}; border-radius: 4px;
        }}
        QRadioButton::indicator {{ border-radius: 8px; }}
        QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
            background: {C.PRI_DIM}; border-color: {C.PRI};
        }}
        QGroupBox {{
            border: 1px solid {C.BORDER}; border-radius: 10px;
            margin-top: 12px; padding: 12px 9px 9px; color: {C.TEXT_MED};
        }}
        QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 5px; }}
        QProgressBar {{
            color: {C.WHITE}; background: {C.BAR_BG};
            border: 1px solid {C.BORDER}; border-radius: 5px; text-align: center;
        }}
        QProgressBar::chunk {{ background: {C.PRI_DIM}; border-radius: 4px; }}
        QMenu {{
            color: {C.WHITE}; background: {C.PANEL};
            border: 1px solid {C.BORDER_B}; padding: 5px;
        }}
        QMenu::item {{ padding: 7px 22px; border-radius: 5px; }}
        QMenu::item:selected {{ background: {C.PRI_GHO}; color: {C.PRI}; }}
        QSplitter::handle {{ background: {C.BORDER}; }}
        QSplitter::handle:hover {{ background: {C.PRI_DIM}; }}
        {scroll_css()}
    """


def apply_application_style(app) -> None:
    if app is None:
        return
    app.setStyle("Fusion")
    app.setStyleSheet(application_stylesheet())


__all__ = [name for name in globals() if not name.startswith("__")]
