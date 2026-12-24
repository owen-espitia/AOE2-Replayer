"""Playback reconstruction, checked against the replays on this machine."""
from __future__ import annotations

import pytest

from aoe2ra.core.parser import parse_replay
from aoe2ra.core.playback import Playback


@pytest.fixture(scope="module")
def playback(one_replay):
    return Playback(one_replay)


def test_buildings_only_accumulate(playback):
    """Nothing a player built ever un-builds, so counts must be monotonic."""
    previous = 0
    for fraction in range(0, 11):
        count = len(playback.snapshot(playback.duration_ms * fraction // 10).buildings)
        assert count >= previous
        previous = count


def test_nothing_exists_before_it_was_ordered(playback):
    for building in playback.snapshot(playback.duration_ms).buildings:
        assert building.time_ms <= playback.duration_ms
    early = playback.snapshot(0)
    assert all(b.time_ms == 0 for b in early.buildings)


def test_time_is_clamped_to_the_match(playback):
    assert playback.snapshot(-5_000).time_ms == 0
    assert playback.snapshot(playback.duration_ms * 10).time_ms == playback.duration_ms


def test_activity_fades_out_of_the_window(playback):
    trail = 10_000
    snapshot = playback.snapshot(playback.duration_ms // 2, trail_ms=trail)
    for item in snapshot.activity:
        assert 0.0 <= item.freshness <= 1.0


def test_activity_window_holds_fewer_commands_than_the_whole_match(playback):
    narrow = playback.snapshot(playback.duration_ms, trail_ms=1_000)
    wide = playback.snapshot(playback.duration_ms, trail_ms=10_000_000)
    assert len(narrow.activity) <= len(wide.activity)


def test_every_drawn_thing_sits_on_the_map(playback):
    """A coordinate outside the grid means the projection would draw off-map."""
    limit = playback.dimension
    snapshot = playback.snapshot(playback.duration_ms)
    for building in snapshot.buildings:
        assert 0 <= building.x <= limit and 0 <= building.y <= limit
    for item in snapshot.activity:
        assert 0 <= item.x <= limit and 0 <= item.y <= limit
    for x, y in snapshot.cameras.values():
        assert 0 <= x <= limit and 0 <= y <= limit


def test_start_positions_belong_to_real_players(playback):
    numbers = {p.number for p in playback.replay.players}
    assert set(playback.start_positions) <= numbers


def test_current_version_replays_carry_terrain(replay_paths):
    """Save 68.9 is what the live game writes; terrain must parse for it."""
    checked = 0
    for path in replay_paths:
        replay = parse_replay(str(path))
        if replay.save_version < 68.0:
            continue
        checked += 1
        assert replay.map_data is not None, f"{path.name}: no terrain"
        game_map = replay.map_data.game_map
        assert game_map.dimension >= 20
        assert len(game_map.terrain) == game_map.tile_count
        assert len(game_map.elevation) == game_map.tile_count
    if checked == 0:
        pytest.skip("no current-version replays available")


def test_camera_track_starts_at_the_recorder_s_base(replay_paths):
    """The replay opens looking at whoever saved it."""
    checked = 0
    for path in replay_paths:
        replay = parse_replay(str(path))
        if not replay.camera_tracks or replay.map_data is None:
            continue
        starts = replay.map_data.start_positions
        for number, track in replay.camera_tracks.items():
            if number not in starts or not track:
                continue
            _, x, y = track[0]
            base_x, base_y = starts[number]
            assert abs(x - base_x) < 12 and abs(y - base_y) < 12, (
                f"{path.name}: camera opens at ({x},{y}), base is {starts[number]}"
            )
            checked += 1
    if checked == 0:
        pytest.skip("no camera tracks with known start positions")


def test_playback_survives_a_replay_without_terrain(replay_paths):
    for path in replay_paths:
        replay = parse_replay(str(path))
        if replay.map_data is not None:
            continue
        pb = Playback(replay)
        assert pb.dimension > 0
        assert pb.resources == []
        pb.snapshot(pb.duration_ms)  # must not raise
        return
    pytest.skip("every available replay has terrain")


# -- per-player live state --------------------------------------------------

def test_counters_only_grow(playback):
    """Every counter is a running total of orders, so none may ever fall."""
    previous = {n: (0, 0, 0, 0) for n in playback.player_numbers}
    for fraction in range(0, 11):
        moment = playback.duration_ms * fraction // 10
        for number in playback.player_numbers:
            state = playback.player_state(number, moment)
            current = (state.villagers_queued, state.military_queued,
                       state.buildings, state.technologies)
            assert all(now >= before for now, before in zip(current, previous[number]))
            previous[number] = current


def test_age_never_goes_backwards(playback):
    for number in playback.player_numbers:
        last = 0
        for fraction in range(0, 21):
            moment = playback.duration_ms * fraction // 20
            index = playback.player_state(number, moment).age_index
            assert index >= last
            last = index


def test_everyone_starts_in_the_dark_age(playback):
    for number in playback.player_numbers:
        state = playback.player_state(number, 0)
        assert state.age == "Dark Age"
        assert state.villagers_queued == 0
        assert state.buildings == 0


def test_resignation_sticks(replay_paths):
    for path in replay_paths:
        replay = parse_replay(str(path))
        pb = Playback(replay)
        for player in replay.players:
            if player.resigned_at_ms is None:
                continue
            before = pb.player_state(player.number, player.resigned_at_ms - 1000)
            after = pb.player_state(player.number, player.resigned_at_ms + 1000)
            assert not before.resigned
            assert after.resigned
            assert pb.player_state(player.number, pb.duration_ms).resigned
            return
    pytest.skip("no resignations in the available replays")


def test_final_counts_match_the_analysis(one_replay):
    """The playback totals and the Production tab must not disagree."""
    from aoe2ra.core.analysis import analyse

    pb = Playback(one_replay)
    for item in analyse(one_replay):
        state = pb.player_state(item.player.number, pb.duration_ms)
        assert state.villagers_queued == item.villagers_queued
        assert state.military_queued == item.military_queued
