"""Small reusable widgets."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import theme


class Card(QFrame):
    """A titled panel."""

    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(14, 12, 14, 14)
        self._layout.setSpacing(10)
        if title:
            label = QLabel(title.upper())
            label.setObjectName("CardTitle")
            self._layout.addWidget(label)

    def body(self) -> QVBoxLayout:
        return self._layout

    def add(self, widget: QWidget, stretch: int = 0) -> None:
        self._layout.addWidget(widget, stretch)


class StatTile(QWidget):
    """A single headline number with a caption."""

    def __init__(self, label: str, value: str = "-", colour: str | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        self.value_label = QLabel(value)
        self.value_label.setObjectName("StatValue")
        if colour:
            self.value_label.setStyleSheet(f"color: {colour};")
        caption = QLabel(label.upper())
        caption.setObjectName("StatLabel")
        layout.addWidget(self.value_label)
        layout.addWidget(caption)

    def set_value(self, value: str) -> None:
        self.value_label.setText(value)


class ColorSwatch(QFrame):
    """A small square of a player's colour."""

    def __init__(self, colour: str, size: int = 12,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setStyleSheet(
            f"background-color: {colour}; border-radius: 3px; border: none;"
        )


class KeyValueGrid(QWidget):
    """Two-column label/value list."""

    def __init__(self, rows: list[tuple[str, str]], columns: int = 2,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(7)
        per_column = (len(rows) + columns - 1) // max(1, columns)
        for index, (key, value) in enumerate(rows):
            column = index // max(1, per_column)
            row = index % max(1, per_column)
            key_label = QLabel(key)
            key_label.setObjectName("Muted")
            value_label = QLabel(str(value))
            value_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            value_label.setWordWrap(True)
            grid.addWidget(key_label, row, column * 2)
            grid.addWidget(value_label, row, column * 2 + 1)
        for column in range(columns):
            grid.setColumnStretch(column * 2 + 1, 1)


class SortableItem(QTableWidgetItem):
    """Table cell that sorts on a supplied key rather than its text."""

    def __init__(self, text: str, key=None) -> None:
        super().__init__(text)
        self.sort_key = text if key is None else key
        self.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)

    def __lt__(self, other: QTableWidgetItem) -> bool:  # noqa: D105
        if isinstance(other, SortableItem):
            try:
                return self.sort_key < other.sort_key
            except TypeError:
                return str(self.sort_key) < str(other.sort_key)
        return super().__lt__(other)


def make_table(headers: list[str], stretch_column: int = 0) -> QTableWidget:
    """A table configured the way every table in this app wants to look."""
    table = QTableWidget()
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.setSelectionMode(QTableWidget.SingleSelection)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    table.setShowGrid(False)
    table.setWordWrap(False)
    header = table.horizontalHeader()
    header.setHighlightSections(False)
    header.setStretchLastSection(False)
    header.setSectionResizeMode(stretch_column, header.ResizeMode.Stretch)
    for column in range(len(headers)):
        if column != stretch_column:
            header.setSectionResizeMode(
                column, header.ResizeMode.ResizeToContents
            )
    table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
    return table


def result_colour(result: str) -> str:
    return {
        "won": theme.POSITIVE,
        "lost": theme.NEGATIVE,
    }.get(result, theme.TEXT_MUTED)


def tint(colour: str, alpha: int) -> QColor:
    out = QColor(colour)
    out.setAlpha(alpha)
    return out
