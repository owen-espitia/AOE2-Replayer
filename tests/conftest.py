"""Shared fixtures. Tests that need real replays skip when none are installed."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aoe2ra.core.discovery import find_replays  # noqa: E402


def _samples() -> list[Path]:
    local = ROOT / "tests" / "replays"
    if local.is_dir():
        found = sorted(local.glob("*.aoe2record"))
        if found:
            return found
    return find_replays()


SAMPLES = _samples()


@pytest.fixture(scope="session")
def replay_paths() -> list[Path]:
    if not SAMPLES:
        pytest.skip("no .aoe2record files available on this machine")
    return SAMPLES


@pytest.fixture(scope="session")
def one_replay(replay_paths):
    from aoe2ra.core.parser import parse_replay

    return parse_replay(str(replay_paths[0]))
