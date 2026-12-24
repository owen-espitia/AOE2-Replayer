"""Application entry point."""
from __future__ import annotations

import sys

from PySide6.QtGui import QPalette, QColor
from PySide6.QtWidgets import QApplication

from . import theme
from .main_window import MainWindow


def build_application(argv: list[str] | None = None) -> QApplication:
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("AoE2 Replay Analyzer")
    app.setOrganizationName("aoe2ra")
    app.setStyle("Fusion")

    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(theme.BACKGROUND))
    palette.setColor(QPalette.Base, QColor(theme.PANEL))
    palette.setColor(QPalette.Text, QColor(theme.TEXT))
    palette.setColor(QPalette.WindowText, QColor(theme.TEXT))
    palette.setColor(QPalette.Button, QColor(theme.PANEL_ALT))
    palette.setColor(QPalette.ButtonText, QColor(theme.TEXT))
    palette.setColor(QPalette.Highlight, QColor(theme.ACCENT_DIM))
    palette.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    app.setPalette(palette)
    app.setStyleSheet(theme.STYLESHEET)
    return app


def main(argv: list[str] | None = None) -> int:
    app = build_application(argv)
    window = MainWindow()
    window.show()

    arguments = (argv if argv is not None else sys.argv)[1:]
    for argument in arguments:
        if argument.lower().endswith(".aoe2record"):
            window.library.add_opened(argument)
            window.open_replay(argument)
            break
    return app.exec()
