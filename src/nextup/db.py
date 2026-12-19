"""Database connection and reading the game data back into memory."""

from __future__ import annotations

import os

import sqlalchemy as sa

from nextup.gamedata import GameData, Item, Level


def engine_from_env() -> sa.Engine:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return sa.create_engine(url)


def load_gamedata(engine: sa.Engine) -> GameData:
    with engine.connect() as c:
        loaded_at = c.execute(sa.text("select max(loaded_at) from data_loads")).scalar_one()
        if loaded_at is None:
            raise RuntimeError("No game data loaded yet: run python -m nextup.loader")

        levels: dict[int, list[Level]] = {}
        for r in c.execute(sa.text(
            "select data_id, level, cost, resource, seconds, town_hall_required, hero_hall_required "
            "from item_levels order by data_id, level"
        )):
            levels.setdefault(r.data_id, []).append(
                Level(r.level, r.cost, r.resource, r.seconds, r.town_hall_required, r.hero_hall_required))

        counts: dict[int, dict[int, int]] = {}
        after_merges: dict[int, dict[int, int]] = {}
        for r in c.execute(sa.text("select data_id, town_hall, count, count_after_merges from town_hall_counts")):
            counts.setdefault(r.data_id, {})[r.town_hall] = r.count
            if r.count_after_merges is not None:
                after_merges.setdefault(r.data_id, {})[r.town_hall] = r.count_after_merges

        items = {
            r.data_id: Item(r.data_id, r.slug, r.name, r.category, r.track,
                            tuple(levels.get(r.data_id, ())), counts.get(r.data_id, {}),
                            after_merges.get(r.data_id, {}))
            for r in c.execute(sa.text("select data_id, slug, name, category, track from items order by data_id"))
        }

        loot = {
            r.town_hall: {"gold": r.gold_per_hour, "elixir": r.elixir_per_hour, "dark_elixir": r.dark_elixir_per_hour}
            for r in c.execute(sa.text(
                "select town_hall, gold_per_hour, elixir_per_hour, dark_elixir_per_hour from loot_rates"))
        }

    return GameData(items=items, loot_per_hour=loot, loaded_at=loaded_at.isoformat())
