"""Derived statistics: APM, age timings, build orders and action mix.

A note on what these numbers mean. A replay is a command log, not a game state
dump, so everything here describes *what a player ordered*, not what actually
happened on the map. A queued unit may be cancelled; an ordered building may
never be finished. Timings taken from the command stream are therefore "when
the player clicked", which is what you want for reviewing decisions, but is not
the same as "when it completed". Where the game itself announces a completion
(age advances arrive as chat notifications) both numbers are kept.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import reference as ref
from .model import (
    AGE,
    BUILD,
    QUEUE,
    RESEARCH,
    RESIGN,
    WALL,
    Event,
    Player,
    Replay,
    format_time,
)
from .parser import ACTION_CATEGORIES

AGE_ORDER = ["Feudal Age", "Castle Age", "Imperial Age"]
AGE_TECH_IDS = {101: "Feudal Age", 102: "Castle Age", 103: "Imperial Age"}

# Buildings whose first placement says something about the opening.
OPENING_BUILDINGS = [
    "House", "Mill", "Lumber Camp", "Mining Camp", "Barracks", "Archery Range",
    "Stable", "Blacksmith", "Market", "Monastery", "Siege Workshop", "Castle",
    "Town Center", "University", "Dock",
]


@dataclass
class AgeTiming:
    """When a player clicked up, and when the advance completed."""

    age: str
    clicked_ms: int | None = None
    reached_ms: int | None = None

    @property
    def clicked_label(self) -> str:
        return format_time(self.clicked_ms)

    @property
    def reached_label(self) -> str:
        return format_time(self.reached_ms)


@dataclass
class Tally:
    """A counted thing (unit, building or technology)."""

    name: str
    count: int
    first_ms: int | None = None

    @property
    def first_label(self) -> str:
        return format_time(self.first_ms)


@dataclass
class PlayerAnalysis:
    """Everything the UI shows for a single player."""

    player: Player
    total_actions: int = 0
    apm: float = 0.0
    apm_series: list[int] = field(default_factory=list)
    ages: list[AgeTiming] = field(default_factory=list)
    villagers_queued: int = 0
    military_queued: int = 0
    units: list[Tally] = field(default_factory=list)
    buildings: list[Tally] = field(default_factory=list)
    technologies: list[Tally] = field(default_factory=list)
    action_mix: list[tuple[str, int]] = field(default_factory=list)
    build_order: list[Event] = field(default_factory=list)
    opening: list[tuple[str, str]] = field(default_factory=list)

    def age_timing(self, age: str) -> AgeTiming | None:
        for timing in self.ages:
            if timing.age == age:
                return timing
        return None


def _tally(events: list[Event], weighted: bool) -> list[Tally]:
    counts: dict[str, int] = {}
    first: dict[str, int] = {}
    for event in events:
        amount = event.amount if weighted else 1
        counts[event.name] = counts.get(event.name, 0) + amount
        first.setdefault(event.name, event.time_ms)
    return sorted(
        (Tally(name, count, first[name]) for name, count in counts.items()),
        key=lambda t: (-t.count, t.first_ms or 0),
    )


# The shortest an advance can take at any normal game speed. Anything sooner
# is the game announcing a scenario's starting age, not a real advance.
MIN_ADVANCE_MS = 60_000


def _age_timings(replay: Replay, number: int) -> list[AgeTiming]:
    """Match each age-up click to the notification that completed it.

    Two wrinkles the game throws at us. Scenarios and "start in Castle" lobbies
    announce the starting age on the opening tick, which is not an advance. And
    a player can click up, cancel, and click again, so the first notification is
    not always the one that belongs to the first click. Pairing each click with
    the next notification after it handles both.
    """
    clicks: dict[str, int] = {}
    notices: dict[str, list[int]] = {age: [] for age in AGE_ORDER}

    for event in replay.events_for(number):
        if event.kind == RESEARCH and event.object_id in AGE_TECH_IDS:
            age = AGE_TECH_IDS[event.object_id]
            clicks.setdefault(age, event.time_ms)
        elif event.kind == AGE and event.name in notices:
            notices[event.name].append(event.time_ms)

    timings = []
    for age in AGE_ORDER:
        clicked = clicks.get(age)
        floor = clicked if clicked is not None else MIN_ADVANCE_MS
        reached = next((t for t in sorted(notices[age]) if t >= floor), None)
        timings.append(AgeTiming(age, clicked_ms=clicked, reached_ms=reached))
    return timings


def analyse_player(replay: Replay, player: Player) -> PlayerAnalysis:
    """Compute the per-player statistics shown throughout the application."""
    number = player.number
    counts = replay.action_counts.get(number, {})
    total = sum(counts.values())
    minutes = max(replay.duration_ms / 60000.0, 1 / 60.0)

    queued = replay.events_for(number, {QUEUE})
    villagers = sum(e.amount for e in queued if ref.is_villager(e.object_id))
    military = sum(e.amount for e in queued if not ref.is_villager(e.object_id))

    researched = [
        e for e in replay.events_for(number, {RESEARCH})
        if e.object_id not in AGE_TECH_IDS
    ]
    built = replay.events_for(number, {BUILD, WALL})

    mix: dict[str, int] = {}
    for action, count in counts.items():
        mix[ACTION_CATEGORIES.get(action, "Other")] = (
            mix.get(ACTION_CATEGORIES.get(action, "Other"), 0) + count
        )

    build_order = sorted(
        replay.events_for(number, {BUILD, RESEARCH, QUEUE, AGE, RESIGN}),
        key=lambda e: e.time_ms,
    )

    first_seen: dict[str, int] = {}
    for event in built:
        first_seen.setdefault(event.name, event.time_ms)
    opening = [
        (name, format_time(first_seen[name]))
        for name in OPENING_BUILDINGS
        if name in first_seen
    ]

    return PlayerAnalysis(
        player=player,
        total_actions=total,
        apm=total / minutes,
        apm_series=replay.actions_per_minute.get(number, []),
        ages=_age_timings(replay, number),
        villagers_queued=villagers,
        military_queued=military,
        units=_tally(queued, weighted=True),
        buildings=_tally(built, weighted=False),
        technologies=_tally(researched, weighted=False),
        action_mix=sorted(mix.items(), key=lambda kv: -kv[1]),
        build_order=build_order,
        opening=opening,
    )


def analyse(replay: Replay) -> list[PlayerAnalysis]:
    """Analyse every player in the match, in display order."""
    return [analyse_player(replay, player) for player in replay.players]


def summarise(replay: Replay) -> list[tuple[str, str]]:
    """Key/value pairs describing the match, for the overview panel."""
    rows: list[tuple[str, str]] = [
        ("Map", f"{replay.map_name} ({replay.map_size})"),
        ("Duration", replay.duration_label),
        ("Players", f"{replay.matchup} - {len(replay.players)} total"),
        ("Game type", replay.game_type),
        ("Speed", replay.speed),
        ("Population limit", str(replay.population_limit or "-")),
        ("Victory", replay.victory),
        ("Starting age", replay.starting_age),
        ("Starting resources", replay.starting_resources),
        ("Ranked", "Yes" if replay.ranked else "No"),
        ("Teams locked", "Yes" if replay.lock_teams else "No"),
        ("Cheats", "Enabled" if replay.cheats else "Disabled"),
    ]
    if replay.treaty_length:
        rows.append(("Treaty", f"{replay.treaty_length} minutes"))
    if replay.lobby_name:
        rows.append(("Lobby", replay.lobby_name))
    rows.extend([
        ("Game build", str(replay.build or "-")),
        ("Save version", f"{replay.save_version:g}"),
        ("File", replay.filename),
        ("File size", f"{replay.file_size / 1_048_576:.1f} MB"),
    ])
    return rows
