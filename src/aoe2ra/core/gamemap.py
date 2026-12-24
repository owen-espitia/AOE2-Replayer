"""Terrain and starting objects: everything needed to draw the map itself.

This is the part of the header `mgz` cannot reach on current game versions,
because its lobby parser gives up before it gets here. We find the map section
by searching for its own signature rather than by counting bytes from the start
of the file, which makes it independent of the lobby layout churn that breaks
version after version.

The map section opens with three little-endian uint32s: width, height and a
zone count. We already know the map's dimension from the lobby, so a position
where width and height both equal that dimension, followed by a small zone
count, is a near-unmistakable anchor.
"""
from __future__ import annotations

import re
import struct
from array import array
from dataclasses import dataclass, field
from typing import BinaryIO

from . import reference as ref

# Terrain colours fall back to this when the dataset has no entry for an id.
UNKNOWN_TERRAIN = "#4a4a4a"

MAX_ZONES = 64
# Games against the AI carry a large AI block ahead of the map, so the
# section can sit well over a megabyte into the header.
MIN_DIMENSION, MAX_DIMENSION = 20, 1000


@dataclass
class GameMap:
    """A terrain grid: one terrain id and one elevation per tile."""

    dimension: int
    terrain: array
    elevation: array

    def tile(self, x: int, y: int) -> tuple[int, int]:
        index = y * self.dimension + x
        return self.terrain[index], self.elevation[index]

    @property
    def tile_count(self) -> int:
        return self.dimension * self.dimension


@dataclass
class MapObject:
    """One thing standing on the map when the game started."""

    x: float
    y: float
    object_id: int
    name: str
    kind: str
    player_number: int


@dataclass
class MapData:
    """The starting state of the board."""

    game_map: GameMap
    objects: list[MapObject] = field(default_factory=list)
    start_positions: dict[int, tuple[float, float]] = field(default_factory=dict)

    def of_kind(self, *kinds: str) -> list[MapObject]:
        wanted = set(kinds)
        return [o for o in self.objects if o.kind in wanted]


# -- classification ---------------------------------------------------------

ANIMAL_WORDS = (
    "sheep", "goat", "turkey", "deer", "boar", "javelina", "llama", "cow",
    "zebra", "elephant", "ostrich", "rhinoceros", "wolf", "jaguar", "lion",
    "crocodile", "bear", "gazelle", "ibex", "yak", "water buffalo", "pig",
    "capybara", "goose", "duck", "macaw", "hawk", "falcon", "snake", "monkey",
)
FISH_WORDS = ("fish", "marlin", "perch", "salmon", "snapper", "tuna", "dorado",
              "shore fish", "box turtles")
DECOR_WORDS = ("cactus", "plant", "flower", "rock", "skeleton", "rubble",
               "grass patch", "crack", "shipwreck", "statue", "ruins")


def classify(name: str, player_number: int) -> str:
    """Bucket an object into something we know how to draw."""
    lowered = name.lower()
    if "tree" in lowered or "forest" in lowered:
        return "tree"
    if "gold mine" in lowered or lowered.startswith("gold"):
        return "gold"
    if "stone mine" in lowered or lowered.startswith("stone"):
        return "stone"
    if "bush" in lowered or "forage" in lowered:
        return "berry"
    if any(word in lowered for word in FISH_WORDS):
        return "fish"
    if any(word in lowered for word in ANIMAL_WORDS):
        return "animal"
    if any(word in lowered for word in DECOR_WORDS):
        return "decor"
    if player_number == 0:
        return "decor"
    if "town center" in lowered or "castle" in lowered or "tower" in lowered:
        return "building"
    return "unit"


def terrain_color(terrain_id: int, elevation: int) -> str:
    """Colour for a tile, shaded by how its elevation compares to its neighbour."""
    entry = ref.terrain_entry(terrain_id)
    if not entry:
        return UNKNOWN_TERRAIN
    colors = entry.get("colors") or {}
    key = "level"
    if elevation >= 3:
        key = "up"
    elif elevation <= 1:
        key = "down"
    return colors.get(key) or colors.get("level") or UNKNOWN_TERRAIN


# -- parsing ----------------------------------------------------------------


def _square_candidates(buffer: bytes, dimension: int, start: int) -> list[int]:
    """Offsets where width and height both equal the dimension the lobby gave."""
    if not dimension:
        return []
    needle = struct.pack("<II", dimension, dimension)
    out: list[int] = []
    position = max(0, start)
    while len(out) < 32:
        found = buffer.find(needle, position)
        if found < 0:
            break
        zones = struct.unpack("<I", buffer[found + 8:found + 12])[0]
        if 0 < zones <= MAX_ZONES:
            out.append(found)
        position = found + 1
    return out


def _any_candidates(buffer: bytes, start: int, limit: int = 400) -> list[int]:
    """Offsets that look like a map header of any size.

    Used for scenarios, whose real map need not match the dimension the lobby
    advertises. Requiring a square map is what keeps this from drowning in
    coincidental byte triples; Definitive Edition maps are square in practice.
    """
    out: list[int] = []
    end = len(buffer) - 12
    for offset in range(max(0, start) & ~3, end, 4):
        width, height, zones = struct.unpack_from("<III", buffer, offset)
        if (width == height
                and MIN_DIMENSION <= width <= MAX_DIMENSION
                and 0 < zones <= MAX_ZONES):
            out.append(offset)
            if len(out) >= limit:
                break
    return out


# Real maps are built from a small palette and have gentle relief. Random
# bytes from a wrong anchor are neither, which is what these thresholds test.
MAX_DISTINCT_TERRAINS = 48
TOP_TERRAIN_COVERAGE = 0.90
MAX_ELEVATION = 15


