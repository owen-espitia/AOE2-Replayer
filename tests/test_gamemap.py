from array import array

import pytest

from aoe2ra.core.gamemap import (
    classify,
    find_map_offset,
    looks_like_terrain,
    terrain_color,
)


@pytest.mark.parametrize(
    "name,player,expected",
    [
        ("Tree (Dragon)", 0, "tree"),
        ("Pine Forest", 0, "tree"),
        ("Gold Mine", 0, "gold"),
        ("Stone Mine", 0, "stone"),
        ("Fruit Bush", 0, "berry"),
        ("Sheep", 0, "animal"),
        ("Wild Boar", 0, "animal"),
        ("Shore Fish", 0, "fish"),
        ("Cactus", 0, "decor"),
        ("Town Center", 1, "building"),
        ("Villager", 1, "unit"),
        ("Scout Cavalry", 1, "unit"),
    ],
)
def test_classification(name, player, expected):
    assert classify(name, player) == expected


def test_terrain_colour_is_a_hex_string():
    assert terrain_color(0, 2).startswith("#")
    # An id the dataset has never heard of must still yield something drawable.
    assert terrain_color(250, 2).startswith("#")


def _grid(values, elevations=None):
    return array("B", values), array("B", elevations or [1] * len(values))


def test_real_looking_terrain_is_accepted():
    # One dominant terrain with a little variety: an ordinary map.
    terrain, elevation = _grid([6] * 900 + [48] * 80 + [2] * 20)
    assert looks_like_terrain(terrain, elevation)


def test_noise_is_rejected():
    # A wrong anchor gives near-uniform random bytes across the whole range.
    terrain, elevation = _grid([i % 256 for i in range(4096)])
    assert not looks_like_terrain(terrain, elevation)


def test_flat_single_terrain_is_rejected():
    terrain, elevation = _grid([6] * 1000)
    assert not looks_like_terrain(terrain, elevation)


def test_absurd_elevation_is_rejected():
    terrain, elevation = _grid([6] * 900 + [1] * 100, [200] * 1000)
    assert not looks_like_terrain(terrain, elevation)


def test_find_map_offset_locates_the_signature():
    import struct
    buffer = b"\x00" * 64 + struct.pack("<III", 120, 120, 8) + b"\x00" * 64
    assert find_map_offset(buffer, 120) == 64


def test_find_map_offset_rejects_an_absurd_zone_count():
    import struct
    buffer = b"\x00" * 32 + struct.pack("<III", 120, 120, 999999)
    assert find_map_offset(buffer, 120) is None
