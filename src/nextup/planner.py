"""Turn a village and the game data into a builder-by-builder upgrade plan.

Times are whole seconds after the export's timestamp. Builders only take new work at
check-ins, and loot accrues evenly through the day from the player's play time.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone

from nextup.export import TOWN_HALL_ID, Village
from nextup.gamedata import GameData, Item, Level, max_level

MAX_DAYS = 3650
DAY = 86400
RESOURCES = ("gold", "elixir", "dark_elixir")


@dataclass(frozen=True)
class Settings:
    builders: int
    checkins_per_day: int
    play_minutes_per_day: int
    goal: str  # max_town_hall or heroes_first
    resources: dict[str, int]
    gold_pass: bool = False


@dataclass(frozen=True)
class Step:
    builder: int
    data_id: int
    name: str
    from_level: int
    to_level: int
    start_s: int
    end_s: int
    cost: int
    resource: str


@dataclass(frozen=True)
class Plan:
    steps: tuple[Step, ...]
    finish_s: int
    unfinished: int
    unknown_items: int
    out_of_loot: bool = False  # stopped early: what's left can never be afforded with this income


GOLD_PASS_MAX = 20


def gold_pass_discount(unix_ts: int) -> int:
    """Percent off upgrade cost and time with the Gold Pass. Seasons start on the 1st (UTC), and the
    builder boost grows as the pass is levelled: 10% in week one, 15% in week two, then 20%."""
    day = datetime.fromtimestamp(unix_ts, tz=timezone.utc).day
    return 10 if day <= 7 else 15 if day <= 14 else GOLD_PASS_MAX


def _less(amount: int, percent: int) -> int:
    return amount * (100 - percent) // 100


@dataclass
class _Instance:
    item: Item
    index: int
    level: int  # the level it has (or will have once ready_at passes)
    ready_at: int
    cap: int
    pending: list[Level] = field(default_factory=list)

    def work_left(self) -> int:
        return sum(lv.seconds for lv in self.pending)


def _hero_hall_now(instances: list[_Instance], t: int) -> int:
    best = 0
    for inst in instances:
        best = max(best, inst.level if inst.ready_at <= t else inst.level - 1)
    return best


def make_plan(village: Village, data: GameData, settings: Settings) -> Plan:
    th = village.town_hall
    items = data.items
    unknown = sum(1 for o in village.owned if o.data_id != TOWN_HALL_ID and o.data_id not in items)

    hero_hall_item = next((i for i in items.values() if i.slug == "hero-hall"), None)
    hero_hall_cap = max_level(hero_hall_item, th, 0) if hero_hall_item else 0

    # Owned levels per item, one entry per instance; upgrades in progress take one each.
    idle: dict[int, list[int]] = defaultdict(list)
    for o in village.owned:
        if o.data_id in items and o.data_id != TOWN_HALL_ID:
            idle[o.data_id].extend([o.level] * o.count)
    upgrading: dict[int, list[tuple[int, int]]] = defaultdict(list)  # data_id -> (level after, ready_at)
    for ip in village.in_progress:
        if ip.data_id in items and ip.data_id != TOWN_HALL_ID:
            if ip.level in idle[ip.data_id]:
                idle[ip.data_id].remove(ip.level)
            upgrading[ip.data_id].append((ip.level + 1, ip.seconds_left))

    instances: list[_Instance] = []
    for data_id in sorted(items):
        if data_id == TOWN_HALL_ID:
            continue
        item = items[data_id]
        hero_hall = hero_hall_cap if item.track == "hero" else 0
        cap = max_level(item, th, hero_hall)
        starts = [(lv, ready) for lv, ready in sorted(upgrading[data_id], key=lambda x: x[1])]
        starts += [(lv, 0) for lv in sorted(idle[data_id], reverse=True)]
        # Never plan more copies than the Town Hall allows (one for a hero), however many the export claims.
        allowed = item.counts.get(th, 0) if item.track == "builder" else 1
        starts = starts[:allowed]
        if item.track == "builder":
            # From Town Hall 16, copies get merged into new buildings. Owned copies still need maxing before
            # they're merged, but merged-away copies are gone, so new ones are built only up to what remains.
            wanted = min(allowed, item.counts_after_merges.get(th, allowed))
            starts += [(0, 0)] * (wanted - len(starts))
        by_level = {lv.level: lv for lv in item.levels}
        for index, (level, ready) in enumerate(starts):
            inst = _Instance(item, index, level, ready, cap)
            inst.pending = [by_level[n] for n in range(level + 1, cap + 1) if n in by_level]
            instances.append(inst)

    hero_halls = [i for i in instances if hero_hall_item and i.item.data_id == hero_hall_item.data_id]

    # Builders: every upgrade in progress (Town Hall and unknown items included) holds a builder.
    # With more running upgrades than builders, the builders are held by the longest ones, so a
    # builder only frees up once fewer upgrades are running than there are builders.
    timer_ends = sorted((ip.seconds_left for ip in village.in_progress), reverse=True)
    free_at = [0] * settings.builders
    for b, end in enumerate(timer_ends[: settings.builders]):
        free_at[b] = end

    start_balance = {r: int(settings.resources.get(r, 0)) for r in RESOURCES}
    loot = data.loot_per_hour.get(th, {})
    income = {r: int(loot.get(r, 0)) * settings.play_minutes_per_day for r in RESOURCES}  # per 60*DAY seconds
    spent = {r: 0 for r in RESOURCES}

    def balance(r: str, t: int) -> int:
        return start_balance[r] + income[r] * t // (60 * DAY) - spent[r]

    def discount(t: int) -> int:
        return gold_pass_discount(village.timestamp + t) if settings.gold_pass else 0

    # Longest chain first: the copy with the most upgrade time still ahead of it holds up the finish,
    # so it should never wait behind short jobs (a hero's long chain is the usual case).
    def key(inst: _Instance) -> tuple:
        group = 0 if (settings.goal != "heroes_first" or inst.item.track == "hero") else 1
        return (group, -inst.work_left(), inst.item.data_id, inst.index)

    interval = DAY // settings.checkins_per_day
    horizon = MAX_DAYS * DAY
    steps: list[Step] = []
    out_of_loot = False
    t = 0
    while t <= horizon and any(i.pending for i in instances):
        started = False
        hero_hall_now = _hero_hall_now(hero_halls, t)
        off = discount(t)
        for b in range(settings.builders):
            if free_at[b] > t:
                continue
            ready = [
                i for i in instances
                if i.pending and i.ready_at <= t
                and (i.pending[0].hero_hall_required is None or i.item.track != "hero"
                     or i.pending[0].hero_hall_required <= hero_hall_now)
            ]
            for inst in sorted(ready, key=key):
                step = inst.pending[0]
                cost = _less(step.cost, off)
                if balance(step.resource, t) < cost:
                    continue
                spent[step.resource] += cost
                end = t + _less(step.seconds, off)
                steps.append(Step(b + 1, inst.item.data_id, inst.item.name, inst.level, step.level,
                                  t, end, cost, step.resource))
                inst.level, inst.ready_at = step.level, end
                inst.pending.pop(0)
                free_at[b] = end
                started = True
                break

        # Jump ahead to the next check-in where something can change: a builder frees up,
        # an instance finishes an upgrade, or loot covers a ready step's cost.
        next_t = t + interval
        if not started:
            events = [f for f in free_at if f > t] + [i.ready_at for i in instances if i.ready_at > t]
            if any(f <= t for f in free_at):
                for inst in instances:
                    if inst.pending and inst.ready_at <= t:
                        step = inst.pending[0]
                        rate = income[step.resource]
                        if rate > 0:
                            # The biggest discount gives the earliest moment it could be affordable;
                            # jumping any further could skip past it.
                            cheapest = _less(step.cost, GOLD_PASS_MAX if settings.gold_pass else 0)
                            owed = cheapest - start_balance[step.resource] + spent[step.resource]
                            events.append(-(-owed * 60 * DAY // rate))
            if not events:
                out_of_loot = True  # nothing will ever change: what's left can't be afforded
                break
            soonest = max(min(events), t + 1)
            next_t = max(next_t, -(-soonest // interval) * interval)
        t = next_t

    ends = [s.end_s for s in steps] + timer_ends
    return Plan(
        steps=tuple(steps),
        finish_s=max(ends, default=0),
        unfinished=sum(len(i.pending) for i in instances),
        unknown_items=unknown,
        out_of_loot=out_of_loot,
    )
