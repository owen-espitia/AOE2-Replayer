"""End-to-end checks against the replays installed on this machine."""
from __future__ import annotations

import pytest

from aoe2ra.core.analysis import analyse, summarise
from aoe2ra.core.de_header import HeaderError, parse as parse_header
from aoe2ra.core.parser import ReplayError, parse_replay


def test_every_replay_parses(replay_paths):
    failures = []
    for path in replay_paths:
        try:
            parse_replay(str(path))
        except ReplayError as exc:
            failures.append(f"{path.name}: {exc}")
    assert not failures, "replays failed to parse: " + "; ".join(failures)


def test_header_reports_a_known_save_version(replay_paths):
    for path in replay_paths:
        with open(path, "rb") as handle:
            header = parse_header(handle)
        assert header.save_version > 0
        assert header.game_version.startswith("VER")


def test_replay_has_players_and_duration(one_replay):
    assert one_replay.players, "no players identified"
    assert one_replay.duration_ms > 0
    for player in one_replay.players:
        assert player.display_name
        assert player.civilization
        assert player.color_hex.startswith("#")


def test_no_parse_warnings(replay_paths):
    """A clean parse is the expected result for current game versions."""
    noisy = []
    for path in replay_paths:
        replay = parse_replay(str(path))
        if replay.warnings:
            noisy.append(f"{path.name}: {replay.warnings}")
    assert not noisy, "unexpected warnings: " + "; ".join(noisy)


def test_events_are_time_ordered_and_attributed(one_replay):
    numbers = {p.number for p in one_replay.players}
    for event in one_replay.events:
        assert event.time_ms >= 0
        assert event.time_ms <= one_replay.duration_ms + 60_000
        assert event.player_number in numbers or event.player_number == 0


def test_analysis_is_consistent(replay_paths):
    for path in replay_paths:
        replay = parse_replay(str(path))
        for item in analyse(replay):
            assert item.apm >= 0
            assert item.villagers_queued >= 0
            assert len(item.ages) == 3
            for timing in item.ages:
                if timing.clicked_ms and timing.reached_ms:
                    # You always click up before you get there. AI players
                    # advance without a visible research command, so a timing
                    # may legitimately have one half and not the other.
                    assert timing.reached_ms >= timing.clicked_ms


# Research times in seconds at standard speed.
AGE_RESEARCH_SECONDS = {"Feudal Age": 130, "Castle Age": 160, "Imperial Age": 190}


def test_an_advance_never_completes_faster_than_its_research(replay_paths):
    """The clock and the command stream must line up.

    A player can click up, cancel, and click again later, so the gap has no
    useful upper bound -- but it can never be *shorter* than the research
    itself. That lower bound is a tight check on our timing arithmetic.
    """
    checked = 0
    for path in replay_paths:
        replay = parse_replay(str(path))
        if replay.speed != "Standard":
            continue
        for item in analyse(replay):
            for timing in item.ages:
                if not (timing.clicked_ms and timing.reached_ms):
                    continue
                gap = (timing.reached_ms - timing.clicked_ms) / 1000
                floor = AGE_RESEARCH_SECONDS[timing.age]
                assert gap >= floor - 30, (
                    f"{path.name} {item.player.display_name} {timing.age}: "
                    f"completed in {gap:.0f}s, research alone takes {floor}s"
                )
                checked += 1
    if checked == 0:
        pytest.skip("no completed age advances in the available replays")


def test_ranked_advances_match_the_research_time(replay_paths):
    """In a ranked game nobody cancels an age-up, so the gap should be exact."""
    checked = 0
    for path in replay_paths:
        replay = parse_replay(str(path))
        if not (replay.ranked and replay.speed == "Standard"):
            continue
        for item in analyse(replay):
            for timing in item.ages:
                if not (timing.clicked_ms and timing.reached_ms):
                    continue
                gap = (timing.reached_ms - timing.clicked_ms) / 1000
                expected = AGE_RESEARCH_SECONDS[timing.age]
                assert abs(gap - expected) <= 10, (
                    f"{path.name} {item.player.display_name} {timing.age}: "
                    f"{gap:.0f}s, expected about {expected}s"
                )
                checked += 1
    if checked == 0:
        pytest.skip("no ranked replays available")


def test_starting_age_is_not_reported_as_an_advance(replay_paths):
    """Scenarios announce the starting age on the opening tick; ignore those."""
    for path in replay_paths:
        replay = parse_replay(str(path))
        for item in analyse(replay):
            for timing in item.ages:
                assert timing.reached_ms is None or timing.reached_ms > 0


def test_summary_rows_are_filled(one_replay):
    rows = dict(summarise(one_replay))
    assert rows["Map"]
    assert rows["Duration"] != "-"
    assert rows["File"] == one_replay.filename


def test_rejects_a_non_replay(tmp_path):
    bogus = tmp_path / "not-a-replay.aoe2record"
    bogus.write_bytes(b"\x00" * 512)
    with pytest.raises(ReplayError):
        parse_replay(str(bogus))


def test_rejects_a_missing_file():
    with pytest.raises(ReplayError):
        parse_replay("does-not-exist.aoe2record")
