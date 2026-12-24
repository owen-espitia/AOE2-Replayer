"""Turn an ``.aoe2record`` file into a :class:`~aoe2ra.core.model.Replay`.

The header is read by :mod:`aoe2ra.core.de_header`; the command stream that
follows it is read with ``mgz.fast``, which is both quick and far less
version-sensitive than the header.
"""
from __future__ import annotations

import json
import os
import struct
from typing import Any, BinaryIO

from mgz import fast

from . import reference as ref
from .de_header import DeHeader, HeaderError, parse as parse_header
from .model import (
    AGE,
    BUILD,
    DELETE,
    FLARE,
    QUEUE,
    RESEARCH,
    RESIGN,
    TRADE,
    WALL,
    ChatMessage,
    Event,
    Player,
    Replay,
)

# The body opens with a START block that the mgz operation reader does not
# consume, and single-player recordings sprinkle shorter ones through the
# stream (one per save chapter). Neither length is self-describing, so we probe.
START_OP = 5
VIEWLOCK_OP = 3
START_PAYLOAD_LENGTHS = (28, 8)
VALID_OP_IDS = {1, 2, 3, 4, 5, 6, 7}

# Actions that carry no player intent worth charting.
NON_COMMAND_ACTIONS = {"SYNC", "VIEWLOCK"}

# Actions that carry a map position and represent a player doing something
# somewhere. Plotted as activity on the playback map.
POSITIONAL_ACTIONS = {
    "MOVE": "move", "ORDER": "order", "DE_ATTACK_MOVE": "attack",
    "PATROL": "attack", "BUILD": "build", "WALL": "build", "FLARE": "flare",
    "DE_AUTOSCOUT": "move", "GATHER_POINT": "order",
}

# One camera sample per player per this many milliseconds. The raw stream
# carries one every game tick, which is far more than a map view can use.
CAMERA_INTERVAL_MS = 500

# Broad categories used for the action-mix breakdown.
ACTION_CATEGORIES: dict[str, str] = {
    "MOVE": "Movement", "PATROL": "Movement", "FOLLOW": "Movement",
    "STOP": "Movement", "DE_ATTACK_MOVE": "Military", "ORDER": "Military",
    "FORMATION": "Military", "STANCE": "Military", "GUARD": "Military",
    "DE_RETREAT": "Military", "REPAIR": "Economy", "WORK": "Economy",
    "GATHER_POINT": "Economy", "BACK_TO_WORK": "Economy", "DE_QUEUE": "Production",
    "MAKE": "Production", "RESEARCH": "Production", "BUILD": "Construction",
    "WALL": "Construction", "DELETE": "Construction", "SELL": "Market",
    "BUY": "Market", "TRIBUTE": "Market", "FLARE": "Communication",
    "CHAPTER": "Other", "GAME": "Other", "AI_ORDER": "Other",
}


class ReplayError(RuntimeError):
    """Raised when a file cannot be read as a replay."""


def _decode_chat(raw: bytes) -> tuple[int, str, bool] | None:
    """Decode a DE chat payload. Returns (player_number, text, is_system)."""
    try:
        payload = json.loads(raw.decode("utf-8", "replace"))
    except (ValueError, UnicodeDecodeError):
        text = raw.decode("utf-8", "replace").strip()
        return (0, text, True) if text else None
    message = (payload.get("message") or "").strip()
    if not message:
        return None
    number = int(payload.get("player") or 0)
    # The game injects notifications (age advances, treaty, resignations) on the
    # same channel as chat; they always carry a <player_id,...> substitution.
    is_system = "<player_id," in message
    if is_system:
        # "<player_id,2,0> advanced to the Feudal Age." -> drop the token.
        start = message.find("<player_id,")
        end = message.find(">", start)
        if end != -1:
            message = (message[:start] + message[end + 1:]).strip()
    return number, message, is_system


def _age_from_message(text: str) -> str | None:
    lowered = text.lower()
    for age in ("feudal", "castle", "imperial"):
        if f"{age} age" in lowered and "advanced" in lowered:
            return f"{age.capitalize()} Age"
    return None


def _body_offset(handle: BinaryIO) -> int:
    handle.seek(0)
    header_length, _ = struct.unpack("<ii", handle.read(8))
    return header_length


def _consume_start_block(handle: BinaryIO, prefer_long: bool) -> bool:
    """Skip a START/chapter marker whose payload length is not recorded.

    The op id has already been read. We try each known payload length and keep
    the one that leaves the cursor on a plausible next operation.
    """
    position = handle.tell()
    lengths = START_PAYLOAD_LENGTHS if prefer_long else tuple(
        reversed(START_PAYLOAD_LENGTHS)
    )
    for length in lengths:
        handle.seek(position)
        if len(handle.read(length)) < length:
            continue
        following = handle.read(4)
        handle.seek(position + length)
        if len(following) < 4:
            return True  # end of file straight after the marker
        if struct.unpack("<I", following)[0] in VALID_OP_IDS:
            return True
    handle.seek(position)
    return False


