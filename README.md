# AoE2 Replay Analyzer

A desktop application for reviewing **Age of Empires II: Definitive Edition**
replays (`.aoe2record`). It finds the replays the game has already saved, reads
them, and shows build orders, age timings, action rates, production totals and
chat — side by side for every player in the match.

![Playback](docs/playback.png)

## What it shows

| Tab | Contents |
| --- | --- |
| **Overview** | Map and settings, a card per player (civ, team, colour, ladder rating, APM, villagers, military, age timings), and the full age-timing table. |
| **Playback** | Watch the match from above on the real terrain, with an in-game style player bar showing each side's age and running totals. Play, rewind, step, scrub, 1x to 32x, zoom and pan, and a follow-camera mode. |
| **Timeline** | Actions per minute for each player across the match, with age advances marked, plus a breakdown of what those actions were. |
| **Build order** | Every building, unit, technology and age advance in order, filterable by player and by type. |
| **Production** | Per-player totals: units queued, buildings placed and technologies researched, each with the time it first appeared. |
| **Chat** | Player chat and the game's own notifications. |

![Overview](docs/overview.png)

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

## The playback view

![Following a player's camera](docs/playback-follow.png)

### Controls

| | |
| --- | --- |
| **Space** | play / pause |
| **R** | rewind (play backwards) |
| **← →** | step back / forward 10 seconds |
| **Home / End** | jump to start / end |
| **+ −** or scroll | zoom |
| drag | pan |
| double-click | reset the view |

The transport bar has the same moves as buttons: jump to start, back 30s, back
10s, rewind, play, forward 10s, forward 30s, jump to end, plus a scrubber and a
speed selector from 1x to 32x. Rewind and play run in opposite directions and
each stops at its end of the match.

**Follow** locks the view to a player's camera and zooms in, so you watch the
match roughly as they saw it rather than from above. Only the player who
recorded the replay has a camera track, so that is usually the only entry.

### The player bar

Each panel shows the player's colour, name, civilisation, the age they are in
at the moment being shown, and four running totals. Those totals are
*cumulative orders*, not live counts — the file records that a villager was
queued, never that it was trained, died or was deleted. The panel says
"queued" and "placed" for that reason. A player who resigns is marked **OUT**.

Resources, population and score are not shown because a replay does not contain
them. Nothing here is estimated.

### What is real, and what is not

**Real.** The terrain, elevation and every object on the map at the opening
tick all come out of the header. Buildings appear at the instant their
placement was ordered. The moving dots are commands — a move, an attack-move,
an order — fading out over twenty-five seconds, so you see where each player
was acting. The dashed rectangle is the recorder's camera.

**Not simulated.** A `.aoe2record` file stores commands, not game state; the
game reproduces a match by re-running its own engine. CaptureAge can show you
every unit because it works alongside that engine. Reconstructing unit
positions here would mean reimplementing Age of Empires II, so this view does
not try: there are no units, only the orders that moved them, and no combat,
gathering or build completion. Resources are drawn as they were at the start,
because nothing records when a gold pile ran out.

Terrain needs the map section of the header, which parses on everything the
current game writes (save version 68.9). On save 66.6 replays it is not found,
and the view falls back to commands on a blank board and says so.

## How the parsing works

A `.aoe2record` file is two parts: a zlib-compressed header describing the
lobby, and an uncompressed stream of every command issued during the match.

* **The body** is read with [`mgz`](https://github.com/happyleavesaoc/aoc-mgz),
  which handles the command stream well and is largely version-independent.
* **The terrain and starting objects** are read by `aoe2ra/core/gamemap.py`.
  `mgz` never reaches them, because its lobby parser fails first. Rather than
  counting bytes from a lobby layout that changes every patch, this finds the
  map section by its own signature — the width, height and zone count that open
  it — and validates the result by shape, so a wrong guess is rejected instead
  of drawn.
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
    gamemap.py     terrain grid and starting objects
    parser.py      command stream -> Replay
    playback.py    board state and per-player totals at any instant
    model.py       Replay, Player, Event, ChatMessage
    analysis.py    APM, age timings, build orders, tallies
    reference.py   civ / unit / tech / map name lookups
    discovery.py   finds the game's savegame folders
    export.py      JSON and CSV output
  ui/              PySide6 window, views, charts, HUD and the playback canvas
  cli.py           terminal front end
```

## Licence

MIT. Reference data comes from `aocref`; replay body parsing from `mgz`, both MIT.
