"""Export a parsed replay to JSON or CSV."""
from __future__ import annotations

import csv
import json
from dataclasses import asdict
from typing import Any

from .analysis import PlayerAnalysis, analyse, summarise
from .model import Replay


def to_dict(replay: Replay) -> dict[str, Any]:
    """A JSON-ready representation of the whole analysis."""
    analyses = analyse(replay)
    return {
        "file": {
            "name": replay.filename,
            "path": replay.path,
            "size_bytes": replay.file_size,
        },
        "match": {
            "map": replay.map_name,
            "map_size": replay.map_size,
            "map_dimension": replay.map_dimension,
            "game_type": replay.game_type,
            "duration_ms": replay.duration_ms,
            "duration": replay.duration_label,
            "matchup": replay.matchup,
            "speed": replay.speed,
            "population_limit": replay.population_limit,
            "victory": replay.victory,
            "starting_age": replay.starting_age,
            "starting_resources": replay.starting_resources,
            "difficulty": replay.difficulty,
            "ranked": replay.ranked,
            "multiplayer": replay.multiplayer,
            "cheats": replay.cheats,
            "lock_teams": replay.lock_teams,
            "treaty_length": replay.treaty_length,
            "lobby": replay.lobby_name,
            "game_version": replay.game_version,
            "save_version": replay.save_version,
            "build": replay.build,
        },
        "players": [
            {
                **asdict(item.player),
                "apm": round(item.apm, 1),
                "total_actions": item.total_actions,
                "villagers_queued": item.villagers_queued,
                "military_queued": item.military_queued,
                "ages": [
                    {
                        "age": t.age,
                        "clicked_ms": t.clicked_ms,
                        "reached_ms": t.reached_ms,
                    }
                    for t in item.ages
                ],
                "units": [{"name": t.name, "count": t.count, "first_ms": t.first_ms}
                          for t in item.units],
                "buildings": [{"name": t.name, "count": t.count, "first_ms": t.first_ms}
                              for t in item.buildings],
                "technologies": [{"name": t.name, "first_ms": t.first_ms}
                                 for t in item.technologies],
                "action_mix": dict(item.action_mix),
                "actions_per_minute": item.apm_series,
            }
            for item in analyses
        ],
        "chat": [
            {
                "time_ms": c.time_ms,
                "player": c.player_number,
                "text": c.text,
                "system": c.is_system,
            }
            for c in replay.chat
        ],
        "events": [
            {
                "time_ms": e.time_ms,
                "player": e.player_number,
                "kind": e.kind,
                "name": e.name,
                "amount": e.amount,
                "x": e.x,
                "y": e.y,
            }
            for e in replay.events
        ],
        "warnings": replay.warnings,
    }


def write_json(replay: Replay, path: str) -> None:
    """Write the full analysis as JSON."""
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(to_dict(replay), handle, indent=2, ensure_ascii=False)


def write_events_csv(replay: Replay, path: str) -> None:
    """Write the timestamped event log as CSV, one row per action."""
    names = {p.number: p.display_name for p in replay.players}
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time", "time_ms", "player", "player_name", "kind",
                         "name", "amount", "x", "y"])
        for event in sorted(replay.events, key=lambda e: e.time_ms):
            writer.writerow([
                event.time_label, event.time_ms, event.player_number,
                names.get(event.player_number, ""), event.kind, event.name,
                event.amount,
                "" if event.x is None else round(event.x, 2),
                "" if event.y is None else round(event.y, 2),
            ])


def write_summary_csv(replay: Replay, path: str) -> None:
    """Write one row per player with the headline numbers."""
    analyses = analyse(replay)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "player", "civilization", "team", "colour", "rating", "result",
            "apm", "actions", "villagers_queued", "military_queued",
            "feudal_clicked", "feudal_reached", "castle_clicked",
            "castle_reached", "imperial_clicked", "imperial_reached",
        ])
        for item in analyses:
            feudal, castle, imperial = item.ages
            writer.writerow([
                item.player.display_name, item.player.civilization,
                item.player.team_id, item.player.color_name,
                item.player.rating or "", item.player.result,
                round(item.apm, 1), item.total_actions,
                item.villagers_queued, item.military_queued,
                feudal.clicked_label, feudal.reached_label,
                castle.clicked_label, castle.reached_label,
                imperial.clicked_label, imperial.reached_label,
            ])
