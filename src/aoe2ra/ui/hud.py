"""In-game style player panels for the playback view.

Modelled on the resource bar Age of Empires II puts across the top of the
screen. The counters are deliberately labelled "queued" and "placed": a replay
records orders, not outcomes, so these are running totals of what each player
asked for, not what survived.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..core.playback import AGE_SEQUENCE, PlayerState
from . import theme

# Age badges, coloured the way the game shades its age icons.
AGE_COLORS = {
    "Dark Age": "#8d7f6a",
    "Feudal Age": "#c0894a",
    "Castle Age": "#b9bcc2",
    "Imperial Age": "#e0bb4e",
}

COUNTERS = [
    ("villagers_queued", "Villagers", "Villagers queued, cumulative"),
    ("military_queued", "Military", "Military units queued, cumulative"),
    ("buildings", "Buildings", "Buildings placed, cumulative"),
    ("technologies", "Techs", "Technologies researched, cumulative"),
]


class PlayerPanel(QFrame):
    """One player's strip of the resource bar."""

    def __init__(self, player, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.player = player
        self.setObjectName("HudPanel")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        colour = player.color_hex
        self.setStyleSheet(
            f"""
            QFrame#HudPanel {{
                background-color: {theme.PANEL_ALT};
                border: 1px solid {theme.BORDER};
                border-left: 4px solid {colour};
                border-radius: 6px;
            }}
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 8)
        layout.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(8)
        name = QLabel(player.display_name)
        name.setStyleSheet(f"color: {colour}; font-weight: 600; font-size: 13px;")
        name.setToolTip(f"{player.display_name} — {player.civilization}")
        top.addWidget(name)

        civ = QLabel(player.civilization)
        civ.setObjectName("Subtitle")
        top.addWidget(civ)
        top.addStretch(1)

        self.age_badge = QLabel("Dark")
        self.age_badge.setAlignment(Qt.AlignCenter)
        self.age_badge.setFixedWidth(74)
        top.addWidget(self.age_badge)
        self._set_age("Dark Age")

        holder = QWidget()
        holder.setLayout(top)
        layout.addWidget(holder)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(0)
        self.values: dict[str, QLabel] = {}
        for column, (key, label, tip) in enumerate(COUNTERS):
            value = QLabel("0")
            value.setStyleSheet("font-size: 15px; font-weight: 600;")
            value.setToolTip(tip)
            caption = QLabel(label.upper())
            caption.setObjectName("StatLabel")
            caption.setToolTip(tip)
            grid.addWidget(value, 0, column)
            grid.addWidget(caption, 1, column)
            self.values[key] = value
        grid.setColumnStretch(len(COUNTERS), 1)
        stats = QWidget()
        stats.setLayout(grid)
        layout.addWidget(stats)

    def _set_age(self, age: str) -> None:
        colour = AGE_COLORS.get(age, theme.TEXT_MUTED)
        self.age_badge.setText(age.split()[0])
        self.age_badge.setStyleSheet(
            f"""
            background-color: {QColor(colour).darker(220).name()};
            color: {colour};
            border: 1px solid {colour};
            border-radius: 9px;
            padding: 1px 6px;
            font-size: 11px;
            font-weight: 600;
            """
        )

    def update_state(self, state: PlayerState | None) -> None:
        """Refresh the panel for the instant being shown."""
        if state is None:
            return
        self._set_age(state.age)
        for key, _, _ in COUNTERS:
            self.values[key].setText(f"{getattr(state, key):,}")
        self.setGraphicsEffect(None)
        if state.resigned:
            self.age_badge.setText("OUT")
            self.age_badge.setStyleSheet(
                f"color: {theme.NEGATIVE}; border: 1px solid {theme.NEGATIVE};"
                f" border-radius: 9px; padding: 1px 6px; font-size: 11px;"
                f" font-weight: 600;"
            )


class PlayerBar(QWidget):
    """The row of player panels."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        self.panels: dict[int, PlayerPanel] = {}

    def set_players(self, players) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.panels = {}
        for player in players:
            panel = PlayerPanel(player)
            self.panels[player.number] = panel
            self._layout.addWidget(panel)

    def update_states(self, states: dict[int, PlayerState]) -> None:
        for number, panel in self.panels.items():
            panel.update_state(states.get(number))
