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
