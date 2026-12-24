"""Lightweight charts drawn with QPainter.

Deliberately dependency-free: the application should stay installable with
nothing heavier than PySide6, and these three chart types are all it needs.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import theme


@dataclass
class Series:
    """One player's line on a chart."""

    label: str
    color: str
    values: list[float] = field(default_factory=list)
    markers: list[tuple[float, str]] = field(default_factory=list)


class _ChartBase(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(220)

    def _painter(self) -> QPainter:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(theme.PANEL))
        return painter

    def _draw_empty(self, painter: QPainter, message: str) -> None:
        painter.setPen(QColor(theme.TEXT_MUTED))
        painter.drawText(self.rect(), Qt.AlignCenter, message)


class LineChart(_ChartBase):
    """Per-minute series with optional vertical event markers."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.series: list[Series] = []
        self.y_label = ""
        self.x_label = "Game time (minutes)"
        self.setMinimumHeight(260)

    def set_series(self, series: list[Series], y_label: str = "") -> None:
        self.series = series
        self.y_label = y_label
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt naming
        painter = self._painter()
        if not self.series or not any(s.values for s in self.series):
            self._draw_empty(painter, "No action data in this replay")
            painter.end()
            return

        metrics = QFontMetrics(self.font())
        left, right = 52, 16
        top, bottom = 34, 44
        plot = QRectF(
            left, top,
            max(10.0, self.width() - left - right),
            max(10.0, self.height() - top - bottom),
        )

        length = max(len(s.values) for s in self.series)
        peak = max((max(s.values) for s in self.series if s.values), default=1)
        peak = max(peak, 1)
        # Round the axis up to something readable.
        step = 10 ** max(0, len(str(int(peak))) - 2)
        axis_max = ((int(peak) // (step * 5)) + 1) * step * 5

        # Horizontal grid and y ticks.
        painter.setFont(QFont(self.font().family(), 9))
        for i in range(6):
            ratio = i / 5
            y = plot.bottom() - ratio * plot.height()
            painter.setPen(QPen(QColor(theme.GRID), 1))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(QColor(theme.TEXT_MUTED))
            painter.drawText(
                QRectF(0, y - 9, left - 8, 18),
                Qt.AlignRight | Qt.AlignVCenter,
                str(int(axis_max * ratio)),
            )

        # X ticks every whole number of minutes, thinned to fit.
        tick = max(1, int(length / max(1, plot.width() / 56)))
        for minute in range(0, length, tick):
            x = plot.left() + (minute / max(1, length - 1)) * plot.width()
            painter.setPen(QColor(theme.TEXT_MUTED))
            painter.drawText(
                QRectF(x - 20, plot.bottom() + 4, 40, 16),
                Qt.AlignCenter, str(minute),
            )

        painter.setPen(QColor(theme.TEXT_MUTED))
        painter.drawText(
            QRectF(plot.left(), self.height() - 20, plot.width(), 16),
            Qt.AlignCenter, self.x_label,
        )
        if self.y_label:
            painter.save()
            painter.translate(14, plot.center().y())
            painter.rotate(-90)
            painter.drawText(QRectF(-80, -10, 160, 20), Qt.AlignCenter, self.y_label)
            painter.restore()

        def point(index: int, value: float) -> QPointF:
            x = plot.left() + (index / max(1, length - 1)) * plot.width()
            y = plot.bottom() - (value / axis_max) * plot.height()
            return QPointF(x, y)

        # Event markers behind the lines.
        for series in self.series:
            colour = QColor(series.color)
            for minute, label in series.markers:
                if minute > length:
                    continue
                x = plot.left() + (minute / max(1, length - 1)) * plot.width()
                pen = QPen(colour.darker(115), 1, Qt.DashLine)
                painter.setPen(pen)
                painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
                painter.setPen(colour.lighter(110))
                painter.drawText(QRectF(x + 3, plot.top() - 16, 60, 14),
                                 Qt.AlignLeft | Qt.AlignVCenter, label)

        # Filled lines.
        for series in self.series:
            if not series.values:
                continue
            colour = QColor(series.color)
            path = QPainterPath()
            for index, value in enumerate(series.values):
                position = point(index, value)
                if index == 0:
                    path.moveTo(position)
                else:
                    path.lineTo(position)

            fill = QPainterPath(path)
            fill.lineTo(point(len(series.values) - 1, 0))
            fill.lineTo(point(0, 0))
            fill.closeSubpath()
            translucent = QColor(colour)
            translucent.setAlpha(42)
            painter.fillPath(fill, translucent)

            painter.setPen(QPen(colour, 2))
            painter.drawPath(path)

        # Legend.
        x = plot.left()
        painter.setFont(QFont(self.font().family(), 9))
        for series in self.series:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(series.color))
            painter.drawEllipse(QRectF(x, 10, 8, 8))
            painter.setPen(QColor(theme.TEXT))
            text_width = metrics.horizontalAdvance(series.label)
            painter.drawText(QRectF(x + 13, 4, text_width + 10, 18),
                             Qt.AlignLeft | Qt.AlignVCenter, series.label)
            x += text_width + 34
        painter.end()


class BarBreakdown(_ChartBase):
    """Grouped horizontal bars - one row per category, one bar per player."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.rows: list[str] = []
        self.series: list[Series] = []
        self.setMinimumHeight(200)

    def set_data(self, rows: list[str], series: list[Series]) -> None:
        self.rows = rows
        self.series = series
        self.setMinimumHeight(max(160, 30 + len(rows) * (14 * max(1, len(series)) + 14)))
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = self._painter()
        if not self.rows or not self.series:
            self._draw_empty(painter, "Nothing to compare")
            painter.end()
            return

        metrics = QFontMetrics(self.font())
        label_width = min(
            190, max(metrics.horizontalAdvance(r) for r in self.rows) + 16
        )
        left = 12 + label_width
        right = 56
        plot_width = max(10.0, self.width() - left - right)
        peak = max(
            (max(s.values) if s.values else 0 for s in self.series), default=1
        ) or 1

        bar_height = 13
        gap = 3
        group_height = len(self.series) * (bar_height + gap) + 12
        y = 10.0
        for index, row in enumerate(self.rows):
            painter.setPen(QColor(theme.TEXT_MUTED))
            painter.drawText(
                QRectF(10, y, label_width - 8, group_height - 12),
                Qt.AlignRight | Qt.AlignVCenter, row,
            )
            inner = y
            for series in self.series:
                value = series.values[index] if index < len(series.values) else 0
                width = (value / peak) * plot_width
                colour = QColor(series.color)
                track = QColor(theme.PANEL_ALT)
                painter.setPen(Qt.NoPen)
                painter.setBrush(track)
                painter.drawRoundedRect(
                    QRectF(left, inner, plot_width, bar_height), 3, 3
                )
                painter.setBrush(colour)
                painter.drawRoundedRect(
                    QRectF(left, inner, max(2.0, width), bar_height), 3, 3
                )
                painter.setPen(QColor(theme.TEXT))
                painter.drawText(
                    QRectF(left + plot_width + 8, inner, right - 10, bar_height),
                    Qt.AlignLeft | Qt.AlignVCenter, f"{int(value):,}",
                )
                inner += bar_height + gap
            y += group_height
        painter.end()


