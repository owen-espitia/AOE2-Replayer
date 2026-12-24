from aoe2ra.core import reference as ref


def test_known_civilisations():
    assert ref.civilization(28) == "Khmer"
    assert ref.civilization(33) == "Tatars"
    assert ref.civilization(57) == "Muisca"


def test_unknown_ids_degrade_gracefully():
    assert ref.civilization(99_999).startswith("Civ ")
    assert ref.technology(99_999).startswith("Tech ")
    assert ref.obj(99_999).startswith("Object ")


def test_age_technologies():
    assert ref.technology(101) == "Feudal Age"
    assert ref.technology(102) == "Castle Age"
    assert ref.technology(103) == "Imperial Age"


def test_objects_and_maps():
    assert ref.obj(83) == "Villager"
    assert ref.obj(70) == "House"
    assert ref.map_name(9) == "Arabia"


def test_settings_labels():
    assert ref.speed_name(1.69) == "Standard"
    assert ref.map_size_name(120) == "Tiny"
    assert ref.map_size_name(200) == "Normal"
    assert ref.color_name(0) == "Blue"
    assert ref.color_hex(0).startswith("#")


def test_villager_detection():
    assert ref.is_villager(83)
    assert not ref.is_villager(4)
