"""Reconstruct what the map looked like at any moment of the match.

What this can and cannot do
---------------------------
A replay is a command log. The game can replay it faithfully because it re-runs
its own simulation; we cannot, short of reimplementing Age of Empires II. So
there is no honest way to say where every unit stood at minute twelve.

What the file *does* support exactly is this:

* the terrain, and every object that existed when the game started;
* every building the moment its placement was ordered;
* every command that named a square of the map, with its time and owner;
* the camera position of whoever recorded the replay.

Put together that gives a truthful bird's-eye view of a match unfolding -- bases
growing, fighting flaring up in one corner, a player's attention moving -- with
nothing invented. Units are shown as the orders that moved them, not as
simulated positions.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field

from .gamemap import MapObject
from .model import BUILD, WALL, Replay

# How long a command stays visible on the map after it was issued.
DEFAULT_TRAIL_MS = 25_000


@dataclass
class PlacedBuilding:
    """A building, from the moment its placement was ordered."""

    time_ms: int
    player_number: int
    x: float
    y: float
    name: str


@dataclass
class Activity:
    """A command that named a map square, with how stale it now is."""

    x: float
    y: float
    player_number: int
    kind: str
    freshness: float  # 1.0 when just issued, falling to 0.0 as it ages


@dataclass
class Snapshot:
    """Everything to draw for one instant."""

    time_ms: int
    buildings: list[PlacedBuilding] = field(default_factory=list)
    activity: list[Activity] = field(default_factory=list)
    cameras: dict[int, tuple[float, float]] = field(default_factory=dict)


class Playback:
    """Indexes a replay so any instant can be looked up cheaply.

    Everything is precomputed and sorted once, so scrubbing the timeline stays
    responsive even on a long match with tens of thousands of commands.
    """

    def __init__(self, replay: Replay) -> None:
        self.replay = replay
        self.duration_ms = max(1, replay.duration_ms)
        self.map_data = replay.map_data
        self.dimension = (
            replay.map_data.game_map.dimension if replay.map_data
            else (replay.map_dimension or 120)
        )
        self.player_numbers = [p.number for p in replay.players]

        buildings = sorted(
            (
                PlacedBuilding(e.time_ms, e.player_number, float(e.x), float(e.y),
                               e.name)
                for e in replay.events
                if e.kind in (BUILD, WALL) and e.x is not None and e.y is not None
            ),
            key=lambda b: b.time_ms,
        )
        self._buildings = buildings
        self._building_times = [b.time_ms for b in buildings]

        moves = sorted(replay.movements, key=lambda m: m[0])
        self._moves = moves
        self._move_times = [m[0] for m in moves]

        self._cameras = {
            number: sorted(track, key=lambda s: s[0])
            for number, track in replay.camera_tracks.items()
        }
        self._camera_times = {
            number: [s[0] for s in track] for number, track in self._cameras.items()
        }

    # -- static layers --------------------------------------------------
    @property
    def resources(self) -> list[MapObject]:
        """Gold, stone, berries and animals as they were at the start."""
        if not self.map_data:
            return []
        return self.map_data.of_kind("gold", "stone", "berry", "animal", "fish")

    @property
    def start_positions(self) -> dict[int, tuple[float, float]]:
        if not self.map_data:
            return {}
        return {
            number: position
            for number, position in self.map_data.start_positions.items()
            if number in self.player_numbers
        }

    # -- time lookup ----------------------------------------------------
    def snapshot(self, time_ms: int, trail_ms: int = DEFAULT_TRAIL_MS) -> Snapshot:
        """The state of the board at ``time_ms``."""
        time_ms = max(0, min(int(time_ms), self.duration_ms))

        placed = self._buildings[:bisect_right(self._building_times, time_ms)]

        start = bisect_left(self._move_times, time_ms - trail_ms)
        end = bisect_right(self._move_times, time_ms)
        span = max(1, trail_ms)
        activity = [
            Activity(
                x=x, y=y, player_number=number, kind=kind,
                freshness=max(0.0, 1.0 - (time_ms - when) / span),
            )
            for when, number, x, y, kind in self._moves[start:end]
        ]

        cameras: dict[int, tuple[float, float]] = {}
        for number, times in self._camera_times.items():
            index = bisect_right(times, time_ms) - 1
            if index >= 0:
                _, x, y = self._cameras[number][index]
                cameras[number] = (x, y)

        return Snapshot(time_ms=time_ms, buildings=placed, activity=activity,
                        cameras=cameras)

    def building_count_at(self, time_ms: int) -> dict[int, int]:
        """How many buildings each player had ordered by ``time_ms``."""
        counts: dict[int, int] = {}
        for building in self._buildings[:bisect_right(self._building_times, time_ms)]:
            counts[building.player_number] = counts.get(building.player_number, 0) + 1
        return counts
