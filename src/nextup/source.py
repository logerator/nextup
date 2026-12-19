"""Read the community game data repo (chiefpansancolt/clash-of-clans-data) into Items."""

from __future__ import annotations

import json
from pathlib import Path

from nextup.gamedata import Item, Level

RESOURCE = {"Gold": "gold", "Elixir": "elixir", "Dark Elixir": "dark_elixir"}
FOLDERS = ("defenses", "army-buildings", "resource-buildings", "traps", "heroes")


def time_to_seconds(t: dict) -> int:
    return (
        int(t.get("days", 0)) * 86400
        + int(t.get("hours", 0)) * 3600
        + int(t.get("minutes", 0)) * 60
        + int(t.get("seconds", 0))
    )


def _level(raw: dict) -> Level | None:
    if raw.get("supercharge"):
        return None  # post-max supercharge levels are a separate system, out of scope for now
    cost = raw.get("buildCost", raw.get("upgradeCost"))
    resource = RESOURCE.get(raw.get("buildCostResource", raw.get("upgradeCostResource")))
    time = raw.get("buildTime", raw.get("upgradeTime"))
    if cost is None or resource is None or not isinstance(time, dict):
        return None
    return Level(
        level=int(raw["level"]),
        cost=int(cost),
        resource=resource,
        seconds=time_to_seconds(time),
        town_hall_required=raw.get("townHallRequired"),
        hero_hall_required=raw.get("heroHallLevelRequired"),
    )


def _item(raw: dict) -> Item | None:
    if not isinstance(raw.get("levels"), list) or not isinstance(raw.get("dataId"), int):
        return None
    levels = tuple(lv for lv in (_level(r) for r in raw["levels"]) if lv is not None)
    per_th = raw.get("availablePerTownHall", [])
    counts = {int(c["townHallLevel"]): int(c["count"]) for c in per_th}
    after_merges = {int(c["townHallLevel"]): int(c["countAfterMerges"]) for c in per_th if "countAfterMerges" in c}
    return Item(
        data_id=raw["dataId"],
        slug=raw["id"],
        name=raw["name"],
        category=raw.get("category", ""),
        track="hero" if raw.get("category") == "hero" else "builder",
        levels=levels,
        counts=counts,
        counts_after_merges=after_merges,
    )


def read_source(root: Path) -> list[Item]:
    """Items from the listed folders of a clone's data/home directory, in a fixed order."""
    items: list[Item] = []
    for folder in FOLDERS:
        directory = Path(root) / folder
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            item = _item(json.loads(path.read_text(encoding="utf-8")))
            if item is not None:
                items.append(item)
    return items
