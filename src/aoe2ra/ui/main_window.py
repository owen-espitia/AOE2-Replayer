"""The application window."""
from __future__ import annotations

import os
import traceback

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core import export
from ..core.analysis import PlayerAnalysis, analyse
from ..core.model import Replay
from ..core.parser import ReplayError, parse_replay
from . import theme
from .library import LibraryPanel
from .playback_view import PlaybackView
from .views import (
    BuildOrderView,
    ChatView,
    OverviewView,
    ProductionView,
    TimelineView,
)

REPLAY_FILTER = "Age of Empires II replays (*.aoe2record);;All files (*)"


class ParseWorker(QObject):
    """Parses a replay off the UI thread; big files take a moment."""

    done = Signal(object, object)   # Replay, list[PlayerAnalysis]
    failed = Signal(str, str)       # path, message

    def __init__(self, path: str) -> None:
        super().__init__()
        self._path = path

    def run(self) -> None:
        try:
            replay = parse_replay(self._path)
            self.done.emit(replay, analyse(replay))
        except ReplayError as exc:
            self.failed.emit(self._path, str(exc))
        except Exception as exc:  # noqa: BLE001 - report, never crash
            self.failed.emit(
                self._path,
                f"Unexpected error while reading this replay: {exc}\n\n"
                + traceback.format_exc(limit=3),
            )


