import pytest

from nextup.export import InProgress, Owned, Village
from nextup.gamedata import GameData, Item, Level
from nextup.planner import MAX_DAYS, Settings, gold_pass_discount, make_plan

TH_ID = 1000001
A, B, H, HH = 1, 2, 3, 4


def levels(*specs, resource="gold"):
    """specs: (cost, seconds, town_hall_required, hero_hall_required) per level, from level 1."""
    return tuple(Level(i + 1, c, resource, s, th, hh) for i, (c, s, th, hh) in enumerate(specs))


def item(data_id, lv, counts=None, track="builder", slug=None, after_merges=None):
    return Item(data_id, slug or f"item-{data_id}", f"Item {data_id}", "hero" if track == "hero" else "defense",
                track, lv, counts or {}, after_merges or {})


def data(*items, loot=None):
    return GameData({i.data_id: i for i in items}, loot or {}, "2026-12-19T00:00:00+00:00")


def village(th, owned, in_progress=(), timestamp=1797663348):  # 2026-12-19 06:55:48 UTC
    return Village("#TEST0001", timestamp, th, (Owned(TH_ID, th, 1), *owned), tuple(in_progress))


def settings(builders=1, checkins=24, play=0, goal="max_town_hall", gold=0, elixir=0, dark=0, gold_pass=False):
    return Settings(builders, checkins, play, goal, {"gold": gold, "elixir": elixir, "dark_elixir": dark}, gold_pass)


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
    assert plan.out_of_loot  # stopped because no income will ever pay for the rest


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


# --- final-review fixes ---

def test_huge_count_is_clamped_to_town_hall_limit():
    import time
    t0 = time.perf_counter()
    plan = make_plan(village(5, [Owned(A, 1, 1_000_000)]), data(item(A, THREE_FREE, {5: 2})), settings(builders=2))
    assert time.perf_counter() - t0 < 1
    assert len(plan.steps) == 4  # 2 allowed instances x 2 steps


def test_builders_held_by_the_longest_timers():
    lv = levels((0, 100, 1, None), (0, 100, 1, None))
    v = village(5, [Owned(A, 1, 1), Owned(A, 1, 1), Owned(A, 1, 1)],
                [InProgress(A, 1, 5000), InProgress(A, 1, 9000)])
    plan = make_plan(v, data(item(A, lv, {5: 3})), settings())
    assert spans(plan) == [(A, 1, 2, 1, 10800, 10900)]  # first check-in after both running upgrades end


def test_zero_second_timer_still_takes_a_builder_slot():
    lv = levels((0, 100, 1, None), (0, 100, 1, None))
    v = village(5, [Owned(A, 1, 1), Owned(A, 1, 1), Owned(A, 1, 1)],
                [InProgress(A, 1, 0), InProgress(A, 1, 5000)])
    plan = make_plan(v, data(item(A, lv, {5: 3})), settings(builders=2))
    assert spans(plan) == [(A, 1, 2, 2, 0, 100)]  # builder 1 holds the 5000 s timer, builder 2 is free once the 0 s one ends


def test_town_hall_and_unknown_upgrades_hold_builders():
    v = village(5, [Owned(A, 1, 1), Owned(999, 1, 1)], [InProgress(TH_ID, 5, 50000), InProgress(999, 1, 60000)])
    plan = make_plan(v, data(item(A, THREE_FREE, {5: 1})), settings(builders=2))
    assert plan.steps[0].start_s == 50400  # first check-in after the Town Hall frees a builder
    assert plan.finish_s >= 60000


def test_tiny_income_finishes_fast():
    import time
    lv = levels((0, 100, 1, None), (10**9, 100, 1, None), (10**9, 100, 1, None))
    loot = {5: {"gold": 1, "elixir": 0, "dark_elixir": 0}}
    t0 = time.perf_counter()
    plan = make_plan(village(5, [Owned(A, 1, 40)]), data(item(A, lv, {5: 40}), loot=loot), settings(builders=5, play=1))
    assert time.perf_counter() - t0 < 1
    assert plan.unfinished == 80
    assert not plan.out_of_loot  # income would get there eventually, just not within the horizon


def test_income_jump_starts_on_the_first_affordable_checkin():
    lv = levels((0, 100, 1, None), (2500, 100, 1, None))
    loot = {5: {"gold": 1000, "elixir": 0, "dark_elixir": 0}}  # 60 min/day -> 1000 gold a day
    plan = make_plan(village(5, [Owned(A, 1, 1)]), data(item(A, lv, {5: 1}), loot=loot), settings(checkins=24, play=60))
    assert plan.steps[0].start_s == 216000  # 2.5 days, exactly on a check-in