def _read_body(handle: BinaryIO, offset: int) -> dict[str, Any]:
    """Single pass over the command stream."""
    handle.seek(offset)
    first_block = True

    clock = 0
    events: list[Event] = []
    chat: list[ChatMessage] = []
    cameras: dict[int, list[tuple[int, float, float]]] = {}
    camera_last: dict[int, int] = {}
    movements: list[tuple[int, int, float, float, str]] = []
    counts: dict[int, dict[str, int]] = {}
    per_minute: dict[int, list[int]] = {}
    ratings: dict[int, dict[str, int]] = {}
    resigned: dict[int, int] = {}
    truncated = None

    while True:
        position = handle.tell()
        peek = handle.read(4)
        if len(peek) < 4:
            break
        op_id = struct.unpack("<I", peek)[0]
        if op_id == START_OP:
            if not _consume_start_block(handle, prefer_long=first_block):
                truncated = f"unreadable chapter marker at byte {position}"
                break
            first_block = False
            continue
        if op_id == VIEWLOCK_OP:
            # x, y and the player whose camera it is. mgz discards the owner,
            # so the payload is read here instead.
            blob = handle.read(12)
            if len(blob) < 12:
                break
            x, y, owner = struct.unpack("<ffI", blob)
            if owner > 0 and x >= 0 and y >= 0:
                previous = camera_last.get(owner)
                if previous is None or clock - previous >= CAMERA_INTERVAL_MS:
                    cameras.setdefault(owner, []).append((clock, float(x), float(y)))
                    camera_last[owner] = clock
            first_block = False
            continue
        handle.seek(position)

        try:
            op_type, payload = fast.operation(handle)
        except EOFError:
            break
        except Exception as exc:  # noqa: BLE001 - keep whatever we parsed
            truncated = f"command stream ended early: {exc}"
            break
        first_block = False

        if op_type is fast.Operation.SYNC:
            clock += payload[0]
            continue
        if op_type is fast.Operation.VIEWLOCK:
            continue  # handled above, where the owner id is still readable

        if op_type is fast.Operation.CHAT:
            decoded = _decode_chat(payload)
            if decoded:
                number, text, is_system = decoded
                chat.append(ChatMessage(clock, number, text, is_system))
                age = _age_from_message(text) if is_system else None
                # A notice on the opening tick announces the game's starting
                # age (scenarios and "start in Castle" lobbies), not an advance.
                if age and clock > 0:
                    events.append(Event(clock, number, AGE, age))
            continue

        if op_type is fast.Operation.POSTGAME:
            for board in (payload or {}).get("leaderboards", []) or []:
                for entry in board.get("players", []) or []:
                    # Postgame player numbers are zero-based.
                    ratings[int(entry.get("number", 0)) + 1] = {
                        "rating": entry.get("rating"),
                        "rank": entry.get("rank"),
                    }
            continue

        if op_type is not fast.Operation.ACTION:
            continue

        action, data = payload
        name = action.name
        number = int(data.get("player_id") or 0)
        if number <= 0:
            continue

        counts.setdefault(number, {})
        counts[number][name] = counts[number].get(name, 0) + 1
        kind = POSITIONAL_ACTIONS.get(name)
        if kind is not None:
            px, py = data.get("x"), data.get("y")
            if px is not None and py is not None and px >= 0 and py >= 0:
                movements.append((clock, number, float(px), float(py), kind))
        minute = clock // 60000
        series = per_minute.setdefault(number, [])
        while len(series) <= minute:
            series.append(0)
        series[minute] += 1

        if name == "BUILD":
            building = data.get("building_id")
            events.append(Event(clock, number, BUILD, ref.obj(building), building,
                                x=data.get("x"), y=data.get("y")))
        elif name == "WALL":
            building = data.get("building_id")
            events.append(Event(clock, number, WALL, ref.obj(building), building,
                                x=data.get("x"), y=data.get("y")))
        elif name == "RESEARCH":
            tech = data.get("technology_id")
            events.append(Event(clock, number, RESEARCH, ref.technology(tech), tech))
        elif name in ("DE_QUEUE", "MAKE"):
            unit = data.get("unit_id", data.get("object_id"))
            if unit is not None:
                events.append(Event(clock, number, QUEUE, ref.obj(unit), unit,
                                    amount=int(data.get("amount") or 1)))
        elif name == "RESIGN":
            resigned.setdefault(number, clock)
            events.append(Event(clock, number, RESIGN, "Resigned"))
        elif name == "DELETE":
            events.append(Event(clock, number, DELETE, "Deleted object"))
        elif name in ("SELL", "BUY"):
            resource = ref.const("resources", data.get("resource_id"), "resource")
            events.append(Event(clock, number, TRADE, f"{name.title()} {resource}",
                                amount=int(data.get("amount") or 1)))
        elif name == "FLARE":
            events.append(Event(clock, number, FLARE, "Flare",
                                x=data.get("x"), y=data.get("y")))

    return {
        "duration_ms": clock,
        "events": events,
        "chat": chat,
        "cameras": cameras,
        "movements": movements,
        "action_counts": counts,
        "actions_per_minute": per_minute,
        "ratings": ratings,
        "resigned": resigned,
        "truncated": truncated,
    }


