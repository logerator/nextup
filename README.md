# NextUp

An upgrade planner for Clash of Clans. Paste the village export from the game, say how long you play each day and what you're aiming for, and NextUp builds a builder-by-builder plan with a finish date.

Built with Python, FastAPI and PostgreSQL.

![A plan for an example Town Hall 15 village: 141 days across 6 builders, with each builder's upgrades, dates and costs](screenshots/2-plan.png)

The screenshots use a made-up village, [screenshots/example-village.json](screenshots/example-village.json), which you can paste in to try it.

## How it works

1. **Your village** comes from the game's own export (Settings → More Settings → export village data). It lists every building's level and the upgrades in progress.
2. **The game data** (upgrade costs, times, Town Hall limits) is loaded into PostgreSQL from the community-maintained [clash-of-clans-data](https://github.com/chiefpansancolt/clash-of-clans-data) repo (MIT licence).
3. **The planner** simulates your builders. At each check-in, every free builder starts the affordable upgrade with the most work still ahead of it, so long chains like heroes never wait behind quick jobs. Loot builds up through the day from your play time. Upgrades already running keep their builders until they finish.

NextUp doesn't use Supercell's API. The API doesn't return building levels, and its keys are tied to a single IP address, which doesn't suit a small public site. Reading the export only ever sees what the player pastes, and that export isn't stored.

## Run it locally

You need Python 3.12+ and PostgreSQL.

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"        # on macOS/Linux: .venv/bin/python

# point at your database (example)
export DATABASE_URL="postgresql+psycopg://postgres:YOURPASSWORD@localhost:5432/nextup"

.venv/Scripts/python -m alembic upgrade head            # create the tables

git clone --depth 1 https://github.com/chiefpansancolt/clash-of-clans-data ../coc-data
.venv/Scripts/python -m nextup.loader --source ../coc-data/data/home --commit $(git -C ../coc-data rev-parse --short HEAD)

.venv/Scripts/python -m uvicorn nextup.api:app --reload  # then open http://127.0.0.1:8000
```

Rerun the loader after a game update to refresh the data. Each load replaces the old data in one transaction.

## Tests

```bash
.venv/Scripts/python -m pytest -q
```

Tests marked `db` need `DATABASE_URL` and skip without it. They reset that database, so rerun the loader afterwards.

## Deploying

- Run the loader as a role that owns the tables. Run the app as a separate role with `SELECT` only:
  ```sql
  CREATE ROLE nextup_app LOGIN PASSWORD '...';
  GRANT SELECT ON ALL TABLES IN SCHEMA public TO nextup_app;
  ```
- Connect over TLS (`?sslmode=require` on the database URL) and keep `DATABASE_URL` in the host's secret settings, never in the repo.

## Limits of this version

- Loot per hour is a rough estimate (`data/loot_rates.csv`).
- The Gold Pass discount assumes seasons start on the 1st (UTC) and the pass is levelled to 10% off in week one, 15% in week two and 20% after. It applies when an upgrade starts, and upgrades already running aren't changed.
- Builders are counted from the export: the Builder's Huts, plus B.O.B once B.O.B Control is fully upgraded. The goblin builder isn't counted.
- Building merges at Town Hall 16 and above are modelled by count only: merged-away buildings aren't rebuilt, but a merged building can be planned before the two it's made from are maxed.
- Walls, the laboratory, pets, hero equipment and the Builder Base are out of scope for now.
