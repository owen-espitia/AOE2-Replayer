import pytest

from aoe2ra.core.model import Player, Replay, format_time


@pytest.mark.parametrize(
    "ms,expected",
    [(0, "0:00"), (1000, "0:01"), (61_000, "1:01"), (3_600_000, "1:00:00"),
     (None, "-"), (-5, "0:00")],
)
def test_format_time(ms, expected):
    assert format_time(ms) == expected


def _player(number, team):
    return Player(
        number=number, name=f"P{number}", civilization_id=1, civilization="Britons",
        color_id=number - 1, color_hex="#fff", color_name="Blue", team_id=team,
    )


def _replay(players):
    return Replay(
        path="", filename="", file_size=0, save_version=68.9, game_version="VER 9.4",
        build=1, recorded_at=None, duration_ms=60_000, map_id=9, map_name="Arabia",
        map_size="Tiny", map_dimension=120, game_type="Random Map", speed="Standard",
        population_limit=200, victory="Conquest", starting_age="Dark",
        starting_resources="Standard", difficulty="Standard", ranked=True,
        multiplayer=True, cheats=False, lock_teams=True, treaty_length=0,
        lobby_name="", players=players,
    )


def test_matchup_1v1():
    assert _replay([_player(1, 2), _player(2, 3)]).matchup == "1v1"


def test_matchup_2v2():
    players = [_player(1, 2), _player(2, 2), _player(3, 3), _player(4, 3)]
    assert _replay(players).matchup == "2v2"


def test_player_lookup():
    replay = _replay([_player(1, 2), _player(2, 3)])
    assert replay.player(2).display_name == "P2"
    assert replay.player(9) is None
