"""Parser for the lobby section of a Definitive Edition replay header.

Why this exists
---------------
``mgz`` is an excellent replay library, but its header parser is pinned to the
save versions that existed when it was last released. The headers written by
current DE patches (save version 68.9, game build 188329) add one trailing
length-prefixed string per player slot, which makes ``mgz``'s parser lose
alignment and fail outright.

This module re-implements the DE lobby parse with that fix, plus two robustness
measures that should let it survive the next patch or two:

* trailing per-slot strings are consumed *opportunistically* -- we look for the
  ``60 0a`` string marker rather than hard-coding a version check, so a slot
  that gains or loses the field still parses;
* everything after the player table is best-effort. If a future layout change
  breaks the tail, the players, civilisations and core settings are still
  returned instead of the whole parse failing.

The structure follows ``mgz.fast.header.parse_de`` (MIT licensed), adapted.
"""
from __future__ import annotations

import io
import struct
import uuid
import zlib
from dataclasses import dataclass, field
from typing import Any

from mgz.fast.header import decompress, parse_version
from mgz.util import Version, unpack

from .gamemap import MapData, parse_map_data

STRING_MARKER = b"\x60\x0a"


class HeaderError(RuntimeError):
    """Raised when the header cannot be parsed at all."""


def de_string(data: io.BytesIO) -> bytes:
    """Read a DE length-prefixed string, which is preceded by a 2-byte marker."""
    marker = data.read(2)
    if marker != STRING_MARKER:
        raise HeaderError(
            f"expected string marker at offset {data.tell() - 2}, got {marker!r}"
        )
    length = unpack("<h", data)
    return unpack(f"<{length}s", data)


def maybe_de_string(data: io.BytesIO) -> bytes | None:
    """Read a DE string only if one is actually present at the cursor.

    Save version 68.9 appends such a string to every player slot. Peeking keeps
    the parser working on both older and newer layouts.
    """
    pos = data.tell()
    if data.read(2) == STRING_MARKER:
        length = unpack("<h", data)
        if 0 <= length <= 4096:
            return unpack(f"<{length}s", data)
    data.seek(pos)
    return None


def string_block(data: io.BytesIO) -> list[list[str]]:
    """Read one of the header's blocks of ``:``-delimited metadata strings."""
    strings: list[list[str]] = []
    while True:
        crc = unpack("<I", data)
        if 255 > crc > 0:
            break
        strings.append(de_string(data).decode("utf-8", "replace").split(":"))
    return strings


@dataclass
class RawPlayerSlot:
    """One of the eight lobby slots, occupied or not."""

    number: int
    color_id: int
    team_id: int
    civilization_id: int
    name: str
    ai_name: str
    type_id: int
    profile_id: int | None
    prefer_random: bool

    @property
    def occupied(self) -> bool:
        # Type 4 is an empty slot; occupied slots are human (2) or AI (1/3).
        return self.number > 0 and self.type_id != 4 and bool(
            self.name or self.ai_name
        )

    @property
    def is_ai(self) -> bool:
        return self.type_id != 2


@dataclass
class DeHeader:
    """The parts of the replay header this application needs."""

    save_version: float
    game_version: str
    log_version: int | None
    build: int | None
    timestamp: int | None
    players: list[RawPlayerSlot] = field(default_factory=list)
    map_id: int | None = None
    map_dimension: int | None = None
    difficulty_id: int | None = None
    victory_type_id: int | None = None
    starting_resources_id: int | None = None
    starting_age_id: int | None = None
    ending_age_id: int | None = None
    speed: float | None = None
    treaty_length: int | None = None
    population_limit: int | None = None
    num_players: int = 0
    team_together: bool = False
    all_technologies: bool = False
    lock_teams: bool = False
    lock_speed: bool = False
    multiplayer: bool = False
    cheats: bool = False
    record_game: bool = False
    turbo_enabled: bool = False
    shared_exploration: bool = False
    team_positions: bool = False
    rated: bool = False
    allow_specs: bool = False
    hidden_civs: bool = False
    visibility_id: int | None = None
    spec_delay: int | None = None
    lobby_name: str = ""
    mod_name: str = ""
    guid: str | None = None
    rms_filename: str | None = None
    dlc_ids: list[int] = field(default_factory=list)
    strings: list[list[str]] = field(default_factory=list)
    tail_parsed: bool = True
    # Terrain and starting objects; None when the layout defeated us.
    map_data: MapData | None = None

    @property
    def occupied_players(self) -> list[RawPlayerSlot]:
        return [p for p in self.players if p.occupied]


