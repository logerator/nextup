from nextup.export import InProgress, Owned, Village
from nextup.gamedata import GameData, Item, Level
from nextup.planner import MAX_DAYS, Settings, make_plan

TH_ID = 1000001
A, B, H, HH = 1, 2, 3, 4


def levels(*specs, resource="gold"):
    """specs: (cost, seconds, town_hall_required, hero_hall_required) per level, from level 1."""
    return tuple(Level(i + 1, c, resource, s, th, hh) for i, (c, s, th, hh) in enumerate(specs))


def item(data_id, lv, counts=None, track="builder", slug=None):
    return Item(data_id, slug or f"item-{data_id}", f"Item {data_id}", "hero" if track == "hero" else "defense",
                track, lv, counts or {})


def data(*items, loot=None):
    return GameData({i.data_id: i for i in items}, loot or {}, "2026-12-19T00:00:00+00:00")


def village(th, owned, in_progress=()):
    return Village("#TEST0001", 1797663348, th, (Owned(TH_ID, th, 1), *owned), tuple(in_progress))


def settings(builders=1, checkins=24, play=0, goal="max_town_hall", gold=0, elixir=0, dark=0):
    return Settings(builders, checkins, play, goal, {"gold": gold, "elixir": elixir, "dark_elixir": dark})


THREE_FREE = levels((0, 100, 1, None), (0, 100, 1, None), (0, 100, 1, None))


def spans(plan):
    return [(s.data_id, s.from_level, s.to_level, s.builder, s.start_s, s.end_s) for s in plan.steps]


def test_single_builder_runs_steps_in_level_order():
    plan = make_plan(village(5, [Owned(A, 1, 1)]), data(item(A, THREE_FREE, {5: 1})), settings())
    assert spans(plan) == [(A, 1, 2, 1, 0, 100), (A, 2, 3, 1, 3600, 3700)]
    assert (plan.finish_s, plan.unfinished, plan.unknown_items) == (3700, 0, 0)


def test_two_builders_work_in_parallel():
    lv = levels((0, 100, 1, None), (0, 100, 1, None))
    plan = make_plan(village(5, [Owned(A, 1, 2)]), data(item(A, lv, {5: 2})), settings(builders=2))
    assert spans(plan) == [(A, 1, 2, 1, 0, 100), (A, 1, 2, 2, 0, 100)]


def test_waits_for_next_checkin_after_finishing():
    lv = levels((0, 3600, 1, None), (0, 3600, 1, None), (0, 3600, 1, None))
    plan = make_plan(village(5, [Owned(A, 1, 1)]), data(item(A, lv, {5: 1})), settings(checkins=1))
    assert plan.steps[0].start_s == 0
    assert plan.steps[1].start_s == 86400


def test_in_progress_upgrade_holds_a_builder_until_done():
    lv = levels((0, 100, 1, None), (0, 100, 1, None))
    v = village(5, [Owned(A, 1, 1), Owned(A, 1, 1)], [InProgress(A, 1, 5000)])
    plan = make_plan(v, data(item(A, lv, {5: 2})), settings())
    assert spans(plan) == [(A, 1, 2, 1, 7200, 7300)]
    assert plan.finish_s == 7300


def test_more_in_progress_than_builders():
    lv = levels((0, 100, 1, None), (0, 100, 1, None))
    v = village(5, [Owned(A, 1, 1), Owned(A, 1, 1), Owned(A, 1, 1)],
                [InProgress(A, 1, 5000), InProgress(A, 1, 9000)])
    plan = make_plan(v, data(item(A, lv, {5: 3})), settings())
    assert spans(plan) == [(A, 1, 2, 1, 7200, 7300)]
    assert plan.finish_s == 9000  # the second timer still runs to the end


def test_missing_instances_are_built_from_level_0():
    lv = levels((0, 100, 1, None))
    plan = make_plan(village(5, [Owned(A, 1, 1)]), data(item(A, lv, {5: 2})), settings())
    assert spans(plan) == [(A, 0, 1, 1, 0, 100)]


