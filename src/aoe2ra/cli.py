"""Command-line access to the same analysis the window shows."""
from __future__ import annotations

import argparse
import sys

from .core import export
from .core.analysis import analyse, summarise
from .core.discovery import find_replays
from .core.parser import ReplayError, parse_replay


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="aoe2-replay-analyzer-cli",
        description="Summarise an Age of Empires II: DE replay.",
    )
    parser.add_argument("replay", nargs="?", help="path to an .aoe2record file")
    parser.add_argument("--list", action="store_true",
                        help="list replays found in the game folder and exit")
    parser.add_argument("--json", metavar="FILE", help="write the full analysis as JSON")
    parser.add_argument("--csv", metavar="FILE", help="write the event log as CSV")
    args = parser.parse_args(argv)

    if args.list:
        found = find_replays()
        for path in found:
            print(path)
        if not found:
            print("No replays found.", file=sys.stderr)
        return 0

    if not args.replay:
        parser.error("give a replay path, or use --list")

    try:
        replay = parse_replay(args.replay)
    except ReplayError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    for key, value in summarise(replay):
        print(f"{key:20s} {value}")
    print()
    for item in analyse(replay):
        player = item.player
        print(f"{player.display_name}  ({player.civilization}, team {player.team_id})")
        print(f"  result       {player.result}"
              + (f"   rating {player.rating}" if player.rating else ""))
        print(f"  APM          {item.apm:.0f}  ({item.total_actions} actions)")
        print(f"  villagers    {item.villagers_queued}    military {item.military_queued}")
        for timing in item.ages:
            print(f"  {timing.age:14s} clicked {timing.clicked_label:>7s}"
                  f"   reached {timing.reached_label:>7s}")
        print()

    for warning in replay.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if args.json:
        export.write_json(replay, args.json)
        print(f"wrote {args.json}")
    if args.csv:
        export.write_events_csv(replay, args.csv)
        print(f"wrote {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
