"""Load the community game data into PostgreSQL. Safe to rerun after every game update.

    python -m nextup.loader --source ../coc-data/data/home --commit <sha>
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import sqlalchemy as sa

from nextup.db import engine_from_env
from nextup.gamedata import Item
from nextup.source import read_source

LOOT_CSV = Path(__file__).resolve().parents[2] / "data" / "loot_rates.csv"


def read_loot_csv(path: Path) -> dict[int, dict[str, int]]:
    with open(path, newline="", encoding="utf-8") as f:
        return {
            int(row["town_hall"]): {
                "gold": int(row["gold_per_hour"]),
                "elixir": int(row["elixir_per_hour"]),
                "dark_elixir": int(row["dark_elixir_per_hour"]),
            }
            for row in csv.DictReader(f)
        }


def load(engine: sa.Engine, items: list[Item], loot: dict[int, dict[str, int]], source_commit: str) -> None:
    """Replace all game data in one transaction: a failure leaves the previous load untouched."""
    with engine.begin() as c:
        for table in ("item_levels", "town_hall_counts", "items", "loot_rates"):
            c.execute(sa.text(f"delete from {table}"))
        if items:
            c.execute(sa.text(
                "insert into items (data_id, slug, name, category, track) "
                "values (:data_id, :slug, :name, :category, :track)"),
                [{"data_id": i.data_id, "slug": i.slug, "name": i.name, "category": i.category, "track": i.track}
                 for i in items])
        level_rows = [
            {"data_id": i.data_id, "level": lv.level, "cost": lv.cost, "resource": lv.resource, "seconds": lv.seconds,
             "th": lv.town_hall_required, "hh": lv.hero_hall_required}
            for i in items for lv in i.levels
        ]
        if level_rows:
            c.execute(sa.text(
                "insert into item_levels (data_id, level, cost, resource, seconds, town_hall_required, hero_hall_required) "
                "values (:data_id, :level, :cost, :resource, :seconds, :th, :hh)"), level_rows)
        count_rows = [{"data_id": i.data_id, "th": th, "count": n, "after": i.counts_after_merges.get(th)}
                      for i in items for th, n in i.counts.items()]
        if count_rows:
            c.execute(sa.text(
                "insert into town_hall_counts (data_id, town_hall, count, count_after_merges) "
                "values (:data_id, :th, :count, :after)"), count_rows)
        if loot:
            c.execute(sa.text(
                "insert into loot_rates (town_hall, gold_per_hour, elixir_per_hour, dark_elixir_per_hour, note) "
                "values (:th, :g, :e, :d, 'rough assumption')"),
                [{"th": th, "g": r["gold"], "e": r["elixir"], "d": r["dark_elixir"]} for th, r in loot.items()])
        c.execute(sa.text("insert into data_loads (source_commit) values (:c)"), {"c": source_commit})


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Load Clash of Clans game data into PostgreSQL.")
    parser.add_argument("--source", required=True, type=Path, help="a clone's data/home folder")
    parser.add_argument("--commit", required=True, help="the source repo's commit, recorded with the load")
    parser.add_argument("--loot", type=Path, default=LOOT_CSV, help="loot rate CSV")
    args = parser.parse_args(argv)

    items = read_source(args.source)
    if not items:
        raise SystemExit(f"No items found under {args.source}")
    load(engine_from_env(), items, read_loot_csv(args.loot), args.commit)
    print(f"Loaded {len(items)} items and {sum(len(i.levels) for i in items)} levels from {args.commit}.")


if __name__ == "__main__":
    main()
