"""The bird's-eye playback: watch the match unfold on the real map."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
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
from .hud import PlayerBar
from .widgets import Card, ColorSwatch

# The terrain grid is one pixel per tile; blow it up with hard edges before
# rotating so tiles stay crisp instead of smearing into each other.
TILE_BLOWUP = 4

FRAME_MS = 33
SPEEDS = [("1x", 1), ("2x", 2), ("4x", 4), ("8x", 8), ("16x", 16), ("32x", 32)]

# Zoom of 1 shows the whole map; the game's own view is nearer this maximum.
MAX_ZOOM = 10.0
ZOOM_STEP = 1.25

# How far back the step buttons jump.
STEP_SMALL_MS = 10_000
STEP_LARGE_MS = 30_000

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

    zoom_changed = Signal(float)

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
        # View state: zoom of 1 fits the whole map, focus is the map square
        # sitting at the centre of the widget.
        self.zoom = 1.0
        self.focus: tuple[float, float] = (60.0, 60.0)
        self.follow_player: int | None = None
        self._drag_from = None
        self.setMouseTracking(True)
        self.setCursor(Qt.OpenHandCursor)

    # -- data -----------------------------------------------------------
    def set_playback(self, playback: Playback | None, colors: dict[int, str],
                     names: dict[int, str] | None = None) -> None:
        self.playback = playback
        self._colors = colors
        self._names = names or {}
        self._terrain = self._build_terrain(playback)
        self.snapshot = playback.snapshot(0) if playback else None
        self.reset_view()
        self.update()

    def reset_view(self) -> None:
        """Back to the whole map, centred."""
        dimension = self.playback.dimension if self.playback else 120
        self.zoom = 1.0
        self.focus = (dimension / 2, dimension / 2)
        self.follow_player = None
        self.update()
        self.zoom_changed.emit(self.zoom)

    def set_zoom(self, zoom: float, anchor: QPointF | None = None) -> None:
        """Zoom, keeping whatever is under ``anchor`` where it is."""
        zoom = max(1.0, min(float(zoom), MAX_ZOOM))
        if abs(zoom - self.zoom) < 1e-6:
            return
        before = self._unproject(anchor) if anchor is not None else None
        self.zoom = zoom
        if before is not None:
            after = self._unproject(anchor)
            self.focus = (
                self.focus[0] + (before[0] - after[0]),
                self.focus[1] + (before[1] - after[1]),
            )
        self._clamp_focus()
        self.update()
        self.zoom_changed.emit(self.zoom)

    def _clamp_focus(self) -> None:
        dimension = self.playback.dimension if self.playback else 120
        margin = dimension * 0.08
        self.focus = (
            max(-margin, min(self.focus[0], dimension + margin)),
            max(-margin, min(self.focus[1], dimension + margin)),
        )

    def set_snapshot(self, snapshot) -> None:
        self.snapshot = snapshot
        if self.follow_player is not None:
            position = snapshot.cameras.get(self.follow_player) if snapshot else None
            if position is not None:
                self.focus = position
                self._clamp_focus()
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
        """Scale and origin for the current zoom and focus."""
        dimension = self.playback.dimension if self.playback else 120
        width, height = self.width() - 16, self.height() - 16
        base = min(width / (2 * dimension), height / dimension)
        scale = max(base * self.zoom, 0.05)
        focus_x, focus_y = self.focus
        origin_x = self.width() / 2 - (focus_x - focus_y) * scale
        origin_y = self.height() / 2 - (focus_x + focus_y) * scale * 0.5
        return scale, origin_x, origin_y

    def _project(self, x: float, y: float) -> QPointF:
        scale, origin_x, origin_y = self._geometry()
        return QPointF(
            (x - y) * scale + origin_x,
            (x + y) * scale * 0.5 + origin_y,
        )

    def _unproject(self, point: QPointF) -> tuple[float, float]:
        """Screen point back to map coordinates."""
        scale, origin_x, origin_y = self._geometry()
        difference = (point.x() - origin_x) / scale
        total = 2 * (point.y() - origin_y) / scale
        return (difference + total) / 2, (total - difference) / 2

    # -- mouse ----------------------------------------------------------
    def wheelEvent(self, event) -> None:  # noqa: N802
        if self.playback is None:
            return
        steps = event.angleDelta().y() / 120.0
        if steps:
            self.follow_player = None
            self.set_zoom(self.zoom * (ZOOM_STEP ** steps), event.position())
        event.accept()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._drag_from = event.position()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_from is None:
            return
        scale, _, _ = self._geometry()
        delta = event.position() - self._drag_from
        self._drag_from = event.position()
        difference = -delta.x() / scale
        total = -2 * delta.y() / scale
        self.follow_player = None
        self.focus = (
            self.focus[0] + (difference + total) / 2,
            self.focus[1] + (total - difference) / 2,
        )
        self._clamp_focus()
        self.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_from = None
        self.setCursor(Qt.OpenHandCursor)
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.reset_view()
        event.accept()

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
        """The match clock. Per-player counters live in the panels above."""
        text = format_time(snapshot.time_ms)
        box = QRectF(12, 8, 132, 36)
        backing = QColor(theme.BACKGROUND)
        backing.setAlpha(168)
        painter.setPen(Qt.NoPen)
        painter.setBrush(backing)
        painter.drawRoundedRect(box, 6, 6)

        clock_font = QFont(self.font().family(), 19)
        clock_font.setBold(True)
        painter.setFont(clock_font)
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(box, Qt.AlignCenter, text)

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
        self._direction = 1
        self._time_ms = 0
        self.setFocusPolicy(Qt.StrongFocus)

        self.timer = QTimer(self)
        self.timer.setInterval(FRAME_MS)
        self.timer.timeout.connect(self._tick)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        self.player_bar = PlayerBar()
        layout.addWidget(self.player_bar)

        self.canvas = MapCanvas()
        self.canvas.zoom_changed.connect(self._zoom_changed)
        card = Card("Match playback")
        card.add(self.canvas, 1)
        layout.addWidget(card, 1)
        layout.addWidget(self._build_transport())
        layout.addWidget(self._build_legend())

    # -- controls -------------------------------------------------------
    def _build_transport(self) -> QWidget:
        row = QHBoxLayout()
        row.setSpacing(6)

        def button(text: str, tip: str, handler, width: int = 44) -> QPushButton:
            widget = QPushButton(text)
            widget.setToolTip(tip)
            widget.setFixedWidth(width)
            widget.clicked.connect(handler)
            row.addWidget(widget)
            return widget

        button("⏮", "Back to the start (Home)", lambda: self.set_time(0))
        button("◀◀", f"Back {STEP_LARGE_MS // 1000} seconds",
               lambda: self.step(-STEP_LARGE_MS))
        button("◀", f"Back {STEP_SMALL_MS // 1000} seconds (Left arrow)",
               lambda: self.step(-STEP_SMALL_MS))

        self.reverse_button = QPushButton("◀  Rewind")
        self.reverse_button.setToolTip("Play backwards (R)")
        self.reverse_button.setFixedWidth(104)
        self.reverse_button.clicked.connect(self.toggle_rewind)
        row.addWidget(self.reverse_button)

        self.play_button = QPushButton("▶  Play")
        self.play_button.setObjectName("Primary")
        self.play_button.setFixedWidth(104)
        self.play_button.clicked.connect(self.toggle_play)
        row.addWidget(self.play_button)

        button("▶", f"Forward {STEP_SMALL_MS // 1000} seconds (Right arrow)",
               lambda: self.step(STEP_SMALL_MS))
        button("▶▶", f"Forward {STEP_LARGE_MS // 1000} seconds",
               lambda: self.step(STEP_LARGE_MS))
        button("⏭", "Jump to the end (End)",
               lambda: self.set_time(self.playback.duration_ms if self.playback else 0))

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
        self.speed_box.setFixedWidth(68)
        self.speed_box.setToolTip("Playback speed")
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

        row.addSpacing(14)
        row.addWidget(QLabel("Follow"))
        self.follow_box = QComboBox()
        self.follow_box.setFixedWidth(150)
        self.follow_box.setToolTip(
            "Lock the view to a player's camera, as they saw the game"
        )
        self.follow_box.currentIndexChanged.connect(self._follow_changed)
        row.addWidget(self.follow_box)

        self.zoom_label = QLabel("Zoom 1.0x")
        self.zoom_label.setObjectName("Muted")
        self.zoom_label.setToolTip("Scroll to zoom, drag to pan, double-click to reset")
        row.addWidget(self.zoom_label)

        reset = QPushButton("Reset view")
        reset.clicked.connect(self._reset_view)
        row.addWidget(reset)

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
        self.player_bar.set_players(replay.players)

        self.follow_box.blockSignals(True)
        self.follow_box.clear()
        self.follow_box.addItem("Whole map", None)
        for number in sorted(replay.camera_tracks):
            player = replay.player(number)
            if player is not None:
                self.follow_box.addItem(player.display_name, number)
        self.follow_box.setEnabled(self.follow_box.count() > 1)
        self.follow_box.blockSignals(False)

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
    def _zoom_changed(self, zoom: float) -> None:
        self.zoom_label.setText(f"Zoom {zoom:.1f}x")
        if self.canvas.follow_player is None and self.follow_box.currentIndex() != 0:
            self.follow_box.blockSignals(True)
            self.follow_box.setCurrentIndex(0)
            self.follow_box.blockSignals(False)

    def _follow_changed(self) -> None:
        number = self.follow_box.currentData()
        if number is None:
            self.canvas.reset_view()
        else:
            # Set the target first: zooming emits a signal that clears it.
            self.canvas.follow_player = number
            # Zoom in far enough that following actually shows a fight.
            self.canvas.set_zoom(max(self.canvas.zoom, 3.0))
            self.canvas.follow_player = number
            self.set_time(self._time_ms)
        self.zoom_label.setText(f"Zoom {self.canvas.zoom:.1f}x")

    def _reset_view(self) -> None:
        self.canvas.reset_view()
        self.follow_box.setCurrentIndex(0)
        self.zoom_label.setText("Zoom 1.0x")

    def step(self, delta_ms: int) -> None:
        """Jump by a fixed amount, pausing first so the jump sticks."""
        self.pause()
        self.set_time(self._time_ms + delta_ms)

    def toggle_play(self) -> None:
        if self._playing and self._direction > 0:
            self.pause()
        else:
            self.play()

    def toggle_rewind(self) -> None:
        if self._playing and self._direction < 0:
            self.pause()
        else:
            self.play(direction=-1)

    def play(self, direction: int = 1) -> None:
        if self.playback is None:
            return
        self._direction = 1 if direction >= 0 else -1
        if self._direction > 0 and self._time_ms >= self.playback.duration_ms:
            self._time_ms = 0
        if self._direction < 0 and self._time_ms <= 0:
            self._time_ms = self.playback.duration_ms
        self._playing = True
        self._refresh_transport()
        self.timer.start()

    def pause(self) -> None:
        self._playing = False
        self._refresh_transport()
        self.timer.stop()

    def _refresh_transport(self) -> None:
        forward = self._playing and self._direction > 0
        backward = self._playing and self._direction < 0
        self.play_button.setText("❚❚  Pause" if forward else "▶  Play")
        self.reverse_button.setText("❚❚  Pause" if backward else "◀  Rewind")

    def _speed(self) -> int:
        return SPEEDS[max(0, self.speed_box.currentIndex())][1]

    def _tick(self) -> None:
        if self.playback is None:
            return
        self._time_ms += FRAME_MS * self._speed() * self._direction
        if self._time_ms >= self.playback.duration_ms:
            self._time_ms = self.playback.duration_ms
            self.pause()
        elif self._time_ms <= 0:
            self._time_ms = 0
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
        snapshot = self.playback.snapshot(self._time_ms, DEFAULT_TRAIL_MS)
        self.canvas.set_snapshot(snapshot)
        self.player_bar.update_states(snapshot.players)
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
        elif key == Qt.Key_R:
            self.toggle_rewind()
        elif key == Qt.Key_Left:
            self.step(-STEP_SMALL_MS)
        elif key == Qt.Key_Right:
            self.step(STEP_SMALL_MS)
        elif key in (Qt.Key_Plus, Qt.Key_Equal):
            self.canvas.set_zoom(self.canvas.zoom * ZOOM_STEP)
            self._zoom_changed(self.canvas.zoom)
        elif key == Qt.Key_Minus:
            self.canvas.set_zoom(self.canvas.zoom / ZOOM_STEP)
            self._zoom_changed(self.canvas.zoom)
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