def _build_players(header: DeHeader, body: dict[str, Any]) -> list[Player]:
    """Pick the real participants out of the eight lobby slots."""
    active = set(body["action_counts"])
    active.update(c.player_number for c in body["chat"] if c.player_number)

    players: list[Player] = []
    for slot in header.players:
        if slot.number <= 0:
            continue
        named = bool(slot.name or slot.ai_name)
        if not named and slot.number not in active:
            continue  # empty or closed lobby slot
        rating = body["ratings"].get(slot.number, {})
        players.append(
            Player(
                number=slot.number,
                name=slot.name or slot.ai_name,
                civilization_id=slot.civilization_id,
                civilization=ref.civilization(slot.civilization_id),
                color_id=slot.color_id,
                color_hex=ref.color_hex(slot.color_id),
                color_name=ref.color_name(slot.color_id),
                team_id=slot.team_id,
                profile_id=slot.profile_id,
                is_ai=slot.is_ai and not slot.profile_id,
                rating=rating.get("rating"),
                rank=rating.get("rank"),
                resigned_at_ms=body["resigned"].get(slot.number),
            )
        )
    players.sort(key=lambda p: (p.team_id, p.number))
    _assign_results(players)
    return players


def _assign_results(players: list[Player]) -> None:
    """Infer win/loss from resignations.

    A team is out once every one of its players has resigned. If exactly one
    team is left standing, that team won. Anything else stays ``unknown`` --
    the replay format does not record the outcome directly.
    """
    teams: dict[int, list[Player]] = {}
    for player in players:
        teams.setdefault(player.team_id, []).append(player)

    # Team id 1 means "no team"; treat those players as teams of one.
    expanded: dict[Any, list[Player]] = {}
    for team_id, members in teams.items():
        if team_id <= 1 and len(members) > 1:
            for member in members:
                expanded[f"solo-{member.number}"] = [member]
        else:
            expanded[team_id] = members

    alive = [k for k, members in expanded.items()
             if any(p.resigned_at_ms is None for p in members)]
    if len(alive) != 1 or len(expanded) < 2:
        return
    for key, members in expanded.items():
        for player in members:
            player.result = "won" if key == alive[0] else "lost"


def parse_replay(path: str, with_map: bool = True) -> Replay:
    """Parse an ``.aoe2record`` file. Raises :class:`ReplayError` on failure.

    ``with_map`` also reads the terrain grid and starting objects, which the
    playback view needs. It costs about a tenth of a second.
    """
    try:
        size = os.path.getsize(path)
    except OSError as exc:
        raise ReplayError(f"cannot read {path}: {exc}") from exc

    warnings: list[str] = []
    try:
        with open(path, "rb") as handle:
            try:
                header = parse_header(handle, with_map=with_map)
            except HeaderError as exc:
                raise ReplayError(str(exc)) from exc
            if not header.tail_parsed:
                warnings.append(
                    "Some lobby metadata could not be read (unrecognised header "
                    "layout); match settings may be incomplete."
                )
            body = _read_body(handle, _body_offset(handle))
    except OSError as exc:
        raise ReplayError(f"cannot read {path}: {exc}") from exc

    if body["truncated"]:
        warnings.append(body["truncated"])

    players = _build_players(header, body)
    if not players:
        warnings.append("No players could be identified in this replay.")

    scenario = header.map_id is not None and header.map_id > 100000
    return Replay(
        path=path,
        filename=os.path.basename(path),
        file_size=size,
        save_version=header.save_version,
        game_version=header.game_version,
        build=header.build,
        recorded_at=header.timestamp,
        duration_ms=body["duration_ms"],
        map_id=None if scenario else header.map_id,
        map_name="Custom / Scenario" if scenario else ref.map_name(header.map_id),
        map_size=ref.map_size_name(header.map_dimension),
        map_dimension=header.map_dimension,
        game_type="Scenario" if scenario else "Random Map",
        speed=ref.speed_name(header.speed),
        population_limit=header.population_limit,
        victory=ref.const("victory_conditions", header.victory_type_id),
        starting_age=ref.const("starting_ages", header.starting_age_id),
        starting_resources=ref.const("starting_resources", header.starting_resources_id),
        difficulty=ref.const("difficulties", header.difficulty_id),
        ranked=header.rated,
        multiplayer=header.multiplayer,
        cheats=header.cheats,
        lock_teams=header.lock_teams,
        treaty_length=header.treaty_length or 0,
        lobby_name=header.lobby_name,
        players=players,
        events=body["events"],
        chat=body["chat"],
        action_counts=body["action_counts"],
        actions_per_minute=body["actions_per_minute"],
        warnings=warnings,
        map_data=header.map_data,
        camera_tracks=body["cameras"],
        movements=body["movements"],
    )
