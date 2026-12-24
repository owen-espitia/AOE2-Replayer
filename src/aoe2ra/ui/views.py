"""The tabbed analysis views."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.analysis import PlayerAnalysis, analyse, summarise
from ..core.model import AGE, BUILD, QUEUE, RESEARCH, Replay, format_time
from . import theme
from .charts import BarBreakdown, LineChart, MapPlot, Series
from .widgets import (
    Card,
    ColorSwatch,
    KeyValueGrid,
    SortableItem,
    StatTile,
    make_table,
    result_colour,
)

RESULT_LABEL = {"won": "Victory", "lost": "Defeat", "unknown": "Undetermined"}


class ReplayView(QWidget):
    """Base class: every tab is handed the replay and its analyses."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.replay: Replay | None = None
        self.analyses: list[PlayerAnalysis] = []

    def load(self, replay: Replay, analyses: list[PlayerAnalysis]) -> None:
        self.replay = replay
        self.analyses = analyses
        self.refresh()

    def refresh(self) -> None:  # pragma: no cover - overridden
        raise NotImplementedError


def _scrollable(inner: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setWidget(inner)
    return area


class PlayerCard(Card):
    """Headline numbers for one player."""

    def __init__(self, item: PlayerAnalysis, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        player = item.player
        self.setMinimumWidth(250)

        heading = QHBoxLayout()
        heading.setSpacing(8)
        heading.addWidget(ColorSwatch(player.color_hex, 14))
        name = QLabel(player.display_name)
        name.setStyleSheet("font-size: 15px; font-weight: 600;")
        name.setToolTip(player.display_name)
        heading.addWidget(name, 1)
        badge = QLabel(RESULT_LABEL.get(player.result, "Undetermined"))
        badge.setStyleSheet(
            f"color: {result_colour(player.result)}; font-weight: 600; font-size: 11px;"
        )
        heading.addWidget(badge, 0, Qt.AlignRight)
        wrapper = QWidget()
        wrapper.setLayout(heading)
        self.add(wrapper)

        subtitle = f"{player.civilization}  ·  Team {player.team_id}  ·  {player.color_name}"
        if player.is_ai:
            subtitle += "  ·  AI"
        caption = QLabel(subtitle)
        caption.setObjectName("Subtitle")
        self.add(caption)

        tiles = QHBoxLayout()
        tiles.setSpacing(16)
        tiles.addWidget(StatTile("APM", f"{item.apm:.0f}"))
        tiles.addWidget(StatTile("Villagers", str(item.villagers_queued)))
        tiles.addWidget(StatTile("Military", str(item.military_queued)))
        tiles.addWidget(
            StatTile("Rating", str(player.rating) if player.rating else "-")
        )
        tiles.addStretch(1)
        tile_box = QWidget()
        tile_box.setLayout(tiles)
        self.add(tile_box)

        ages = QHBoxLayout()
        ages.setSpacing(16)
        for timing in item.ages:
            label = timing.age.split()[0]
            value = timing.reached_label if timing.reached_ms else timing.clicked_label
            tile = StatTile(label, value, theme.ACCENT if timing.reached_ms else None)
            tile.setToolTip(
                f"Clicked up at {timing.clicked_label}; reached at {timing.reached_label}"
            )
            ages.addWidget(tile)
        ages.addStretch(1)
        age_box = QWidget()
        age_box.setLayout(ages)
        self.add(age_box)


class OverviewView(ReplayView):
    """Match settings, player cards and the age-timing table."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._inner = QWidget()
        self._layout = QVBoxLayout(self._inner)
        self._layout.setContentsMargins(14, 14, 14, 14)
        self._layout.setSpacing(14)
        outer.addWidget(_scrollable(self._inner))

    def refresh(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not self.replay:
            return
        replay = self.replay

        title = QLabel(f"{replay.map_name}")
        title.setObjectName("Title")
        self._layout.addWidget(title)
        bits = [replay.matchup, replay.duration_label, replay.map_size,
                "Ranked" if replay.ranked else "Unranked"]
        subtitle = QLabel("  ·  ".join(b for b in bits if b))
        subtitle.setObjectName("Subtitle")
        self._layout.addWidget(subtitle)

        for warning in replay.warnings:
            note = QLabel(f"⚠  {warning}")
            note.setWordWrap(True)
            note.setStyleSheet(f"color: {theme.ACCENT};")
            self._layout.addWidget(note)

        cards = QHBoxLayout()
        cards.setSpacing(14)
        for item in self.analyses:
            cards.addWidget(PlayerCard(item))
        cards.addStretch(1)
        card_row = QWidget()
        card_row.setLayout(cards)
        self._layout.addWidget(card_row)

        timings = Card("Age timings")
        table = make_table(
            ["Player", "Feudal clicked", "Feudal reached", "Castle clicked",
             "Castle reached", "Imperial clicked", "Imperial reached"],
            stretch_column=0,
        )
        table.setRowCount(len(self.analyses))
        table.setMaximumHeight(60 + 28 * max(1, len(self.analyses)))
        for row, item in enumerate(self.analyses):
            cells = [item.player.display_name]
            for timing in item.ages:
                cells.extend([timing.clicked_label, timing.reached_label])
            for column, text in enumerate(cells):
                cell = SortableItem(text)
                if column == 0:
                    cell.setForeground(QBrush(QColor(item.player.color_hex)))
                table.setItem(row, column, cell)
        timings.add(table)
        self._layout.addWidget(timings)

        settings = Card("Match settings")
        settings.add(KeyValueGrid(summarise(replay), columns=2))
        self._layout.addWidget(settings)
        self._layout.addStretch(1)


class TimelineView(ReplayView):
    """Actions per minute over the match, plus the action-mix comparison."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(14)

        self.chart = LineChart()
        chart_card = Card("Actions per minute")
        chart_card.add(self.chart, 1)
        layout.addWidget(chart_card, 3)

        self.breakdown = BarBreakdown()
        mix_card = Card("What those actions were")
        mix_card.add(self.breakdown, 1)
        layout.addWidget(mix_card, 2)

    def refresh(self) -> None:
        if not self.replay:
            return
        series = []
        for item in self.analyses:
            markers = []
            for timing in item.ages:
                if timing.reached_ms is not None:
                    markers.append(
                        (timing.reached_ms / 60000.0, timing.age.split()[0][:4])
                    )
            series.append(
                Series(
                    label=f"{item.player.display_name} ({item.apm:.0f} APM)",
                    color=item.player.color_hex,
                    values=[float(v) for v in item.apm_series],
                    markers=markers,
                )
            )
        self.chart.set_series(series, "Actions")

        categories: list[str] = []
        for item in self.analyses:
            for name, _ in item.action_mix:
                if name not in categories:
                    categories.append(name)
        totals = {
            name: sum(dict(i.action_mix).get(name, 0) for i in self.analyses)
            for name in categories
        }
        categories.sort(key=lambda n: -totals[n])
        self.breakdown.set_data(
            categories,
            [
                Series(
                    label=item.player.display_name,
                    color=item.player.color_hex,
                    values=[float(dict(item.action_mix).get(c, 0)) for c in categories],
                )
                for item in self.analyses
            ],
        )


class BuildOrderView(ReplayView):
    """The ordered log of what each player made, built and researched."""

    KINDS = [
        ("Buildings", BUILD),
        ("Units", QUEUE),
        ("Technologies", RESEARCH),
        ("Age advances", AGE),
    ]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        controls = QHBoxLayout()
        controls.setSpacing(10)
        self.player_box = QComboBox()
        self.player_box.currentIndexChanged.connect(self._rebuild)
        controls.addWidget(QLabel("Player"))
        controls.addWidget(self.player_box)
        controls.addSpacing(16)

        self.kind_boxes: list[tuple[QCheckBox, str]] = []
        for label, kind in self.KINDS:
            box = QCheckBox(label)
            box.setChecked(True)
            box.stateChanged.connect(self._rebuild)
            controls.addWidget(box)
            self.kind_boxes.append((box, kind))
        controls.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("Muted")
        controls.addWidget(self.count_label)
        bar = QWidget()
        bar.setLayout(controls)
        layout.addWidget(bar)

        self.table = make_table(["Time", "Player", "Type", "What", "Qty"],
                                stretch_column=3)
        layout.addWidget(self.table, 1)

    def refresh(self) -> None:
        self.player_box.blockSignals(True)
        self.player_box.clear()
        self.player_box.addItem("All players", None)
        for item in self.analyses:
            self.player_box.addItem(item.player.display_name, item.player.number)
        self.player_box.blockSignals(False)
        self._rebuild()

    def _rebuild(self) -> None:
        if not self.replay:
            return
        wanted = {kind for box, kind in self.kind_boxes if box.isChecked()}
        selected = self.player_box.currentData()
        colours = {p.number: p.color_hex for p in self.replay.players}
        names = {p.number: p.display_name for p in self.replay.players}

        rows = [
            e for e in sorted(self.replay.events, key=lambda e: e.time_ms)
            if e.kind in wanted
            and (selected is None or e.player_number == selected)
            and e.player_number in names
        ]

        labels = {BUILD: "Building", QUEUE: "Unit", RESEARCH: "Technology",
                  AGE: "Age"}
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for index, event in enumerate(rows):
            cells = [
                SortableItem(event.time_label, event.time_ms),
                SortableItem(names.get(event.player_number, "-")),
                SortableItem(labels.get(event.kind, event.kind)),
                SortableItem(event.name),
                SortableItem(str(event.amount) if event.amount > 1 else "",
                             event.amount),
            ]
            cells[1].setForeground(
                QBrush(QColor(colours.get(event.player_number, theme.TEXT)))
            )
            if event.kind == AGE:
                font = QFont()
                font.setBold(True)
                cells[3].setFont(font)
                cells[3].setForeground(QBrush(QColor(theme.ACCENT)))
            for column, cell in enumerate(cells):
                self.table.setItem(index, column, cell)
        self.table.setSortingEnabled(True)
        self.count_label.setText(f"{len(rows):,} entries")


class ProductionView(ReplayView):
    """Per-player totals for units, buildings and technologies."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._inner = QWidget()
        self._layout = QVBoxLayout(self._inner)
        self._layout.setContentsMargins(14, 14, 14, 14)
        self._layout.setSpacing(14)
        outer.addWidget(_scrollable(self._inner))

    def refresh(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not self.replay:
            return

        splitter = QSplitter(Qt.Horizontal)
        for item in self.analyses:
            column = QWidget()
            column_layout = QVBoxLayout(column)
            column_layout.setContentsMargins(0, 0, 0, 0)
            column_layout.setSpacing(12)

            heading = QLabel(f"{item.player.display_name} — {item.player.civilization}")
            heading.setStyleSheet(
                f"color: {item.player.color_hex}; font-size: 14px; font-weight: 600;"
            )
            column_layout.addWidget(heading)

            for title, tallies, with_count in (
                ("Units queued", item.units, True),
                ("Buildings placed", item.buildings, True),
                ("Technologies researched", item.technologies, False),
            ):
                card = Card(title)
                headers = ["Name", "Count", "First"] if with_count else ["Name", "First"]
                table = make_table(headers, stretch_column=0)
                table.setRowCount(len(tallies))
                # Let the whole tab scroll instead of each small table.
                table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
                height = 42 + 30 * max(1, len(tallies))
                table.setMinimumHeight(height)
                table.setMaximumHeight(height)
                for row, tally in enumerate(tallies):
                    table.setItem(row, 0, SortableItem(tally.name))
                    if with_count:
                        table.setItem(row, 1, SortableItem(str(tally.count), tally.count))
                        table.setItem(row, 2,
                                      SortableItem(tally.first_label, tally.first_ms or 0))
                    else:
                        table.setItem(row, 1,
                                      SortableItem(tally.first_label, tally.first_ms or 0))
                table.setSortingEnabled(True)
                card.add(table)
                column_layout.addWidget(card)
            column_layout.addStretch(1)
            splitter.addWidget(column)
        self._layout.addWidget(splitter)


class MapView(ReplayView):
    """Where each player built and attacked."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        controls = QHBoxLayout()
        self.show_builds = QCheckBox("Buildings")
        self.show_builds.setChecked(True)
        self.show_attacks = QCheckBox("Flares")
        self.show_attacks.setChecked(True)
        for box in (self.show_builds, self.show_attacks):
            box.stateChanged.connect(self._rebuild)
            controls.addWidget(box)
        controls.addStretch(1)
        hint = QLabel("Brighter marks happen later in the match")
        hint.setObjectName("Muted")
        controls.addWidget(hint)
        bar = QWidget()
        bar.setLayout(controls)
        layout.addWidget(bar)

        self.plot = MapPlot()
        card = Card("Placements")
        card.add(self.plot, 1)
        layout.addWidget(card, 1)

    def refresh(self) -> None:
        self._rebuild()

    def _rebuild(self) -> None:
        if not self.replay:
            return
        colours = {p.number: p.color_hex for p in self.replay.players}
        duration = max(1, self.replay.duration_ms)
        points = []
        for event in self.replay.events:
            if event.x is None or event.y is None:
                continue
            if event.player_number not in colours:
                continue
            if event.kind in ("build", "wall") and not self.show_builds.isChecked():
                continue
            if event.kind == "flare" and not self.show_attacks.isChecked():
                continue
            if event.kind not in ("build", "wall", "flare"):
                continue
            kind = "attack" if event.kind == "flare" else "build"
            points.append((
                float(event.x), float(event.y), colours[event.player_number],
                event.time_ms / duration, kind,
            ))
        self.plot.set_points(points, self.replay.map_dimension)


class ChatView(ReplayView):
    """Chat and in-game notifications."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        controls = QHBoxLayout()
        self.show_system = QCheckBox("Include game notifications")
        self.show_system.setChecked(True)
        self.show_system.stateChanged.connect(self._rebuild)
        controls.addWidget(self.show_system)
        controls.addStretch(1)
        bar = QWidget()
        bar.setLayout(controls)
        layout.addWidget(bar)

        self.table = make_table(["Time", "Player", "Message"], stretch_column=2)
        layout.addWidget(self.table, 1)

    def refresh(self) -> None:
        self._rebuild()

    def _rebuild(self) -> None:
        if not self.replay:
            return
        colours = {p.number: p.color_hex for p in self.replay.players}
        names = {p.number: p.display_name for p in self.replay.players}
        rows = [
            c for c in self.replay.chat
            if self.show_system.isChecked() or not c.is_system
        ]
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for index, message in enumerate(rows):
            who = names.get(message.player_number, "Game")
            cells = [
                SortableItem(message.time_label, message.time_ms),
                SortableItem(who),
                SortableItem(message.text),
            ]
            cells[1].setForeground(
                QBrush(QColor(colours.get(message.player_number, theme.TEXT_MUTED)))
            )
            if message.is_system:
                for cell in cells:
                    cell.setForeground(QBrush(QColor(theme.TEXT_MUTED)))
            for column, cell in enumerate(cells):
                self.table.setItem(index, column, cell)
        self.table.setSortingEnabled(True)
