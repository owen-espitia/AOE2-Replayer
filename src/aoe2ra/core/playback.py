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

from . import reference as ref
from .gamemap import MapObject
from .model import AGE, BUILD, QUEUE, RESEARCH, WALL, Replay

# How long a command stays visible on the map after it was issued.
DEFAULT_TRAIL_MS = 25_000

# The ages, in order, as the game names them.
AGE_SEQUENCE = ["Dark Age", "Feudal Age", "Castle Age", "Imperial Age"]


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
class PlayerState:
    """What is known about one player at an instant.

    Every number here is a running total of orders issued, not a live count:
    the replay records that a villager was queued, never that it was trained,
    died or was deleted. The user interface labels them accordingly.
    """

    number: int
    age: str = "Dark Age"
    age_index: int = 0
    villagers_queued: int = 0
    military_queued: int = 0
    buildings: int = 0
    technologies: int = 0
    resigned: bool = False


@dataclass
class Snapshot:
    """Everything to draw for one instant."""

    time_ms: int
    buildings: list[PlacedBuilding] = field(default_factory=list)
    activity: list[Activity] = field(default_factory=list)
    cameras: dict[int, tuple[float, float]] = field(default_factory=dict)
    players: dict[int, PlayerState] = field(default_factory=dict)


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

        self._tracks = {n: self._build_tracks(replay, n) for n in self.player_numbers}
        self._ages = {n: self._build_ages(replay, n) for n in self.player_numbers}
        self._resigned = {
            p.number: p.resigned_at_ms for p in replay.players
            if p.resigned_at_ms is not None
        }

    @staticmethod
    def _build_tracks(replay: Replay, number: int) -> dict[str, tuple[list, list]]:
        """Cumulative totals per counter, so any instant is one bisect away."""
        buckets: dict[str, list[tuple[int, int]]] = {
            "villagers": [], "military": [], "buildings": [], "technologies": [],
        }
        for event in replay.events_for(number):
            if event.kind == QUEUE:
                key = "villagers" if ref.is_villager(event.object_id) else "military"
                buckets[key].append((event.time_ms, event.amount))
            elif event.kind in (BUILD, WALL):
                buckets["buildings"].append((event.time_ms, 1))
            elif event.kind == RESEARCH and event.object_id not in (101, 102, 103):
                buckets["technologies"].append((event.time_ms, 1))

        tracks: dict[str, tuple[list, list]] = {}
        for key, entries in buckets.items():
            entries.sort(key=lambda item: item[0])
            times, running, total = [], [], 0
            for when, amount in entries:
                total += amount
                times.append(when)
                running.append(total)
            tracks[key] = (times, running)
        return tracks

    @staticmethod
    def _build_ages(replay: Replay, number: int) -> list[int]:
        """The time each age was reached, as an index into AGE_SEQUENCE."""
        from .analysis import age_timings

        reached = [0]
        for timing in age_timings(replay, number):
            reached.append(timing.reached_ms if timing.reached_ms is not None else None)
        # Once an age is missing, every later one is too.
        out: list[int] = []
        for value in reached:
            if value is None:
                break
            out.append(value)
        return out

    def _count_at(self, number: int, key: str, time_ms: int) -> int:
        times, running = self._tracks.get(number, {}).get(key, ([], []))
        index = bisect_right(times, time_ms) - 1
        return running[index] if index >= 0 else 0

    def player_state(self, number: int, time_ms: int) -> PlayerState:
        """One player's running totals and current age at ``time_ms``."""
        reached = self._ages.get(number, [0])
        age_index = max(0, bisect_right(reached, time_ms) - 1)
        age_index = min(age_index, len(AGE_SEQUENCE) - 1)
        resigned_at = self._resigned.get(number)
        return PlayerState(
            number=number,
            age=AGE_SEQUENCE[age_index],
            age_index=age_index,
            villagers_queued=self._count_at(number, "villagers", time_ms),
            military_queued=self._count_at(number, "military", time_ms),
            buildings=self._count_at(number, "buildings", time_ms),
            technologies=self._count_at(number, "technologies", time_ms),
            resigned=resigned_at is not None and time_ms >= resigned_at,
        )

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

        return Snapshot(
            time_ms=time_ms, buildings=placed, activity=activity, cameras=cameras,
            players={n: self.player_state(n, time_ms) for n in self.player_numbers},
        )

    def building_count_at(self, time_ms: int) -> dict[int, int]:
        """How many buildings each player had ordered by ``time_ms``."""
        counts: dict[int, int] = {}
        for building in self._buildings[:bisect_right(self._building_times, time_ms)]:
            counts[building.player_number] = counts.get(building.player_number, 0) + 1
        return counts
