import json
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nextup.api import app, get_gamedata
from nextup.gamedata import GameData, Item, Level

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "village-th10.json").read_text(encoding="utf-8"))


def _levels(n, resource="gold"):
    return tuple(Level(i, 0, resource, 3600, 1, None) for i in range(1, n + 1))


GAMEDATA = GameData(
    items={
        1000008: Item(1000008, "cannon", "Cannon", "defense", "builder", _levels(13), {10: 6}),
        12000000: Item(12000000, "bomb", "Bomb", "trap", "builder", _levels(6), {10: 2}),
        28000000: Item(28000000, "barbarian-king", "Barbarian King", "hero", "hero", _levels(42, "dark_elixir"), {}),
        28000001: Item(28000001, "archer-queen", "Archer Queen", "hero", "hero", _levels(40, "dark_elixir"), {}),
    },
    loot_per_hour={10: {"gold": 600000, "elixir": 600000, "dark_elixir": 3000}},
    loaded_at="2026-12-19T00:00:00+00:00",
)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)  # these tests use the override, not the database
    app.dependency_overrides[get_gamedata] = lambda: GAMEDATA
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def body(**changes):
    b = {"export": FIXTURE, "builders": 2, "play_minutes_per_day": 60, "checkins_per_day": 3,
         "goal": "max_town_hall", "resources": {"gold": 0, "elixir": 0, "dark_elixir": 0}}
    b.update(changes)
    return b


def test_plan_happy_path(client):
    r = client.post("/api/plan", json=body())
    assert r.status_code == 200
    out = r.json()
    starts = [s["start_at"] for s in out["steps"]]
    assert out["steps"] and starts == sorted(starts)
    assert out["finish_at"] == max(s["end_at"] for s in out["steps"])
    assert out["unfinished"] == 0 and out["unknown_items"] == 0
    assert out["data_loaded_at"] == GAMEDATA.loaded_at
    first = out["steps"][0]
    assert set(first) == {"builder", "name", "from_level", "to_level", "start_at", "end_at", "cost", "resource"}
    # both builders are held by the two running upgrades, so new work starts at the 8-hour check-in
    assert first["start_at"] == "2026-12-19T14:55:48+00:00"  # export timestamp 06:55:48 UTC + 28800 s


def test_rejects_bad_export(client):
    r = client.post("/api/plan", json=body(export={}))
    assert r.status_code == 422 and "Town Hall" in r.json()["detail"]


@pytest.mark.parametrize("change", [
    {"builders": 0}, {"builders": 8}, {"checkins_per_day": 0}, {"checkins_per_day": 25},
    {"play_minutes_per_day": -1}, {"play_minutes_per_day": 1441}, {"goal": "x"},
    {"resources": {"gold": -1, "elixir": 0, "dark_elixir": 0}},
])
def test_validates_limits(client, change):
    assert client.post("/api/plan", json=body(**change)).status_code == 422


def test_rejects_oversized_body(client):
    big = dict(FIXTURE, padding="x" * 250_000)
    assert client.post("/api/plan", json=body(export=big)).status_code == 413


def test_page_and_assets_served(client):
    page = client.get("/")
    assert page.status_code == 200 and "<form" in page.text
    assert 'rel="icon"' in page.text  # no 404 for /favicon.ico
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/styles.css").status_code == 200


def test_response_never_contains_tag(client):
    assert "#TEST0001" not in client.post("/api/plan", json=body()).text
    assert "#TEST0001" not in client.post("/api/plan", json=body(builders=0)).text


def test_without_game_data_answers_503(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(app) as c:
        assert c.post("/api/plan", json=body()).status_code == 503


@pytest.mark.parametrize("changes", [{"timestamp": 10**15}, {"timestamp": -10**12}])
def test_out_of_range_timestamp_is_422_not_500(client, changes):
    r = client.post("/api/plan", json=body(export=dict(FIXTURE, **changes)))
    assert r.status_code == 422


def test_chunked_oversized_body_is_rejected(client):
    payload = json.dumps(body(export=dict(FIXTURE, padding="x" * 250_000))).encode()

    def chunks():
        for i in range(0, len(payload), 16_384):
            yield payload[i:i + 16_384]

    r = client.post("/api/plan", content=chunks(), headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_chunked_small_body_still_works(client):
    payload = json.dumps(body()).encode()
    r = client.post("/api/plan", content=iter([payload[:100], payload[100:]]),
                    headers={"content-type": "application/json"})
    assert r.status_code == 200


def with_builders(huts, bob_level=None):
    export = dict(FIXTURE, buildings=FIXTURE["buildings"] + [{"data": 1000015, "lvl": 6, "cnt": huts}])
    if bob_level is not None:
        export["buildings2"] = [{"data": 1000065, "lvl": bob_level, "cnt": 1}]
    return export


def test_builders_come_from_the_export_when_not_given(client):
    b = body(export=with_builders(5, bob_level=5))
    del b["builders"]
    assert client.post("/api/plan", json=b).json()["builders"] == 6


def test_given_builders_override_the_export(client):
    assert client.post("/api/plan", json=body(export=with_builders(5, 5), builders=3)).json()["builders"] == 3


def test_builders_default_to_five_without_huts_in_the_export(client):
    b = body()
    del b["builders"]
    assert client.post("/api/plan", json=b).json()["builders"] == 5


def test_gold_pass_makes_upgrades_cheaper_and_faster(client):
    plain = client.post("/api/plan", json=body()).json()
    boosted = client.post("/api/plan", json=body(gold_pass=True)).json()
    first = lambda out: out["steps"][0]  # noqa: E731
    span = lambda st: datetime.fromisoformat(st["end_at"]) - datetime.fromisoformat(st["start_at"])  # noqa: E731
    assert span(first(boosted)) * 100 == span(first(plain)) * 80  # starts on December 19th: 20% off


def test_gold_pass_must_be_a_boolean(client):
    assert client.post("/api/plan", json=body(gold_pass="sometimes")).status_code == 422


@pytest.mark.parametrize("raw, content_type", [(b"not json at all", "application/json"), (b"not json", "text/plain")])
def test_body_that_is_not_json_gets_a_readable_422(client, raw, content_type):
    r = client.post("/api/plan", content=raw, headers={"Content-Type": content_type})
    assert r.status_code == 422 and r.json()["detail"] == "The request body must be a JSON object."


def test_reports_when_the_plan_runs_out_of_loot(client):
    expensive = GameData(
        items={1000008: Item(1000008, "cannon", "Cannon", "defense", "builder",
                             tuple(Level(i, 10**9, "gold", 3600, 1, None) for i in range(1, 14)), {10: 6})},
        loot_per_hour=GAMEDATA.loot_per_hour, loaded_at=GAMEDATA.loaded_at)
    app.dependency_overrides[get_gamedata] = lambda: expensive
    out = client.post("/api/plan", json=body(play_minutes_per_day=0)).json()
    assert out["unfinished"] > 0 and out["out_of_loot"] is True
    assert client.post("/api/plan", json=body()).json()["out_of_loot"] is False
