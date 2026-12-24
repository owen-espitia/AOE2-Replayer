"""Data model for a parsed replay."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover
    from .gamemap import MapData

# Event kinds produced by the body parser.
BUILD = "build"
RESEARCH = "research"
QUEUE = "queue"
AGE = "age"
RESIGN = "resign"
WALL = "wall"
DELETE = "delete"
TRADE = "trade"
FLARE = "flare"


@dataclass
class Player:
    """A participant in the match."""

    number: int
    name: str
    civilization_id: int
    civilization: str
    color_id: int
    color_hex: str
    color_name: str
    team_id: int
    profile_id: int | None = None
    is_ai: bool = False
    rating: int | None = None
    rank: int | None = None
    resigned_at_ms: int | None = None
    result: str = "unknown"  # won | lost | unknown

    @property
    def display_name(self) -> str:
        return self.name or f"Player {self.number}"


@dataclass
class Event:
    """Something a player did, at a point on the in-game clock."""

    time_ms: int
    player_number: int
    kind: str
    name: str
    object_id: int | None = None
    amount: int = 1
    x: float | None = None
    y: float | None = None

    @property
    def time_label(self) -> str:
        return format_time(self.time_ms)


@dataclass
class ChatMessage:
    """A line of chat, or a game-generated notification."""

    time_ms: int
    player_number: int
    text: str
    is_system: bool = False

    @property
    def time_label(self) -> str:
        return format_time(self.time_ms)


@dataclass
class Replay:
    """Everything the application knows about one ``.aoe2record`` file."""

    path: str
    filename: str
    file_size: int
    save_version: float
    game_version: str
    build: int | None
    recorded_at: int | None
    duration_ms: int
    map_id: int | None
    map_name: str
    map_size: str
    map_dimension: int | None
    game_type: str
    speed: str
    population_limit: int | None
    victory: str
    starting_age: str
    starting_resources: str
    difficulty: str
    ranked: bool
    multiplayer: bool
    cheats: bool
    lock_teams: bool
    treaty_length: int
    lobby_name: str
    players: list[Player] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    chat: list[ChatMessage] = field(default_factory=list)
    action_counts: dict[int, dict[str, int]] = field(default_factory=dict)
    actions_per_minute: dict[int, list[int]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    # Terrain and starting objects. None when the header layout defeated us,
    # in which case the map and playback views degrade rather than disappear.
    map_data: "MapData | None" = None
    # player number -> [(time_ms, x, y)], sampled from the camera stream.
    camera_tracks: dict[int, list[tuple[int, float, float]]] = field(default_factory=dict)
    # (time_ms, player, x, y, kind) for every command that named a map square.
    movements: list[tuple[int, int, float, float, str]] = field(default_factory=list)

    @property
    def duration_label(self) -> str:
        return format_time(self.duration_ms)

    @property
    def teams(self) -> dict[int, list[Player]]:
        out: dict[int, list[Player]] = {}
        for player in self.players:
            out.setdefault(player.team_id, []).append(player)
        return out

    @property
    def matchup(self) -> str:
        """Team sizes, e.g. ``1v1`` or ``2v2``."""
        sizes = [len(v) for v in self.teams.values()]
        if len(sizes) < 2:
            return f"{len(self.players)} player{'s' if len(self.players) != 1 else ''}"
        return "v".join(str(s) for s in sorted(sizes, reverse=True))

    def player(self, number: int) -> Player | None:
        for p in self.players:
            if p.number == number:
                return p
        return None

    def events_for(self, number: int, kinds: set[str] | None = None) -> list[Event]:
        return [
            e
            for e in self.events
            if e.player_number == number and (kinds is None or e.kind in kinds)
        ]


def format_time(ms: int | None) -> str:
    """Format a millisecond game time as ``M:SS`` or ``H:MM:SS``."""
    if ms is None:
        return "-"
    total = max(0, int(ms // 1000))
    hours, rem = divmod(total, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"