class Placeholder(QWidget):
    """Shown before anything is loaded."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        title = QLabel("Age of Empires II Replay Analyzer")
        title.setObjectName("Title")
        title.setAlignment(Qt.AlignCenter)
        hint = QLabel(
            "Pick a replay on the left, use File ▸ Open, "
            "or drop an .aoe2record file onto this window."
        )
        hint.setObjectName("Subtitle")
        hint.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        layout.addWidget(hint)


class MainWindow(QMainWindow):
    """Hosts the library, the analysis tabs and the menus."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("AoE2 Replay Analyzer")
        self.resize(1360, 880)
        self.setAcceptDrops(True)

        self.replay: Replay | None = None
        self.analyses: list[PlayerAnalysis] = []
        self._thread: QThread | None = None
        # Held so Python does not collect the worker while it runs.
        self._worker: ParseWorker | None = None
        self._pending: str | None = None

        self.library = LibraryPanel()
        self.library.replay_chosen.connect(self.open_replay)

        self.tabs = QTabWidget()
        self.views = {
            "Overview": OverviewView(),
            "Playback": PlaybackView(),
            "Timeline": TimelineView(),
            "Build order": BuildOrderView(),
            "Production": ProductionView(),
            "Chat": ChatView(),
        }
        for name, view in self.views.items():
            self.tabs.addTab(view, name)

        self.stack = QStackedWidget()
        self.stack.addWidget(Placeholder())
        self.stack.addWidget(self.tabs)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.library)
        splitter.addWidget(self.stack)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([340, 1020])
        self.setCentralWidget(splitter)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumWidth(140)
        self.progress.hide()
        self.statusBar().addPermanentWidget(self.progress)
        self.statusBar().showMessage("Ready")

        self._build_menus()
        self.library.rescan()

    # -- menus ----------------------------------------------------------
    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")

        open_action = QAction("&Open replay…", self)
        open_action.setShortcut(QKeySequence.Open)
        open_action.triggered.connect(self.choose_file)
        file_menu.addAction(open_action)

        rescan_action = QAction("&Rescan game folder", self)
        rescan_action.setShortcut("F5")
        rescan_action.triggered.connect(self.library.rescan)
        file_menu.addAction(rescan_action)

        file_menu.addSeparator()
        self.export_actions = []
        for label, handler in (
            ("Export analysis as &JSON…", self._export_json),
            ("Export &events as CSV…", self._export_events_csv),
            ("Export player &summary as CSV…", self._export_summary_csv),
        ):
            action = QAction(label, self)
            action.triggered.connect(handler)
            action.setEnabled(False)
            file_menu.addAction(action)
            self.export_actions.append(action)

        file_menu.addSeparator()
        quit_action = QAction("&Quit", self)
        quit_action.setShortcut(QKeySequence.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        help_menu = self.menuBar().addMenu("&Help")
        about_action = QAction("&About", self)
        about_action.triggered.connect(self._about)
        help_menu.addAction(about_action)

    def _about(self) -> None:
        QMessageBox.about(
            self,
            "About",
            "<h3>AoE2 Replay Analyzer</h3>"
            "<p>Reads Age of Empires II: Definitive Edition "
            "<code>.aoe2record</code> files and reports build orders, age "
            "timings, action rates and production.</p>"
            "<p>Everything shown is derived from the command stream the game "
            "records, so timings describe when a player issued an order.</p>",
        )

    # -- loading --------------------------------------------------------
    def choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open replay", "", REPLAY_FILTER
        )
        if path:
            self.library.add_opened(path)
            self.open_replay(path)

    def open_replay(self, path: str) -> None:
        if not path or not os.path.exists(path):
            return
        if self._thread is not None:
            self._pending = path
            return
        self.statusBar().showMessage(f"Reading {os.path.basename(path)}…")
        self.progress.show()

        self._thread = QThread(self)
        self._worker = ParseWorker(path)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.done.connect(self._loaded)
        self._worker.failed.connect(self._load_failed)
        self._worker.done.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._thread.finished.connect(self._thread_done)
        self._thread.start()

    def _thread_done(self) -> None:
        if self._thread is not None:
            self._thread.deleteLater()
        self._thread = None
        self._worker = None
        self.progress.hide()
        if self._pending:
            pending, self._pending = self._pending, None
            self.open_replay(pending)

    def _loaded(self, replay: Replay, analyses: list[PlayerAnalysis]) -> None:
        self.replay = replay
        self.analyses = analyses
        for view in self.views.values():
            view.load(replay, analyses)
        self.stack.setCurrentIndex(1)
        for action in self.export_actions:
            action.setEnabled(True)
        names = " vs ".join(
            ", ".join(p.display_name for p in team)
            for team in replay.teams.values()
        )
        self.setWindowTitle(f"{replay.filename} — AoE2 Replay Analyzer")
        self.statusBar().showMessage(
            f"{replay.map_name} · {replay.matchup} · {replay.duration_label} · {names}"
        )

    def _load_failed(self, path: str, message: str) -> None:
        self.statusBar().showMessage("Could not read that replay")
        QMessageBox.warning(
            self,
            "Could not read replay",
            f"<b>{os.path.basename(path)}</b><p>{message}</p>",
        )

    # -- export ---------------------------------------------------------
    def _save_as(self, title: str, suggested: str, filters: str) -> str | None:
        if not self.replay:
            return None
        base = os.path.splitext(self.replay.filename)[0]
        path, _ = QFileDialog.getSaveFileName(
            self, title, f"{base}{suggested}", filters
        )
        return path or None

    def _run_export(self, path: str | None, writer) -> None:
        if not path or not self.replay:
            return
        try:
            writer(self.replay, path)
        except OSError as exc:
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        self.statusBar().showMessage(f"Saved {path}")

    def _export_json(self) -> None:
        self._run_export(
            self._save_as("Export analysis", ".json", "JSON (*.json)"),
            export.write_json,
        )

    def _export_events_csv(self) -> None:
        self._run_export(
            self._save_as("Export events", "-events.csv", "CSV (*.csv)"),
            export.write_events_csv,
        )

    def _export_summary_csv(self) -> None:
        self._run_export(
            self._save_as("Export summary", "-summary.csv", "CSV (*.csv)"),
            export.write_summary_csv,
        )

    # -- shutdown -------------------------------------------------------
    def closeEvent(self, event) -> None:  # noqa: N802
        """Let background work finish before the window is torn down."""
        self._pending = None
        if self._thread is not None and self._thread.isRunning():
            self._thread.quit()
            self._thread.wait(5000)
        self.library.shutdown()
        super().closeEvent(event)

    # -- drag and drop --------------------------------------------------
    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls() and any(
            url.toLocalFile().lower().endswith(".aoe2record")
            for url in event.mimeData().urls()
        ):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(".aoe2record"):
                self.library.add_opened(path)
                self.open_replay(path)
                break
        event.acceptProposedAction()