def _parse_players(data: io.BytesIO, save: float, num_players: int) -> list[RawPlayerSlot]:
    """Read the lobby's player table."""
    slots: list[RawPlayerSlot] = []
    count = num_players if 66.3 > save >= 37 else 8
    for _ in range(count):
        data.read(4)
        color_id = unpack("<i", data)
        data.read(2)
        team_id = unpack("<b", data)
        data.read(9)
        civilization_id = unpack("<I", data)
        if save >= 61.5:
            custom_civ_count = unpack("<I", data)
            if save >= 63.0 and custom_civ_count > 0:
                for _ in range(min(custom_civ_count, 64)):
                    unpack("<I", data)
        de_string(data)
        data.read(1)
        ai_name = de_string(data)
        # 66.3 added a separate "censored" copy of the display name.
        if save >= 66.3:
            de_string(data)
        name = de_string(data)
        type_id = unpack("<I", data)
        profile_id, number = unpack("<I4xi", data)
        if save < 25.22:
            data.read(8)
        prefer_random = unpack("b", data)
        data.read(1)
        if save >= 25.06:
            data.read(8)
        if save >= 64.3:
            data.read(4)
        # New in save version 68.9: one more string per slot.
        maybe_de_string(data)
        slots.append(
            RawPlayerSlot(
                number=number,
                color_id=color_id,
                team_id=team_id,
                civilization_id=civilization_id,
                name=name.decode("utf-8", "replace"),
                ai_name=ai_name.decode("utf-8", "replace"),
                type_id=type_id,
                profile_id=None if profile_id in (0, 0xFFFFFFFF) else profile_id,
                prefer_random=prefer_random == 1,
            )
        )
    return slots


def _parse_tail(data: io.BytesIO, save: float, header: DeHeader) -> None:
    """Read the lobby name, mod name and metadata strings after the slot table.

    Best effort: a layout change here must not cost us the player table.
    """
    data.read(12)
    if 66.3 > save >= 37:
        for _ in range(8 - header.num_players):
            if save >= 61.5:
                data.read(4)
            data.read(12)
            de_string(data)
            data.read(1)
            de_string(data)
            de_string(data)
            data.read(38)
            if save >= 64.3:
                data.read(4)
    data.read(4)
    header.rated = unpack("b", data) == 1
    header.allow_specs = bool(unpack("b", data))
    header.visibility_id = unpack("<I", data)
    header.hidden_civs = bool(unpack("b", data))
    data.read(1)
    header.spec_delay = unpack("<I", data)
    data.read(1)

    strings = string_block(data)
    data.read(8)
    for _ in range(20):
        strings += string_block(data)
    header.strings = strings
    for s in strings:
        if len(s) > 3 and s[0] == "SUBSCRIBEDMODS" and s[1] == "RANDOM_MAPS":
            header.rms_filename = s[2]

    data.read(4)
    if save < 25.22:
        data.read(236)
    else:
        data.seek(-4, 1)
        length = unpack("<I", data)
        data.read(length * 4)
    for _ in range(unpack("<Q", data)):
        data.read(4)
        de_string(data)
        data.read(4)
    if save >= 25.02:
        data.read(8)
    guid = data.read(16)
    try:
        header.guid = str(uuid.UUID(bytes=guid))
    except ValueError:
        header.guid = None
    header.lobby_name = de_string(data).decode("utf-8", "replace")
    if save >= 25.22:
        data.read(8)
    header.mod_name = de_string(data).decode("utf-8", "replace")


