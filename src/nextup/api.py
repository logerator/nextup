"""HTTP API and page for NextUp."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from nextup.export import ExportError, parse_export
from nextup.gamedata import GameData
from nextup.planner import Settings, make_plan

STATIC = Path(__file__).parent / "static"
MAX_BODY = 200_000
MAX_RESOURCE = 10**10


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.gamedata = None
    if os.environ.get("DATABASE_URL"):
        from nextup.db import engine_from_env, load_gamedata

        app.state.gamedata = load_gamedata(engine_from_env())
    yield


app = FastAPI(title="NextUp", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class BodyLimit:
    """Reject /api/ request bodies over MAX_BODY, reading no more than the limit (chunked uploads included)."""

    def __init__(self, app, limit: int = MAX_BODY):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)

        headers = dict(scope.get("headers") or [])
        length = headers.get(b"content-length", b"")
        if length.isdigit() and int(length) > self.limit:
            return await self._too_large(scope, receive, send)

        messages, total, more = [], 0, True
        while more:
            message = await receive()
            if message["type"] != "http.request":
                messages.append(message)
                break
            total += len(message.get("body", b""))
            if total > self.limit:
                return await self._too_large(scope, receive, send)
            messages.append(message)
            more = message.get("more_body", False)

        async def replay():
            return messages.pop(0) if messages else await receive()

        await self.app(scope, replay, send)

    async def _too_large(self, scope, receive, send):
        await JSONResponse({"detail": "That export is too large."}, status_code=413)(scope, receive, send)


app.add_middleware(BodyLimit)


@app.exception_handler(RequestValidationError)
async def readable_validation_error(request: Request, exc: RequestValidationError):
    # Never echo the submitted values back: the export carries the player's tag.
    first = exc.errors()[0] if exc.errors() else {}
    if first.get("type") == "json_invalid" or tuple(first.get("loc", ())) == ("body",):
        return JSONResponse({"detail": "The request body must be a JSON object."}, status_code=422)
    where = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
    message = first.get("msg", "Invalid request")
    return JSONResponse({"detail": f"{where}: {message}" if where else message}, status_code=422)


def get_gamedata(request: Request) -> GameData:
    data = getattr(request.app.state, "gamedata", None)
    if data is None:
        raise HTTPException(status_code=503, detail="Game data isn't loaded yet.")
    return data


DEFAULT_BUILDERS = 5


class Resources(BaseModel):
    gold: int = Field(0, ge=0, le=MAX_RESOURCE)
    elixir: int = Field(0, ge=0, le=MAX_RESOURCE)
    dark_elixir: int = Field(0, ge=0, le=MAX_RESOURCE)


class PlanRequest(BaseModel):
    export: dict
    builders: int | None = Field(None, ge=1, le=7)  # None: count them from the export
    play_minutes_per_day: int = Field(60, ge=0, le=1440)
    checkins_per_day: int = Field(3, ge=1, le=24)
    goal: Literal["max_town_hall", "heroes_first"] = "max_town_hall"
    resources: Resources = Resources()
    gold_pass: bool = False


def _at(timestamp: int, seconds: int) -> str:
    return (datetime.fromtimestamp(timestamp, tz=timezone.utc) + timedelta(seconds=seconds)).isoformat()


@app.get("/", include_in_schema=False)
def page() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.post("/api/plan")
def plan(req: PlanRequest, data: GameData = Depends(get_gamedata)) -> dict:
    try:
        village = parse_export(req.export)
    except ExportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    builders = req.builders or min(max(village.builders or DEFAULT_BUILDERS, 1), 7)
    result = make_plan(village, data, Settings(
        builders=builders,
        checkins_per_day=req.checkins_per_day,
        play_minutes_per_day=req.play_minutes_per_day,
        goal=req.goal,
        resources=req.resources.model_dump(),
        gold_pass=req.gold_pass,
    ))
    steps = sorted(result.steps, key=lambda s: (s.start_s, s.builder))
    ts = village.timestamp
    return {
        "finish_at": _at(ts, result.finish_s) if result.finish_s else None,
        "days": round(result.finish_s / 86400, 1),
        "builders": builders,
        "unfinished": result.unfinished,
        "out_of_loot": result.out_of_loot,
        "unknown_items": result.unknown_items,
        "data_loaded_at": data.loaded_at,
        "steps": [
            {
                "builder": s.builder,
                "name": s.name,
                "from_level": s.from_level,
                "to_level": s.to_level,
                "start_at": _at(ts, s.start_s),
                "end_at": _at(ts, s.end_s),
                "cost": s.cost,
                "resource": s.resource,
            }
            for s in steps
        ],
    }
