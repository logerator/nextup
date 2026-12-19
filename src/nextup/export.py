"""Read the village export that Clash of Clans copies from its settings menu."""

from __future__ import annotations

import json
from dataclasses import dataclass

TOWN_HALL_ID = 1000001
SECTIONS = ("buildings", "traps", "heroes")
MAX_COUNT = 1000  # walls go up to a few hundred; anything above this isn't a real export
MAX_TIMER = 3650 * 86400  # ten years
MAX_TIMESTAMP = 4_102_444_800  # 2100-01-01
BAD_EXPORT = "That export has values outside what the game produces. Paste it again from the game's settings."


class ExportError(ValueError):
    """The pasted text isn't a usable village export."""


@dataclass(frozen=True)
class Owned:
    data_id: int
    level: int
    count: int


@dataclass(frozen=True)
class InProgress:
    data_id: int
    level: int  # the level before the upgrade finishes
    seconds_left: int


@dataclass(frozen=True)
class Village:
    tag: str
    timestamp: int
    town_hall: int
    owned: tuple[Owned, ...]
    in_progress: tuple[InProgress, ...]


def _as_dict(raw: str | bytes | dict) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw
        data = json.loads(text)
    except (UnicodeDecodeError, ValueError):
        raise ExportError("That doesn't look like a village export. Paste the JSON exactly as the game copies it.") from None
    if not isinstance(data, dict):
        raise ExportError("That doesn't look like a village export. Paste the JSON exactly as the game copies it.")
    return data


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def parse_export(raw: str | bytes | dict) -> Village:
    data = _as_dict(raw)
    owned: list[Owned] = []
    in_progress: list[InProgress] = []
    town_hall = None

    for section in SECTIONS:
        entries = data.get(section)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            data_id, level = _int(entry.get("data")), _int(entry.get("lvl"))
            if data_id is None or level is None:
                continue
            if data_id == TOWN_HALL_ID:
                town_hall = level
            timer = _int(entry.get("timer"))
            count = _int(entry.get("cnt"))
            if (timer is not None and not 0 <= timer <= MAX_TIMER) or (count is not None and not 0 <= count <= MAX_COUNT):
                raise ExportError(BAD_EXPORT)
            if timer is not None:
                in_progress.append(InProgress(data_id, level, timer))
                owned.append(Owned(data_id, level, 1))
            else:
                owned.append(Owned(data_id, level, count if count is not None else 1))

    if town_hall is None:
        raise ExportError("No Town Hall found in that export. Paste the whole export from the game's settings.")

    timestamp = _int(data.get("timestamp")) or 0
    if not 0 <= timestamp <= MAX_TIMESTAMP:
        raise ExportError(BAD_EXPORT)
    tag = data.get("tag")
    return Village(
        tag=tag if isinstance(tag, str) else "",
        timestamp=timestamp,
        town_hall=town_hall,
        owned=tuple(owned),
        in_progress=tuple(in_progress),
    )
