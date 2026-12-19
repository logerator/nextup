import json
from pathlib import Path

from nextup.gamedata import Item, Level, max_level
from nextup.source import read_source, time_to_seconds

SRC = Path(__file__).parent / "fixtures" / "source" / "home"
raw_cannon = json.loads((SRC / "defenses" / "cannon.json").read_text(encoding="utf-8"))
raw_queen = json.loads((SRC / "heroes" / "archer-queen.json").read_text(encoding="utf-8"))


def by_slug(slug):
    return next(i for i in read_source(SRC) if i.slug == slug)


def test_reads_only_listed_folders():
    assert {i.slug for i in read_source(SRC)} == {"cannon", "archer-queen", "hero-hall"}


def test_normalises_building_fields():
    c = by_slug("cannon")
    assert c.data_id == 1000008 and c.track == "builder" and c.name == "Cannon"
    assert c.levels[0].resource == "gold"
    assert c.levels[0].cost == raw_cannon["levels"][0]["buildCost"]
    assert c.levels[0].seconds == time_to_seconds(raw_cannon["levels"][0]["buildTime"])
    assert c.levels[2].town_hall_required == 2
    assert c.counts[1] == 2


def test_normalises_hero_fields():
    q = by_slug("archer-queen")
    assert q.track == "hero" and q.levels[0].resource == "dark_elixir" and q.counts == {}
    assert q.levels[0].hero_hall_required == raw_queen["levels"][0]["heroHallLevelRequired"]


def test_skips_other_resources_and_supercharge_levels():
    assert [l.level for l in by_slug("cannon").levels] == [1, 2, 3]
    assert all(l.resource in {"gold", "elixir", "dark_elixir"} for i in read_source(SRC) for l in i.levels)


def test_time_to_seconds():
    assert time_to_seconds({"days": 1, "hours": 2, "minutes": 3, "seconds": 4}) == 93784


def test_max_level_respects_requirements():
    item = Item(1, "x", "X", "defense", "builder",
                (Level(1, 0, "gold", 0, 1, None), Level(2, 0, "gold", 0, 5, None), Level(3, 0, "gold", 0, 9, None)), {})
    assert (max_level(item, 4, 0), max_level(item, 5, 0), max_level(item, 9, 0)) == (1, 2, 3)


def test_max_level_respects_hero_hall():
    hero = Item(2, "h", "H", "hero", "hero",
                (Level(1, 0, "dark_elixir", 0, None, 1), Level(2, 0, "dark_elixir", 0, None, 3)), {})
    assert (max_level(hero, 18, 0), max_level(hero, 18, 1), max_level(hero, 18, 3)) == (0, 1, 2)


def test_reads_counts_after_merges():
    c = by_slug("cannon")
    assert c.counts[3] == 2 and c.counts_after_merges == {3: 1}