def test_heroes_first_puts_hero_steps_first():
    building = item(B, levels((0, 900, 1, None), (0, 900, 1, None)), {5: 1})
    hero = item(H, levels((0, 500, None, None), (0, 500, None, None), resource="dark_elixir"), track="hero")
    v = village(5, [Owned(B, 1, 1), Owned(H, 1, 1)])
    assert make_plan(v, data(building, hero), settings(goal="heroes_first")).steps[0].data_id == H
    assert make_plan(v, data(building, hero), settings(goal="max_town_hall")).steps[0].data_id == B


def test_respects_town_hall_and_hero_hall_caps():
    building = item(A, levels((0, 100, 1, None), (0, 100, 5, None), (0, 100, 6, None)), {5: 1})
    hero = item(H, levels((0, 100, None, 1), (0, 100, None, 2), resource="dark_elixir"), track="hero")
    hero_hall = item(HH, levels((0, 100, 1, None)), {5: 1}, slug="hero-hall")
    v = village(5, [Owned(A, 1, 1), Owned(H, 1, 1), Owned(HH, 1, 1)])
    plan = make_plan(v, data(building, hero, hero_hall), settings())
    assert [(s.data_id, s.to_level) for s in plan.steps] == [(A, 2)]


def test_hero_waits_for_hero_hall_upgrade():
    hero = item(H, levels((0, 100, None, 1), (0, 100, None, 2), resource="dark_elixir"), track="hero")
    hero_hall = item(HH, levels((0, 100, 1, None), (0, 7200, 1, None)), {5: 1}, slug="hero-hall")
    v = village(5, [Owned(H, 1, 1), Owned(HH, 1, 1)])
    plan = make_plan(v, data(hero, hero_hall), settings(builders=2))
    assert spans(plan) == [(HH, 1, 2, 1, 0, 7200), (H, 1, 2, 1, 7200, 7300)]


def test_unaffordable_with_zero_income_ends_unfinished():
    lv = levels((1000, 100, 1, None), (1000, 100, 1, None), (1000, 100, 1, None))
    plan = make_plan(village(5, [Owned(A, 1, 1)]), data(item(A, lv, {5: 1})), settings())
    assert (plan.steps, plan.unfinished, plan.finish_s) == ((), 2, 0)


def test_income_unlocks_later_steps():
    lv = levels((0, 100, 1, None), (1000, 100, 1, None))
    loot = {5: {"gold": 1000, "elixir": 0, "dark_elixir": 0}}
    plan = make_plan(village(5, [Owned(A, 1, 1)]), data(item(A, lv, {5: 1}), loot=loot),
                     settings(checkins=1, play=60))
    assert spans(plan) == [(A, 1, 2, 1, 86400, 86500)]
    assert plan.steps[0].cost == 1000 and plan.steps[0].resource == "gold"


def test_unknown_items_are_counted_and_skipped():
    plan = make_plan(village(5, [Owned(A, 1, 1), Owned(999, 3, 2)]), data(item(A, THREE_FREE, {5: 1})), settings())
    assert plan.unknown_items == 1 and len(plan.steps) == 2


def test_deterministic():
    v = village(5, [Owned(A, 1, 3), Owned(B, 1, 2)])
    d = data(item(A, THREE_FREE, {5: 3}), item(B, THREE_FREE, {5: 3}))
    assert make_plan(v, d, settings(builders=2)) == make_plan(v, d, settings(builders=2))


def test_horizon_constant():
    assert MAX_DAYS == 3650


def test_zero_income_still_waits_for_hero_hall_to_finish():
    hero = item(H, levels((0, 100, None, 1), (0, 100, None, 2), resource="dark_elixir"), track="hero")
    hero_hall = item(HH, levels((0, 100, 1, None), (0, 100, 1, None)), {5: 1}, slug="hero-hall")
    v = village(5, [Owned(H, 1, 1), Owned(HH, 1, 1)], [InProgress(HH, 1, 5000)])
    plan = make_plan(v, data(hero, hero_hall), settings(builders=2))
    assert spans(plan) == [(H, 1, 2, 1, 7200, 7300)] and plan.unfinished == 0
