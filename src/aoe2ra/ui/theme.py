"""Colours and stylesheet for the application."""
from __future__ import annotations

BACKGROUND = "#15181d"
PANEL = "#1c2027"
PANEL_ALT = "#232833"
BORDER = "#2f3643"
TEXT = "#e6e9ef"
TEXT_MUTED = "#9aa3b2"
ACCENT = "#d7a94b"
ACCENT_DIM = "#8a6d2c"
POSITIVE = "#4ea86a"
NEGATIVE = "#c4554d"
GRID = "#272d38"

STYLESHEET = f"""
QWidget {{
    background-color: {BACKGROUND};
    color: {TEXT};
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}}
QMainWindow, QDialog {{ background-color: {BACKGROUND}; }}

QFrame#Card {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 8px;
}}
QLabel#CardTitle {{
    color: {ACCENT};
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 1px;
}}
QLabel#Title {{ font-size: 20px; font-weight: 600; }}
QLabel#Subtitle {{ color: {TEXT_MUTED}; font-size: 12px; }}
QLabel#Muted {{ color: {TEXT_MUTED}; }}
QLabel#StatValue {{ font-size: 22px; font-weight: 600; }}
QLabel#StatLabel {{ color: {TEXT_MUTED}; font-size: 11px; letter-spacing: 0.5px; }}

QTabWidget::pane {{
    border: 1px solid {BORDER};
    border-radius: 8px;
    background-color: {PANEL};
    top: -1px;
}}
QTabBar::tab {{
    background: transparent;
    color: {TEXT_MUTED};
    padding: 8px 18px;
    margin-right: 2px;
    border: 1px solid transparent;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
}}
QTabBar::tab:selected {{
    background: {PANEL};
    color: {ACCENT};
    border: 1px solid {BORDER};
    border-bottom-color: {PANEL};
}}
QTabBar::tab:hover:!selected {{ color: {TEXT}; }}

QHeaderView::section {{
    background-color: {PANEL_ALT};
    color: {TEXT_MUTED};
    padding: 6px 8px;
    border: none;
    border-bottom: 1px solid {BORDER};
    font-weight: 600;
}}
QTableWidget, QTreeWidget, QListWidget {{
    background-color: {PANEL};
    alternate-background-color: #1f242c;
    border: 1px solid {BORDER};
    border-radius: 8px;
    gridline-color: {GRID};
    selection-background-color: {ACCENT_DIM};
    selection-color: #ffffff;
}}
QTableWidget::item, QTreeWidget::item {{ padding: 4px 6px; }}

QLineEdit, QComboBox {{
    background-color: {PANEL_ALT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 10px;
    selection-background-color: {ACCENT_DIM};
}}
QLineEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{
    background-color: {PANEL_ALT};
    border: 1px solid {BORDER};
    selection-background-color: {ACCENT_DIM};
}}

QPushButton {{
    background-color: {PANEL_ALT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 7px 14px;
}}
QPushButton:hover {{ border-color: {ACCENT}; color: {ACCENT}; }}
QPushButton:pressed {{ background-color: #2b313c; }}
QPushButton:disabled {{ color: #5c6473; border-color: #262c36; }}
QPushButton#Primary {{
    background-color: {ACCENT};
    color: #1a1407;
    border: none;
    font-weight: 600;
}}
QPushButton#Primary:hover {{ background-color: #e4bb5e; color: #1a1407; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{
    background: #39414f; border-radius: 5px; min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background: #495365; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{
    background: #39414f; border-radius: 5px; min-width: 30px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

QSplitter::handle {{ background-color: {BORDER}; }}
QSplitter::handle:horizontal {{ width: 2px; }}
QStatusBar {{ color: {TEXT_MUTED}; border-top: 1px solid {BORDER}; }}
QToolTip {{
    background-color: {PANEL_ALT};
    color: {TEXT};
    border: 1px solid {ACCENT_DIM};
    padding: 4px;
}}
QProgressBar {{
    border: 1px solid {BORDER}; border-radius: 6px;
    background: {PANEL_ALT}; text-align: center; height: 6px;
}}
QProgressBar::chunk {{ background-color: {ACCENT}; border-radius: 5px; }}
"""
