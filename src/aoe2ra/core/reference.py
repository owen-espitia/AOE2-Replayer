"""Name lookups for civilisations, technologies, units, buildings and maps.

Reference data ships with the ``aocref`` package (a dependency of ``mgz``).
Dataset 100 is the Definitive Edition dataset; 0 is The Conquerors, used as a
fallback for the handful of ids that predate DE.
"""
from __future__ import annotations

import json
import pkgutil
from functools import lru_cache
from typing import Any

DE_DATASET = "100"
AOC_DATASET = "0"

# Technology ids for the age advances. These have been stable since AoK.
AGE_TECHS = {101: "Feudal Age", 102: "Castle Age", 103: "Imperial Age"}

# Object id of the Villager. Used to separate economy from military production.
VILLAGER_IDS = {83, 293, 212, 216, 218, 220, 222, 214, 579, 581, 590, 592}

# Buildings that are interesting enough to call out in a build order summary.
LANDMARK_BUILDINGS = {
    12: "Barracks", 70: "House", 68: "Mill", 584: "Mining Camp", 562: "Lumber Camp",
    109: "Town Center", 50: "Farm", 87: "Archery Range", 101: "Stable",
    49: "Siege Workshop", 82: "Castle", 79: "Watch Tower", 103: "Blacksmith",
    84: "Market", 209: "University", 104: "Monastery", 72: "Palisade Wall",
    117: "Stone Wall", 598: "Siege Workshop", 487: "Dock", 1021: "Feitoria",
}

# Player colour swatches, matching the in-game palette closely enough to read.
PLAYER_COLORS = {
    0: "#4f6ed8",  # Blue
    1: "#d8403c",  # Red
    2: "#2fa02f",  # Green
    3: "#e0c43c",  # Yellow
    4: "#30bcc4",  # Teal
    5: "#9b4fd0",  # Purple
    6: "#9a9a9a",  # Gray
    7: "#e08b2f",  # Orange
}
UNKNOWN_COLOR = "#6b7280"


@lru_cache(maxsize=None)
def _dataset(dataset_id: str) -> dict[str, Any]:
    raw = pkgutil.get_data("aocref", f"data/datasets/{dataset_id}.json")
    if raw is None:  # pragma: no cover - only if aocref is broken
        return {}
    return json.loads(raw)


@lru_cache(maxsize=None)
def _consts() -> dict[str, Any]:
    raw = pkgutil.get_data("aocref", "data/constants.json")
    if raw is None:  # pragma: no cover
        return {}
    return json.loads(raw)


def _lookup(section: str, key: int | str | None) -> str | None:
    if key is None:
        return None
    k = str(key)
    for ds in (DE_DATASET, AOC_DATASET):
        table = _dataset(ds).get(section) or {}
        value = table.get(k)
        if isinstance(value, dict):
            value = value.get("name")
        if value:
            return value
    return None


def civilization(civ_id: int | None) -> str:
    """Civilisation name, e.g. ``Khmer``."""
    return _lookup("civilizations", civ_id) or (
        "Unknown" if civ_id is None else f"Civ {civ_id}"
    )


def technology(tech_id: int | None) -> str:
    """Technology name, e.g. ``Loom``."""
    if tech_id in AGE_TECHS:
        return AGE_TECHS[tech_id]
    return _lookup("technologies", tech_id) or f"Tech {tech_id}"


def obj(object_id: int | None) -> str:
    """Unit or building name, e.g. ``Archer`` / ``Barracks``."""
    return _lookup("objects", object_id) or f"Object {object_id}"


def map_name(map_id: int | None) -> str:
    """Map name, e.g. ``Arabia``."""
    return _lookup("maps", map_id) or (
        "Unknown" if map_id is None else f"Map {map_id}"
    )


def const(section: str, key: int | float | str | None, default: str = "Unknown") -> str:
    """Look a value up in the shared constants table (speeds, sizes, ...)."""
    if key is None:
        return default
    table = _consts().get(section) or {}
    return table.get(str(key), default)


def speed_name(speed: float | None) -> str:
    """Game speed label. The header stores a multiplier such as ``1.69``."""
    if speed is None:
        return "Unknown"
    return const("speeds", int(round(speed * 100)), f"{speed:.2f}x")


def map_size_name(dimension: int | None) -> str:
    """Map size label derived from the map's tile dimension."""
    if not dimension:
        return "Unknown"
    return const("map_sizes", dimension, f"{dimension}x{dimension}")


def color_hex(color_id: int | None) -> str:
    """Hex colour for a player slot."""
    if color_id is None:
        return UNKNOWN_COLOR
    return PLAYER_COLORS.get(color_id, UNKNOWN_COLOR)


def color_name(color_id: int | None) -> str:
    """Colour name for a player slot."""
    return const("player_colors", color_id, "Unknown")


def is_villager(object_id: int | None) -> bool:
    """True when the object id is one of the villager variants."""
    return object_id in VILLAGER_IDS


def terrain_entry(terrain_id: int | None) -> dict | None:
    """Raw terrain record (name plus per-elevation colours), or None."""
    if terrain_id is None:
        return None
    for ds in (DE_DATASET, AOC_DATASET):
        table = _dataset(ds).get("terrain") or {}
        entry = table.get(str(terrain_id))
        if isinstance(entry, dict):
            return entry
    return None


def terrain_name(terrain_id: int | None) -> str:
    """Terrain name, e.g. ``Dirt``."""
    entry = terrain_entry(terrain_id)
    if entry and entry.get("name"):
        return entry["name"]
    return "Unknown" if terrain_id is None else f"Terrain {terrain_id}"
