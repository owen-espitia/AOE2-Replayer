"""Transport and view controls, driven the way a user would."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from aoe2ra.core.parser import parse_replay

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from aoe2ra.ui.playback_view import MAX_ZOOM, STEP_SMALL_MS, PlaybackView  # noqa: E402


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


@pytest.fixture
def view(app, one_replay):
    widget = PlaybackView()
    widget.load(one_replay, [])
    yield widget
    widget.pause()
    widget.deleteLater()


def test_opens_at_the_start(view):
    assert view._time_ms == 0


def test_stepping_backwards_rewinds(view):
    view.set_time(120_000)
    view.step(-STEP_SMALL_MS)
    assert view._time_ms == 120_000 - STEP_SMALL_MS


def test_stepping_cannot_go_before_the_start(view):
    view.set_time(2_000)
    view.step(-STEP_SMALL_MS)
    assert view._time_ms == 0


def test_stepping_cannot_run_past_the_end(view):
    view.set_time(view.playback.duration_ms - 1_000)
    view.step(STEP_SMALL_MS * 10)
    assert view._time_ms == view.playback.duration_ms


def test_rewind_sets_a_negative_direction(view):
    view.set_time(60_000)
    view.toggle_rewind()
    assert view._playing and view._direction == -1
    view.pause()


def test_rewind_moves_the_clock_backwards(view):
    view.set_time(60_000)
    view.toggle_rewind()
    for _ in range(5):
        view._tick()
    view.pause()
    assert view._time_ms < 60_000


def test_rewinding_stops_at_the_start(view):
    view.set_time(200)
    view.toggle_rewind()
    for _ in range(50):
        view._tick()
    assert view._time_ms == 0
    assert not view._playing


def test_rewind_from_the_start_wraps_to_the_end(view):
    view.set_time(0)
    view.play(direction=-1)
    assert view._time_ms == view.playback.duration_ms
    view.pause()


def test_play_and_rewind_are_mutually_exclusive(view):
    view.play()
    assert view._direction == 1
    view.toggle_rewind()
    assert view._playing and view._direction == -1
    view.toggle_play()
    assert view._playing and view._direction == 1
    view.pause()
    assert not view._playing


def test_zoom_is_clamped(view):
    view.canvas.set_zoom(0.01)
    assert view.canvas.zoom == 1.0
    view.canvas.set_zoom(10_000)
    assert view.canvas.zoom == MAX_ZOOM


def test_reset_view_returns_to_the_whole_map(view):
    view.canvas.set_zoom(5.0)
    view.canvas.focus = (10.0, 10.0)
    view._reset_view()
    assert view.canvas.zoom == 1.0
    assert view.canvas.follow_player is None
    half = view.playback.dimension / 2
    assert view.canvas.focus == (half, half)


def test_projection_round_trips(view):
    from PySide6.QtCore import QPointF

    view.canvas.resize(900, 600)
    view.canvas.set_zoom(2.5)
    for point in ((10.0, 20.0), (60.0, 60.0), (100.0, 35.0)):
        screen = view.canvas._project(*point)
        back = view.canvas._unproject(QPointF(screen))
        assert abs(back[0] - point[0]) < 0.01
        assert abs(back[1] - point[1]) < 0.01


def test_following_a_player_tracks_their_camera(app, replay_paths):
    for path in replay_paths:
        replay = parse_replay(str(path))
        if not replay.camera_tracks:
            continue
        number = sorted(replay.camera_tracks)[0]
        widget = PlaybackView()
        widget.load(replay, [])
        widget.canvas.follow_player = number
        widget.set_time(replay.duration_ms // 2)
        expected = widget.canvas.snapshot.cameras.get(number)
        if expected is not None:
            assert widget.canvas.focus == pytest.approx(expected)
        widget.pause()
        widget.deleteLater()
        return
    pytest.skip("no camera tracks available")


def test_hud_reports_the_same_numbers_as_the_engine(view):
    moment = view.playback.duration_ms // 2
    view.set_time(moment)
    for number, panel in view.player_bar.panels.items():
        state = view.playback.player_state(number, moment)
        assert panel.values["villagers_queued"].text() == f"{state.villagers_queued:,}"
        assert panel.values["buildings"].text() == f"{state.buildings:,}"