def test_merged_away_copies_are_not_rebuilt():
    # Town Hall 17 allows 7 but all are merged away: a fully merged village plans none.
    plan = make_plan(village(17, []), data(item(A, THREE_FREE, {17: 7}, after_merges={17: 0})), settings())
    assert plan.steps == () and plan.unfinished == 0


def test_new_copies_are_built_only_up_to_the_after_merge_count():
    plan = make_plan(village(16, [Owned(A, 3, 1)]), data(item(A, THREE_FREE, {16: 7}, after_merges={16: 3})),
                     settings())
    assert sorted((s.from_level, s.to_level) for s in plan.steps) == [(0, 1), (0, 1), (1, 2), (1, 2), (2, 3), (2, 3)]


def test_unmerged_owned_copies_are_still_maxed_before_merging():
    # Five owned, three remain after merges: all five still need maxing, and none are added.
    plan = make_plan(village(16, [Owned(A, 2, 5)]), data(item(A, THREE_FREE, {16: 7}, after_merges={16: 3})),
                     settings())
    assert [(s.from_level, s.to_level) for s in plan.steps] == [(2, 3)] * 5


def test_longest_remaining_chain_starts_first():
    # A has three quick levels from 0, B one long level: B holds up the finish, so it goes first.
    a = item(A, THREE_FREE, {5: 1})
    b = item(B, levels((0, 100, 1, None), (0, 1000, 1, None)), {5: 1})
    plan = make_plan(village(5, [Owned(B, 1, 1)]), data(a, b), settings(builders=1, checkins=24))
    assert plan.steps[0].data_id == B


def test_long_hero_chain_is_not_left_until_buildings_are_done():
    building = item(A, levels(*[(0, 3600, 1, None)] * 6), {5: 2})
    hero = item(H, levels(*[(0, 7200, None, None)] * 6, resource="dark_elixir"), track="hero")
    plan = make_plan(village(5, [Owned(H, 1, 1)]), data(building, hero), settings(builders=2, checkins=24))
    assert plan.steps[0].data_id == H


DAY1 = 1796083200  # 2026-12-01 00:00:00 UTC


@pytest.mark.parametrize("day, percent", [(1, 10), (7, 10), (8, 15), (14, 15), (15, 20), (31, 20)])
def test_gold_pass_discount_grows_through_the_season(day, percent):
    assert gold_pass_discount(DAY1 + (day - 1) * 86400 + 3600) == percent


def test_gold_pass_discount_resets_on_the_first():
    assert gold_pass_discount(DAY1 - 1) == 20 and gold_pass_discount(DAY1 + 31 * 86400) == 10  # Nov 30, Jan 1


def test_gold_pass_cuts_cost_and_time_when_the_upgrade_starts():
    lv = levels((0, 100, 1, None), (1000, 1000, 1, None))
    plan = make_plan(village(5, [Owned(A, 1, 1)]), data(item(A, lv, {5: 1})), settings(gold=1000, gold_pass=True))
    step = plan.steps[0]  # starts on December 19th: 20% off
    assert (step.cost, step.end_s - step.start_s) == (800, 800)
    assert not plan.out_of_loot


def test_gold_pass_early_in_the_season_gives_less():
    lv = levels((0, 100, 1, None), (1000, 1000, 1, None))
    plan = make_plan(village(5, [Owned(A, 1, 1)], timestamp=DAY1), data(item(A, lv, {5: 1})),
                     settings(gold=1000, gold_pass=True))
    assert (plan.steps[0].cost, plan.steps[0].end_s) == (900, 900)


def test_without_gold_pass_nothing_is_discounted():
    lv = levels((0, 100, 1, None), (1000, 1000, 1, None))
    plan = make_plan(village(5, [Owned(A, 1, 1)]), data(item(A, lv, {5: 1})), settings(gold=1000))
    assert (plan.steps[0].cost, plan.steps[0].end_s) == (1000, 1000)


def test_gold_pass_discount_counts_towards_affordability():
    # 800 gold is enough with 20% off.
    lv = levels((0, 100, 1, None), (1000, 1000, 1, None))
    plan = make_plan(village(5, [Owned(A, 1, 1)]), data(item(A, lv, {5: 1})), settings(gold=800, gold_pass=True))
    assert plan.steps[0].start_s == 0 and plan.unfinished == 0
