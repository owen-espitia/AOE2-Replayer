"""The bird's-eye playback: watch the match unfold on the real map."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QPen,
    QPolygonF,
    QTransform,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..core.gamemap import terrain_color
from ..core.model import format_time
from ..core.playback import DEFAULT_TRAIL_MS, Playback
from . import theme
from .widgets import Card, ColorSwatch

# The terrain grid is one pixel per tile; blow it up with hard edges before
# rotating so tiles stay crisp instead of smearing into each other.
TILE_BLOWUP = 4

FRAME_MS = 33
SPEEDS = [("1x", 1), ("2x", 2), ("4x", 4), ("8x", 8), ("16x", 16), ("32x", 32)]

RESOURCE_COLORS = {
    "gold": "#f2c53d",
    "stone": "#b9bcc2",
    "berry": "#d2566b",
    "animal": "#c9a07a",
    "fish": "#5fa8d3",
}
ACTIVITY_COLORS = {"attack": "#ff5a4f", "build": "#ffffff"}


class MapCanvas(QWidget):
    """Draws the map as an isometric diamond, the way the game shows it."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(360)
        self.playback: Playback | None = None
        self.snapshot = None
        self.show_resources = True
        self.show_activity = True
        self.show_cameras = True
        self.show_buildings = True
        self._terrain: QImage | None = None
        self._colors: dict[int, str] = {}
        self._names: dict[int, str] = {}

    # -- data -----------------------------------------------------------
    def set_playback(self, playback: Playback | None, colors: dict[int, str],
                     names: dict[int, str] | None = None) -> None:
        self.playback = playback
        self._colors = colors
        self._names = names or {}
        self._terrain = self._build_terrain(playback)
        self.snapshot = playback.snapshot(0) if playback else None
        self.update()

    def set_snapshot(self, snapshot) -> None:
        self.snapshot = snapshot
        self.update()

    @staticmethod
    def _build_terrain(playback: Playback | None) -> QImage | None:
        """Paint the terrain grid once; it never changes during a match."""
        if playback is None or playback.map_data is None:
            return None
        game_map = playback.map_data.game_map
        dimension = game_map.dimension
        image = QImage(dimension, dimension, QImage.Format_RGB32)

        cache: dict[tuple[int, int], int] = {}
        terrain, elevation = game_map.terrain, game_map.elevation
        for y in range(dimension):
            row = y * dimension
            for x in range(dimension):
                index = row + x
                if index >= len(terrain):
                    continue
                key = (terrain[index], elevation[index])
                value = cache.get(key)
                if value is None:
                    value = QColor(terrain_color(key[0], key[1])).rgb()
                    cache[key] = value
                image.setPixel(x, y, value)
        return image.scaled(
            dimension * TILE_BLOWUP, dimension * TILE_BLOWUP,
            Qt.IgnoreAspectRatio, Qt.FastTransformation,
        )

    # -- projection -----------------------------------------------------
    def _geometry(self) -> tuple[float, float, float]:
        """Scale and origin that fit the diamond into the widget."""
        dimension = self.playback.dimension if self.playback else 120
        width, height = self.width() - 16, self.height() - 16
        scale = min(width / (2 * dimension), height / dimension)
        scale = max(scale, 0.1)
        return scale, self.width() / 2, (self.height() - dimension * scale) / 2

    def _project(self, x: float, y: float) -> QPointF:
        scale, origin_x, origin_y = self._geometry()
        return QPointF(
            (x - y) * scale + origin_x,
            (x + y) * scale * 0.5 + origin_y,
        )

    # -- painting -------------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(theme.PANEL))

        if self.playback is None:
            painter.setPen(QColor(theme.TEXT_MUTED))
            painter.drawText(self.rect(), Qt.AlignCenter, "No replay loaded")
            painter.end()
            return

        scale, origin_x, origin_y = self._geometry()
        dimension = self.playback.dimension

        if self._terrain is not None:
            painter.save()
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
            step = scale / TILE_BLOWUP
            painter.setTransform(QTransform(
                step, step * 0.5, -step, step * 0.5, origin_x, origin_y
            ))
            painter.drawImage(0, 0, self._terrain)
            painter.restore()
        else:
            outline = QPolygonF([
                self._project(0, 0), self._project(dimension, 0),
                self._project(dimension, dimension), self._project(0, dimension),
            ])
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#181c23"))
            painter.drawPolygon(outline)
            painter.setPen(QColor(theme.TEXT_MUTED))
            painter.drawText(
                QRectF(0, origin_y + dimension * scale * 0.5 - 10, self.width(), 20),
                Qt.AlignCenter,
                "Terrain unavailable for this replay — showing commands only",
            )

        snapshot = self.snapshot
        if snapshot is None:
            painter.end()
            return

        if self.show_resources:
            self._draw_resources(painter, scale)
        if self.show_buildings:
            self._draw_buildings(painter, snapshot, scale)
        if self.show_activity:
            self._draw_activity(painter, snapshot, scale)
        self._draw_starts(painter, scale)
        if self.show_cameras:
            self._draw_cameras(painter, snapshot, scale)
        self._draw_hud(painter, snapshot)
        painter.end()

    def _draw_hud(self, painter: QPainter, snapshot) -> None:
        """Clock and per-player building counts, in the corner the map leaves free."""
        painter.setPen(QColor(theme.TEXT))
        clock_font = QFont(self.font().family(), 20)
        clock_font.setBold(True)
        painter.setFont(clock_font)
        painter.drawText(QRectF(14, 8, 220, 30), Qt.AlignLeft | Qt.AlignVCenter,
                         format_time(snapshot.time_ms))

        counts: dict[int, int] = {}
        for building in snapshot.buildings:
            counts[building.player_number] = counts.get(building.player_number, 0) + 1

        painter.setFont(QFont(self.font().family(), 10))
        y = 44.0
        for number in sorted(self._colors):
            colour = QColor(self._colors[number])
            painter.setPen(Qt.NoPen)
            painter.setBrush(colour)
            painter.drawEllipse(QRectF(16, y + 3, 9, 9))
            painter.setPen(QColor(theme.TEXT_MUTED))
            name = self._names.get(number, f"Player {number}")
            painter.drawText(
                QRectF(32, y, 260, 16), Qt.AlignLeft | Qt.AlignVCenter,
                f"{name} — {counts.get(number, 0)} buildings",
            )
            y += 19

    def _draw_resources(self, painter: QPainter, scale: float) -> None:
        radius = max(1.3, scale * 0.55)
        painter.setPen(Qt.NoPen)
        for item in self.playback.resources:
            colour = QColor(RESOURCE_COLORS.get(item.kind, "#888888"))
            colour.setAlpha(205)
            painter.setBrush(colour)
            painter.drawEllipse(self._project(item.x, item.y), radius, radius)

    def _draw_buildings(self, painter: QPainter, snapshot, scale: float) -> None:
        size = max(2.0, scale * 1.15)
        for building in snapshot.buildings:
            colour = QColor(self._colors.get(building.player_number, "#dddddd"))
            centre = self._project(building.x, building.y)
            diamond = QPolygonF([
                QPointF(centre.x(), centre.y() - size * 0.6),
                QPointF(centre.x() + size, centre.y()),
                QPointF(centre.x(), centre.y() + size * 0.6),
                QPointF(centre.x() - size, centre.y()),
            ])
            painter.setPen(QPen(colour.darker(160), 0.8))
            painter.setBrush(colour)
            painter.drawPolygon(diamond)

    def _draw_activity(self, painter: QPainter, snapshot, scale: float) -> None:
        painter.setPen(Qt.NoPen)
        for item in snapshot.activity:
            if item.kind == "build":
                continue  # already drawn as a building
            base = ACTIVITY_COLORS.get(item.kind) or self._colors.get(
                item.player_number, "#ffffff"
            )
            colour = QColor(base)
            colour.setAlpha(int(40 + 180 * item.freshness))
            radius = max(1.5, scale * (1.5 if item.kind == "attack" else 0.8))
            radius *= 0.6 + 0.4 * item.freshness
            painter.setBrush(colour)
            painter.drawEllipse(self._project(item.x, item.y), radius, radius)

    def _draw_starts(self, painter: QPainter, scale: float) -> None:
        size = max(4.0, scale * 2.4)
        for number, (x, y) in self.playback.start_positions.items():
            colour = QColor(self._colors.get(number, "#ffffff"))
            centre = self._project(x, y)
            painter.setPen(QPen(colour.lighter(140), 1.6))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(centre, size, size * 0.62)

    def _draw_cameras(self, painter: QPainter, snapshot, scale: float) -> None:
        for number, (x, y) in snapshot.cameras.items():
            colour = QColor(self._colors.get(number, "#ffffff"))
            # A screen covers roughly this much of the map at default zoom.
            half_w, half_h = 13.0, 9.0
            corners = QPolygonF([
                self._project(x - half_w, y - half_h),
                self._project(x + half_w, y - half_h),
                self._project(x + half_w, y + half_h),
                self._project(x - half_w, y + half_h),
            ])
            pen = QPen(colour.lighter(150), 1.6, Qt.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPolygon(corners)


class PlaybackView(QWidget):
    """Map canvas plus transport controls."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.replay = None
        self.playback: Playback | None = None
        self._playing = False
        self._time_ms = 0
        self.setFocusPolicy(Qt.StrongFocus)

        self.timer = QTimer(self)
        self.timer.setInterval(FRAME_MS)
        self.timer.timeout.connect(self._tick)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        self.canvas = MapCanvas()
        card = Card("Match playback")
        card.add(self.canvas, 1)
        layout.addWidget(card, 1)
        layout.addWidget(self._build_transport())
        layout.addWidget(self._build_legend())

    # -- controls -------------------------------------------------------
    def _build_transport(self) -> QWidget:
        row = QHBoxLayout()
        row.setSpacing(10)

        self.play_button = QPushButton("▶  Play")
        self.play_button.setObjectName("Primary")
        self.play_button.setFixedWidth(110)
        self.play_button.clicked.connect(self.toggle_play)
        row.addWidget(self.play_button)

        self.restart_button = QPushButton("⏮")
        self.restart_button.setFixedWidth(42)
        self.restart_button.setToolTip("Back to the start")
        self.restart_button.clicked.connect(lambda: self.set_time(0))
        row.addWidget(self.restart_button)

        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.sliderMoved.connect(self._scrubbed)
        self.slider.sliderPressed.connect(self.pause)
        row.addWidget(self.slider, 1)

        self.time_label = QLabel("0:00 / 0:00")
        self.time_label.setMinimumWidth(110)
        self.time_label.setAlignment(Qt.AlignCenter)
        font = QFont()
        font.setBold(True)
        self.time_label.setFont(font)
        row.addWidget(self.time_label)

        self.speed_box = QComboBox()
        for label, _ in SPEEDS:
            self.speed_box.addItem(label)
        self.speed_box.setCurrentIndex(2)
        self.speed_box.setFixedWidth(70)
        row.addWidget(self.speed_box)

        bar = QWidget()
        bar.setLayout(row)
        return bar

    def _build_legend(self) -> QWidget:
        row = QHBoxLayout()
        row.setSpacing(14)

        self.toggles = {}
        for key, label in (
            ("buildings", "Buildings"), ("activity", "Activity"),
            ("resources", "Resources"), ("cameras", "Camera"),
        ):
            box = QCheckBox(label)
            box.setChecked(True)
            box.stateChanged.connect(self._apply_toggles)
            row.addWidget(box)
            self.toggles[key] = box

        row.addSpacing(10)
        self.players_box = QWidget()
        self.players_layout = QHBoxLayout(self.players_box)
        self.players_layout.setContentsMargins(0, 0, 0, 0)
        self.players_layout.setSpacing(12)
        row.addWidget(self.players_box)
        row.addStretch(1)

        self.note = QLabel("")
        self.note.setObjectName("Muted")
        row.addWidget(self.note)

        bar = QWidget()
        bar.setLayout(row)
        return bar

    def _apply_toggles(self) -> None:
        self.canvas.show_buildings = self.toggles["buildings"].isChecked()
        self.canvas.show_activity = self.toggles["activity"].isChecked()
        self.canvas.show_resources = self.toggles["resources"].isChecked()
        self.canvas.show_cameras = self.toggles["cameras"].isChecked()
        self.canvas.update()

    # -- loading --------------------------------------------------------
    def load(self, replay, analyses) -> None:
        self.pause()
        self.replay = replay
        self.playback = Playback(replay)
        colors = {p.number: p.color_hex for p in replay.players}
        names = {p.number: p.display_name for p in replay.players}
        self.canvas.set_playback(self.playback, colors, names)

        while self.players_layout.count():
            item = self.players_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for player in replay.players:
            holder = QWidget()
            inner = QHBoxLayout(holder)
            inner.setContentsMargins(0, 0, 0, 0)
            inner.setSpacing(6)
            inner.addWidget(ColorSwatch(player.color_hex, 10))
            inner.addWidget(QLabel(player.display_name))
            self.players_layout.addWidget(holder)

        watched = ", ".join(
            (replay.player(n).display_name if replay.player(n) else f"Player {n}")
            for n in sorted(replay.camera_tracks)
        )
        notes = []
        if replay.map_data is None:
            notes.append("terrain unavailable for this replay")
        if watched:
            notes.append(f"camera follows {watched}")
        self.note.setText("  ·  ".join(notes))

        self.set_time(0)

    # -- transport ------------------------------------------------------
    def toggle_play(self) -> None:
        self.pause() if self._playing else self.play()

    def play(self) -> None:
        if self.playback is None:
            return
        if self._time_ms >= self.playback.duration_ms:
            self._time_ms = 0
        self._playing = True
        self.play_button.setText("❚❚  Pause")
        self.timer.start()

    def pause(self) -> None:
        self._playing = False
        self.play_button.setText("▶  Play")
        self.timer.stop()

    def _speed(self) -> int:
        return SPEEDS[max(0, self.speed_box.currentIndex())][1]

    def _tick(self) -> None:
        if self.playback is None:
            return
        self._time_ms += FRAME_MS * self._speed()
        if self._time_ms >= self.playback.duration_ms:
            self._time_ms = self.playback.duration_ms
            self.pause()
        self.set_time(self._time_ms)

    def _scrubbed(self, value: int) -> None:
        if self.playback is None:
            return
        self.set_time(int(self.playback.duration_ms * value / 1000))

    def set_time(self, time_ms: int) -> None:
        if self.playback is None:
            return
        self._time_ms = max(0, min(int(time_ms), self.playback.duration_ms))
        self.canvas.set_snapshot(
            self.playback.snapshot(self._time_ms, DEFAULT_TRAIL_MS)
        )
        if not self.slider.isSliderDown():
            self.slider.blockSignals(True)
            self.slider.setValue(
                int(1000 * self._time_ms / max(1, self.playback.duration_ms))
            )
            self.slider.blockSignals(False)
        self.time_label.setText(
            f"{format_time(self._time_ms)} / {format_time(self.playback.duration_ms)}"
        )

    def keyPressEvent(self, event) -> None:  # noqa: N802
        """Space plays and pauses; the arrow keys step ten seconds."""
        key = event.key()
        if key == Qt.Key_Space:
            self.toggle_play()
        elif key == Qt.Key_Left:
            self.set_time(self._time_ms - 10_000)
        elif key == Qt.Key_Right:
            self.set_time(self._time_ms + 10_000)
        elif key == Qt.Key_Home:
            self.set_time(0)
        elif key == Qt.Key_End and self.playback is not None:
            self.set_time(self.playback.duration_ms)
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.setFocus(Qt.OtherFocusReason)

    def hideEvent(self, event) -> None:  # noqa: N802
        """Stop advancing when the tab is not on screen."""
        self.pause()
        super().hideEvent(event)
