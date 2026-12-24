import csv
import json

from aoe2ra.core import export


def test_json_export_round_trips(one_replay, tmp_path):
    target = tmp_path / "out.json"
    export.write_json(one_replay, str(target))
    data = json.loads(target.read_text(encoding="utf-8"))
    assert data["match"]["map"] == one_replay.map_name
    assert len(data["players"]) == len(one_replay.players)
    assert data["file"]["name"] == one_replay.filename


def test_events_csv_has_a_row_per_event(one_replay, tmp_path):
    target = tmp_path / "events.csv"
    export.write_events_csv(one_replay, str(target))
    rows = list(csv.DictReader(target.open(encoding="utf-8")))
    assert len(rows) == len(one_replay.events)
    if rows:
        assert rows[0]["time"]


def test_summary_csv_has_a_row_per_player(one_replay, tmp_path):
    target = tmp_path / "summary.csv"
    export.write_summary_csv(one_replay, str(target))
    rows = list(csv.DictReader(target.open(encoding="utf-8")))
    assert len(rows) == len(one_replay.players)