def looks_like_terrain(terrain: array, elevation: array) -> bool:
    """Sanity-check a parsed grid before trusting it.

    Deliberately id-agnostic: terrain ids occupy the whole byte range and new
    ones arrive with expansions, so checking *which* ids appear would reject
    valid maps. What distinguishes a real map from noise is its shape -- a few
    terrains covering nearly everything, and elevations in a narrow band.
    """
    if not len(terrain):
        return False
    counts: dict[int, int] = {}
    for value in terrain:
        counts[value] = counts.get(value, 0) + 1
    if not 2 <= len(counts) <= MAX_DISTINCT_TERRAINS:
        return False
    top = sorted(counts.values(), reverse=True)[:10]
    if sum(top) / len(terrain) < TOP_TERRAIN_COVERAGE:
        return False
    return max(elevation) <= MAX_ELEVATION


def find_map_offset(buffer: bytes, dimension: int, start: int = 0) -> int | None:
    """Locate the map section by its width/height/zone-count signature."""
    candidates = _square_candidates(buffer, dimension, start)
    return candidates[0] if candidates else None


def _read_terrain(data, tile_count: int, save: float) -> tuple[array, array]:
    """Read the tile grid. Tiles are fixed width, which changed at save 62.

    Terrain ids are *unsigned*: Definitive Edition uses values above 127, so
    reading them as signed bytes silently corrupts about a tenth of the map.
    """
    width = 10 if save >= 62.0 else 9
    raw = data.read(width * tile_count)
    if len(raw) < width * tile_count:
        raise ValueError("header ended inside the terrain grid")
    terrain = array("B", bytes(raw[i] for i in range(0, len(raw), width)))
    # Elevation sits at byte 3 in the wide layout and byte 2 in the older one.
    offset = 3 if width == 10 else 2
    elevation = array("B", bytes(raw[i + offset] for i in range(0, len(raw), width)))
    return terrain, elevation


def parse_map(data, dimension: int, save: float, offset: int) -> GameMap:
    """Parse the terrain grid, leaving the cursor after the map section."""
    data.seek(offset)
    size_x, size_y, zone_count = struct.unpack("<III", data.read(12))
    if not (MIN_DIMENSION <= size_x <= MAX_DIMENSION
            and MIN_DIMENSION <= size_y <= MAX_DIMENSION):
        raise ValueError(f"implausible map size {size_x}x{size_y}")
    tile_count = size_x * size_y

    for _ in range(zone_count):
        data.read(2048 + tile_count * 2)
        data.read(struct.unpack("<I", data.read(4))[0] * 4)
        data.read(4)
    data.read(2)  # all_visible flag

    terrain, elevation = _read_terrain(data, tile_count, save)
    if not looks_like_terrain(terrain, elevation):
        raise ValueError("anchor did not yield plausible terrain")

    # Trailing blocks we do not need, but must step over to reach the players.
    count = struct.unpack("<I", data.read(4))[0]
    data.read(4)
    data.read(count * 4)
    for _ in range(count):
        data.read(struct.unpack("<I", data.read(4))[0] * 8)
    x2, y2 = struct.unpack("<II", data.read(8))
    data.read(x2 * y2 * 4)
    if save >= 61.5:
        data.read(x2 * y2 * 4)
    struct.unpack("<I", data.read(4))  # restore time

    return GameMap(dimension=max(size_x, size_y), terrain=terrain,
                   elevation=elevation)


def parse_objects(data, player_count: int, save: float) -> tuple[list[MapObject], dict]:
    """Read each player's starting objects, Gaia's scenery included."""
    from mgz.fast.header import parse_players
    from mgz.util import Version

    raw_players, _mod, _device = parse_players(data, player_count, Version.DE, save)

    objects: list[MapObject] = []
    starts: dict[int, tuple[float, float]] = {}
    for entry in raw_players:
        number = entry["number"]
        position = entry.get("position") or {}
        if position.get("x") is not None:
            starts[number] = (float(position["x"]), float(position["y"]))
        for item in entry.get("objects") or []:
            name = ref.obj(item["object_id"])
            spot = item["position"]
            objects.append(
                MapObject(
                    x=float(spot["x"]),
                    y=float(spot["y"]),
                    object_id=item["object_id"],
                    name=name,
                    kind=classify(name, number),
                    player_number=number,
                )
            )
    return objects, starts


def parse_map_data(data, dimension: int, save: float, player_count: int,
                   search_from: int = 0) -> MapData | None:
    """Parse terrain and starting objects. Returns None if the layout defeats us.

    The caller gets a working application either way: without this the map view
    is unavailable, but every other analysis still works.
    """
    buffer = data.getvalue()
    candidates = _square_candidates(buffer, dimension, search_from)
    if not candidates:
        candidates = _any_candidates(buffer, search_from)

    game_map = None
    offset = None
    for candidate in candidates:
        try:
            game_map = parse_map(data, dimension, save, candidate)
            offset = candidate
            break
        except (struct.error, ValueError, MemoryError):
            continue
    if game_map is None or offset is None:
        return None

    objects: list[MapObject] = []
    starts: dict[int, tuple[float, float]] = {}
    mark = data.tell()
    # Gaia occupies slot zero, so the table is one longer than the lobby count.
    for count in (player_count + 1, player_count, player_count + 2):
        data.seek(mark)
        try:
            objects, starts = parse_objects(data, count, save)
            break
        except Exception:  # noqa: BLE001 - objects are a bonus, terrain is not
            continue

    return MapData(game_map=game_map, objects=objects, start_positions=starts)