class MapPlot(_ChartBase):
    """Scatter of placements on the map grid, coloured by player."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.points: list[tuple[float, float, str, float, str]] = []
        self.dimension = 120
        self.setMinimumHeight(320)

    def set_points(
        self,
        points: list[tuple[float, float, str, float, str]],
        dimension: int | None,
    ) -> None:
        """``points`` is (x, y, colour, 0..1 progress, kind)."""
        self.points = points
        self.dimension = dimension or 120
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = self._painter()
        if not self.points:
            self._draw_empty(painter, "No placements recorded in this replay")
            painter.end()
            return

        side = min(self.width(), self.height()) - 28
        origin_x = (self.width() - side) / 2
        origin_y = (self.height() - side) / 2
        board = QRectF(origin_x, origin_y, side, side)

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#191d24"))
        painter.drawRoundedRect(board, 8, 8)
        painter.setPen(QPen(QColor("#333c4b"), 1))
        for i in range(1, 8):
            offset = side * i / 8
            painter.drawLine(QPointF(board.left() + offset, board.top()),
                             QPointF(board.left() + offset, board.bottom()))
            painter.drawLine(QPointF(board.left(), board.top() + offset),
                             QPointF(board.right(), board.top() + offset))
        # No brush here: the board is already filled, and re-filling it would
        # paint over the grid we just drew.
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(theme.BORDER), 1))
        painter.drawRoundedRect(board, 8, 8)

        extent = float(self.dimension or 120)
        for x, y, colour, progress, kind in self.points:
            px = board.left() + (x / extent) * side
            py = board.top() + (y / extent) * side
            tone = QColor(colour)
            # Earlier placements are dimmer, later ones brighter.
            tone.setAlpha(int(90 + 150 * max(0.0, min(1.0, progress))))
            painter.setPen(Qt.NoPen)
            painter.setBrush(tone)
            if kind == "attack":
                size = 7.0
                path = QPainterPath()
                path.moveTo(px, py - size)
                path.lineTo(px + size, py)
                path.lineTo(px, py + size)
                path.lineTo(px - size, py)
                path.closeSubpath()
                painter.fillPath(path, tone)
            else:
                size = 4.5 if kind == "build" else 3.0
                painter.drawEllipse(QPointF(px, py), size, size)
        painter.end()
