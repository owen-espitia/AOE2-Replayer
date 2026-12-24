# AoE2 Replay Analyzer

A desktop application for reviewing **Age of Empires II: Definitive Edition**
replays (`.aoe2record`). It finds the replays the game has already saved, reads
them, and shows build orders, age timings, action rates, production totals and
chat — side by side for every player in the match.

![Overview](docs/overview.png)

## What it shows

| Tab | Contents |
| --- | --- |
| **Overview** | Map and settings, a card per player (civ, team, colour, ladder rating, APM, villagers, military, age timings), and the full age-timing table. |
| **Timeline** | Actions per minute for each player across the match, with age advances marked, plus a breakdown of what those actions were. |
| **Build order** | Every building, unit, technology and age advance in order, filterable by player and by type. |
| **Production** | Per-player totals: units queued, buildings placed and technologies researched, each with the time it first appeared. |
| **Map** | Where each player built, plotted on the map grid. Later placements are drawn brighter. |
| **Chat** | Player chat and the game's own notifications. |

Any replay can be exported to JSON (the complete analysis) or CSV (the event
log, or a one-row-per-player summary) from the **File** menu.

## Running it

Requires Python 3.10 or newer.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m aoe2ra
```

On Windows you can also just double-click `run.bat`, or from PowerShell:

```powershell
.\run.ps1
```

The app scans your Age of Empires II: DE folder on startup
(`%USERPROFILE%\Games\Age of Empires 2 DE\<profile>\savegame`). You can also use
**File ▸ Open**, pass a path on the command line, or drag an `.aoe2record` file
onto the window.

### Command line

```powershell
.\.venv\Scripts\python.exe -m aoe2ra.cli --list
.\.venv\Scripts\python.exe -m aoe2ra.cli "path\to\replay.aoe2record"
.\.venv\Scripts\python.exe -m aoe2ra.cli replay.aoe2record --json out.json
```

## How the parsing works

A `.aoe2record` file is two parts: a zlib-compressed header describing the
lobby, and an uncompressed stream of every command issued during the match.

* **The body** is read with [`mgz`](https://github.com/happyleavesaoc/aoc-mgz),
  which handles the command stream well and is largely version-independent.
* **The header** is read by `aoe2ra/core/de_header.py`, written for this
  project. `mgz`'s own header parser is pinned to the save versions that
  existed when it was last released and fails on current DE patches (save
  version 68.9, build 188329), which add a trailing string to every player
  slot. Our parser handles that, and is deliberately tolerant: trailing
  per-slot strings are detected by their marker rather than by a version check,
  and everything after the player table is best-effort, so a future layout
  change costs you some lobby metadata instead of the whole file.

Tested against save versions 66.6 and 68.9, on 1v1 ranked games, multiplayer
lobbies, games against the AI, and single-player scenarios.

### What the numbers mean

A replay records **commands, not game state**. Everything here describes what a
player *ordered*, not what the game resolved:

* Units are **queued**, not necessarily trained — a cancelled queue still counts.
* Buildings are **placed**, not necessarily completed.
* Age timings are reported twice: **clicked**, from the research command, and
  **reached**, from the notification the game itself broadcasts on completion.
  AI players advance without a visible research command, so they often have a
  "reached" time and no "clicked" time.
* **APM** is total commands divided by match length on the in-game clock. It
  counts every command the game recorded, so it runs higher than the figures
  some tools quote after filtering.
* **Win/loss** is inferred from resignations, because the format does not store
  a result. A match that ended any other way shows as *Undetermined*.
* **Ladder ratings** come from the post-game block and are only present in
  ranked multiplayer games.

## Development

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
```

The test suite runs against whatever replays are installed on the machine; it
skips if there are none. Drop files into `tests/replays/` to pin a fixed set.

```
src/aoe2ra/
  core/
    de_header.py   DE lobby header parser (the version-sensitive part)
    parser.py      command stream -> Replay
    model.py       Replay, Player, Event, ChatMessage
    analysis.py    APM, age timings, build orders, tallies
    reference.py   civ / unit / tech / map name lookups
    discovery.py   finds the game's savegame folders
    export.py      JSON and CSV output
  ui/              PySide6 window, views and charts
  cli.py           terminal front end
```

## Licence

MIT. Reference data comes from `aocref`; replay body parsing from `mgz`, both MIT.
