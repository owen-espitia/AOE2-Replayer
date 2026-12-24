"""The replay list on the left-hand side."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.discovery import find_replays
from .widgets import SortableItem, make_table


class ScanWorker(QObject):
    """Finds replay files off the UI thread."""

    finished = Signal(list)

    def __init__(self, extra: list[Path]) -> None:
        super().__init__()
        self._extra = extra

    def run(self) -> None:
        try:
            found = find_replays(self._extra)
        except Exception:  # noqa: BLE001 - never kill the UI over a bad folder
            found = []
        self.finished.emit(found)


class LibraryPanel(QWidget):
    """Lists the replays found on disk and anything the user has opened."""

    replay_chosen = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._paths: list[Path] = []
        self._extra_dirs: list[Path] = []
        self._opened: list[Path] = []
        self._thread: QThread | None = None
        # Qt does not own the worker, so it must stay referenced here or
        # Python will collect it the moment rescan() returns.
        self._worker: ScanWorker | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 7, 14)
        layout.setSpacing(10)

        heading = QLabel("Replays")
        heading.setObjectName("Title")
        layout.addWidget(heading)

        self.status = QLabel("Scanning…")
        self.status.setObjectName("Subtitle")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by file name…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        row.addWidget(self.search, 1)
        self.refresh_button = QPushButton("Rescan")
        self.refresh_button.clicked.connect(self.rescan)
        row.addWidget(self.refresh_button)
        bar = QWidget()
        bar.setLayout(row)
        layout.addWidget(bar)

        self.table = make_table(["Replay", "Recorded", "Size"], stretch_column=0)
        self.table.itemSelectionChanged.connect(self._emit_selection)
        layout.addWidget(self.table, 1)

    # -- scanning -------------------------------------------------------
    def rescan(self) -> None:
        if self._thread is not None:
            return
        self.refresh_button.setEnabled(False)
        self.status.setText("Scanning…")

        self._thread = QThread(self)
        self._worker = ScanWorker(list(self._extra_dirs))
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._scan_done)
        self._worker.finished.connect(self._thread.quit)
        self._thread.finished.connect(self._clear_thread)
        self._thread.start()

    def shutdown(self) -> None:
        """Let a running scan finish before the widget goes away.

        Without this the worker can outlive its C++ owner and emit into a
        deleted object while the application is closing.
        """
        if self._thread is not None and self._thread.isRunning():
            self._thread.quit()
            self._thread.wait(3000)

    def _clear_thread(self) -> None:
        if self._thread is not None:
            self._thread.deleteLater()
        self._thread = None
        self._worker = None
        self.refresh_button.setEnabled(True)

    def _scan_done(self, found: list[Path]) -> None:
        known = {str(p).lower() for p in found}
        merged = list(found)
        for path in self._opened:
            if str(path).lower() not in known:
                merged.insert(0, path)
        self._paths = merged
        if merged:
            self.status.setText(
                f"{len(merged)} replay{'s' if len(merged) != 1 else ''} found"
            )
        else:
            self.status.setText(
                "No replays found in your Age of Empires II: DE folder. "
                "Use Open file…, or drop an .aoe2record file onto the window."
            )
        self._apply_filter()

    # -- list -----------------------------------------------------------
    def add_opened(self, path: str) -> None:
        """Remember a file the user opened by hand."""
        resolved = Path(path)
        if all(str(p).lower() != str(resolved).lower() for p in self._opened):
            self._opened.insert(0, resolved)
        parent = resolved.parent
        if parent.is_dir() and all(
            str(d).lower() != str(parent).lower() for d in self._extra_dirs
        ):
            self._extra_dirs.append(parent)
        if all(str(p).lower() != str(resolved).lower() for p in self._paths):
            self._paths.insert(0, resolved)
            self._apply_filter()
        self.select(path)

    def _apply_filter(self) -> None:
        needle = self.search.text().strip().lower()
        visible = [p for p in self._paths if needle in p.name.lower()]

        self.table.blockSignals(True)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(visible))
        for row, path in enumerate(visible):
            try:
                stat = path.stat()
                when = dt.datetime.fromtimestamp(stat.st_mtime)
                recorded = when.strftime("%Y-%m-%d %H:%M")
                size = f"{stat.st_size / 1_048_576:.1f} MB"
                sort_time, sort_size = stat.st_mtime, stat.st_size
            except OSError:
                recorded, size, sort_time, sort_size = "-", "-", 0, 0
            name_cell = SortableItem(path.name)
            name_cell.setData(Qt.UserRole, str(path))
            name_cell.setToolTip(str(path))
            self.table.setItem(row, 0, name_cell)
            self.table.setItem(row, 1, SortableItem(recorded, sort_time))
            self.table.setItem(row, 2, SortableItem(size, sort_size))
        self.table.setSortingEnabled(True)
        self.table.blockSignals(False)

    def select(self, path: str) -> None:
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item and item.data(Qt.UserRole) == str(path):
                self.table.selectRow(row)
                return

    def select_first(self) -> None:
        if self.table.rowCount():
            self.table.selectRow(0)

    def _emit_selection(self) -> None:
        items = self.table.selectedItems()
        if not items:
            return
        item = self.table.item(items[0].row(), 0)
        if item:
            self.replay_chosen.emit(item.data(Qt.UserRole))
