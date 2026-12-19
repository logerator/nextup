"""Game reference data: items, their upgrade levels and Town Hall limits."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Level:
    level: int
    cost: int
    resource: str  # gold, elixir or dark_elixir
    seconds: int
    town_hall_required: int | None
    hero_hall_required: int | None


@dataclass(frozen=True)
class Item:
    data_id: int
    slug: str
    name: str
    category: str
    track: str  # builder or hero
    levels: tuple[Level, ...]
    counts: dict[int, int]  # Town Hall level -> how many are allowed
    # Town Hall level -> how many are left once two copies are merged into a new building (TH16+)
    counts_after_merges: dict[int, int] = field(default_factory=dict)


@dataclass(frozen=True)
class GameData:
    items: dict[int, Item]
    loot_per_hour: dict[int, dict[str, int]]
    loaded_at: str


def max_level(item: Item, town_hall: int, hero_hall: int) -> int:
    """The highest level reachable, climbing from level 1, under both requirements."""
    best = 0
    for lv in sorted(item.levels, key=lambda l: l.level):
        if lv.level != best + 1:
            break
        if lv.town_hall_required is not None and lv.town_hall_required > town_hall:
            break
        if lv.hero_hall_required is not None and lv.hero_hall_required > hero_hall:
            break
        best = lv.level
    return best
