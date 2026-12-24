"""Find the replay folders Age of Empires II: DE writes to."""
from __future__ import annotations

import os
from pathlib import Path

REPLAY_SUFFIX = ".aoe2record"
# The game also writes these; they parse with the same code path.
RELATED_SUFFIXES = (".aoe2record", ".aoe2mpgame", ".aoe2spgame")


def candidate_roots() -> list[Path]:
    """Directories the game is known to use, on this machine."""
    roots: list[Path] = []
    home = Path.home()
    roots.append(home / "Games" / "Age of Empires 2 DE")
    userprofile = os.environ.get("USERPROFILE")
    if userprofile:
        roots.append(Path(userprofile) / "Games" / "Age of Empires 2 DE")
    onedrive = os.environ.get("OneDrive")
    if onedrive:
        roots.append(Path(onedrive) / "Games" / "Age of Empires 2 DE")
    # Deduplicate while keeping order.
    seen: set[str] = set()
    unique: list[Path] = []
    for root in roots:
        key = str(root).lower()
        if key not in seen:
            seen.add(key)
            unique.append(root)
    return [r for r in unique if r.is_dir()]


def savegame_dirs() -> list[Path]:
    """Every per-profile ``savegame`` folder found under the game's roots."""
    found: list[Path] = []
    for root in candidate_roots():
        try:
            profiles = sorted(p for p in root.iterdir() if p.is_dir())
        except OSError:
            continue
        for profile in profiles:
            savegame = profile / "savegame"
            if savegame.is_dir():
                found.append(savegame)
    return found


def find_replays(extra_dirs: list[Path] | None = None) -> list[Path]:
    """All replay files in the game's folders, newest first."""
    directories = savegame_dirs()
    directories.extend(extra_dirs or [])

    files: dict[str, Path] = {}
    for directory in directories:
        try:
            entries = list(directory.rglob("*"))
        except OSError:
            continue
        for entry in entries:
            if entry.is_file() and entry.suffix.lower() == REPLAY_SUFFIX:
                files[str(entry).lower()] = entry

    def mtime(path: Path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0

    return sorted(files.values(), key=mtime, reverse=True)