def parse(handle, with_map: bool = False) -> DeHeader:
    """Parse the header of an open ``.aoe2record`` file.

    ``handle`` must be a binary file object positioned at the start of the file.
    Returns a :class:`DeHeader`. Raises :class:`HeaderError` if the file is not
    a readable DE recorded game.

    Pass ``with_map`` to also read the terrain grid and starting objects. That
    costs noticeably more time and memory, so the analysis views leave it off
    and the map view turns it on.
    """
    try:
        data = decompress(handle)
    except (zlib.error, struct.error, MemoryError, ValueError, OverflowError) as exc:
        raise HeaderError(f"header is not a valid compressed block: {exc}") from exc

    try:
        version, game_version, save, log_version = parse_version(data, handle)
    except (struct.error, ValueError) as exc:
        raise HeaderError(f"could not read version: {exc}") from exc

    if version is not Version.DE:
        raise HeaderError(
            f"this build only supports Definitive Edition replays (found {version.name})"
        )

    try:
        build = unpack("<I", data) if save >= 25.22 else None
        timestamp = unpack("<I", data) if save >= 26.16 else None
        data.read(12)
        dlc_ids = [unpack("<I", data) for _ in range(unpack("<I", data))]
        data.read(4)

        difficulty_id = None
        map_dimension = None
        if save >= 61.5:
            map_dimension = unpack("<I", data)
        else:
            difficulty_id = unpack("<I", data)
        data.read(4)
        map_id = unpack("<I", data)
        data.read(4)
        victory_type_id = unpack("<I", data)
        starting_resources_id = unpack("<I", data)
        starting_age_id = unpack("<I", data)
        ending_age_id = unpack("<I", data)
        data.read(12)
        speed = unpack("<f", data)
        treaty_length = unpack("<I", data)
        population_limit = unpack("<I", data)
        num_players = unpack("<I", data)
        data.read(14)
        if save >= 61.5:
            difficulty_id = unpack("<B", data)
        random_positions, all_technologies = unpack("<bb", data)
        data.read(1)
        lock_teams = unpack("<b", data)
        lock_speed = unpack("<b", data)
        multiplayer = unpack("<b", data)
        cheats = unpack("<b", data)
        record_game = unpack("<b", data)
        unpack("<b", data)  # animals_enabled
        unpack("<b", data)  # predators_enabled
        turbo_enabled = unpack("<b", data)
        shared_exploration = unpack("<b", data)
        team_positions = unpack("<b", data)
        data.read(12)
        if save >= 25.06:
            data.read(1)
        if save > 50:
            data.read(1)

        players = _parse_players(data, save, num_players)
    except (struct.error, ValueError, HeaderError) as exc:
        raise HeaderError(
            f"unsupported header layout (save version {save}): {exc}"
        ) from exc

    header = DeHeader(
        save_version=save,
        game_version=game_version,
        log_version=log_version,
        build=build,
        timestamp=timestamp,
        players=players,
        map_id=map_id,
        map_dimension=map_dimension,
        difficulty_id=difficulty_id,
        victory_type_id=victory_type_id,
        starting_resources_id=starting_resources_id,
        starting_age_id=starting_age_id - 2 if starting_age_id > 0 else 0,
        ending_age_id=ending_age_id - 2 if ending_age_id > 0 else 0,
        speed=speed,
        treaty_length=treaty_length,
        population_limit=population_limit,
        num_players=num_players,
        team_together=not bool(random_positions),
        all_technologies=bool(all_technologies),
        lock_teams=bool(lock_teams),
        lock_speed=bool(lock_speed),
        multiplayer=bool(multiplayer),
        cheats=bool(cheats),
        record_game=bool(record_game),
        turbo_enabled=bool(turbo_enabled),
        shared_exploration=bool(shared_exploration),
        team_positions=bool(team_positions),
        dlc_ids=dlc_ids,
    )

    lobby_end = data.tell()
    try:
        _parse_tail(data, save, header)
    except (struct.error, ValueError, HeaderError):
        # Core data is already in hand; the tail is a bonus.
        header.tail_parsed = False

    if with_map:
        try:
            header.map_data = parse_map_data(
                data, map_dimension, save, num_players, search_from=lobby_end
            )
        except Exception:  # noqa: BLE001 - never lose the match over the map
            header.map_data = None

    return header
