import os
from dataclasses import replace
from pathlib import Path

import pytest
import sqlalchemy as sa

from nextup.gamedata import Level
from nextup.loader import read_loot_csv
from nextup.source import read_source

ROOT = Path(__file__).parents[1]
SRC = ROOT / "tests" / "fixtures" / "source" / "home"

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture
def engine():
    from alembic import command
    from alembic.config import Config

    from nextup.db import engine_from_env

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    eng = engine_from_env()
    yield eng
    eng.dispose()


def count(engine, table):
    with engine.connect() as c:
        return c.execute(sa.text(f"select count(*) from {table}")).scalar_one()


@pytest.mark.db
@needs_db
def test_round_trip_matches_source(engine):
    from nextup.db import load_gamedata
    from nextup.loader import load

    items = read_source(SRC)
    load(engine, items, {10: {"gold": 1, "elixir": 1, "dark_elixir": 0}}, "abc123")
    gd = load_gamedata(engine)
    assert gd.items == {i.data_id: i for i in items}
    assert gd.loot_per_hour[10] == {"gold": 1, "elixir": 1, "dark_elixir": 0}
    assert gd.loaded_at


@pytest.mark.db
@needs_db
def test_reload_replaces_rather_than_duplicates(engine):
    from nextup.loader import load

    load(engine, read_source(SRC), {}, "a")
    load(engine, read_source(SRC), {}, "b")
    assert count(engine, "items") == 3 and count(engine, "data_loads") == 2


@pytest.mark.db
@needs_db
def test_failed_load_leaves_previous_data(engine):
    from nextup.loader import load

    load(engine, read_source(SRC), {}, "a")
    bad = [replace(read_source(SRC)[0], levels=(Level(1, -5, "gold", 0, None, None),))]
    with pytest.raises(sa.exc.IntegrityError):
        load(engine, bad, {}, "b")
    assert count(engine, "items") == 3 and count(engine, "data_loads") == 1


@pytest.mark.db
@needs_db
def test_check_rejects_unknown_resource(engine):
    from nextup.loader import load

    load(engine, read_source(SRC), {}, "a")
    with pytest.raises(sa.exc.IntegrityError):
        with engine.begin() as c:
            c.execute(sa.text(
                "insert into item_levels (data_id, level, cost, resource, seconds) "
                "values (1000008, 99, 1, 'gems', 1)"))


@pytest.mark.db
@needs_db
def test_load_gamedata_without_any_load_raises(engine):
    from nextup.db import load_gamedata

    with pytest.raises(RuntimeError):
        load_gamedata(engine)


def test_loot_csv_parses():
    loot = read_loot_csv(ROOT / "data" / "loot_rates.csv")
    assert sorted(loot) == list(range(1, 19))
    assert loot[18]["gold"] > 0 and loot[6]["dark_elixir"] == 0 and loot[7]["dark_elixir"] > 0


def test_engine_from_env_requires_url(monkeypatch):
    from nextup.db import engine_from_env

    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL is not set"):
        engine_from_env()
