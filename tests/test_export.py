import json
from pathlib import Path

import pytest

from nextup.export import ExportError, InProgress, Owned, parse_export

ROOT = Path(__file__).parents[1]
FIXTURE = (ROOT / "tests" / "fixtures" / "village-th10.json").read_text(encoding="utf-8")


def test_reads_town_hall_and_tag():
    v = parse_export(FIXTURE)
    assert (v.town_hall, v.tag, v.timestamp) == (10, "#TEST0001", 1797663348)


def test_groups_counts_and_timers():
    v = parse_export(FIXTURE)
    assert Owned(1000008, 11, 4) in v.owned and Owned(1000008, 12, 1) in v.owned
    assert InProgress(1000008, 12, 3600) in v.in_progress
    assert InProgress(28000001, 38, 7200) in v.in_progress
    assert sum(o.count for o in v.owned if o.data_id == 1000008) == 6


def test_ignores_entries_without_level_and_other_sections():
    v = parse_export(FIXTURE)
    ids = {o.data_id for o in v.owned}
    assert 1000097 not in ids
    assert not ids & {93000000, 18000000, 8000029}


def test_accepts_dict_and_bytes():
    assert parse_export(json.loads(FIXTURE)) == parse_export(FIXTURE.encode())


@pytest.mark.parametrize("bad", ["", "not json", "[]", '{"tag":"#X"}', '{"buildings":[]}'])
def test_rejects_unusable_input(bad):
    with pytest.raises(ExportError):
        parse_export(bad)


def test_real_sample_parses_if_present():
    p = ROOT / "samples" / "my-village.json"
    if not p.exists():
        pytest.skip("no private sample")
    v = parse_export(p.read_text(encoding="utf-8-sig"))
    assert v.town_hall >= 1 and v.owned


@pytest.mark.parametrize("entry", [
    {"data": 1000008, "lvl": 1, "cnt": 1001},
    {"data": 1000008, "lvl": 1, "timer": 10**15},
    {"data": 1000008, "lvl": 1, "timer": -1},
])
def test_rejects_out_of_range_entries(entry):
    raw = json.loads(FIXTURE)
    raw["buildings"].append(entry)
    with pytest.raises(ExportError):
        parse_export(raw)


@pytest.mark.parametrize("ts", [10**15, -10**12, -1])
def test_rejects_out_of_range_timestamp(ts):
    raw = dict(json.loads(FIXTURE), timestamp=ts)
    with pytest.raises(ExportError):
        parse_export(raw)


TH = {"data": 1000001, "lvl": 10}


@pytest.mark.parametrize("buildings, builder_base, expected", [
    ([TH, {"data": 1000015, "lvl": 6, "cnt": 5}], [{"data": 1000065, "lvl": 5, "cnt": 1}], 6),  # maxed B.O.B Control adds one
    ([TH, {"data": 1000015, "lvl": 6, "cnt": 5}], [{"data": 1000065, "lvl": 4, "cnt": 1}], 5),  # not maxed yet
    ([TH, {"data": 1000015, "lvl": 6, "cnt": 4}, {"data": 1000015, "lvl": 6, "timer": 60}], [], 5),  # hut mid-upgrade
    ([TH], [], None),  # no huts in the export: unknown
])
def test_counts_builders(buildings, builder_base, expected):
    assert parse_export({"buildings": buildings, "buildings2": builder_base}).builders == expected
