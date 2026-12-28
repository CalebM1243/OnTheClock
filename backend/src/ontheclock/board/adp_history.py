"""A short daily history of the platform's draft positions, so the prep board can show
who is rising and who is falling.

Sleeper's projections payload carries today's ADP only. The server reads that payload
every few hours anyway, so once a day (:mod:`.snapshots`, and again whenever the board
is asked for) it keeps one dated copy of the places (the top ``KEEP_PLAYERS`` of each
list): public data, nothing about any account. History is kept ``KEEP_DAYS`` days, in
one small JSON file beside the accounts file (memory only on a server without one). A
restart or a missed day only makes the history shorter; the board says how many days
it has.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from ontheclock.adapters.sleeper.projections import SleeperStatRow, listed_places

log = logging.getLogger(__name__)

ADP_FILE = "adp_history.json"
FIELDS = ("adp_ppr", "adp_half_ppr", "adp_std", "adp_2qb")
KEEP_DAYS = 45
KEEP_PLAYERS = 400
MAX_SEASONS = 3
MAX_FILE_BYTES = 8_000_000
"""A file bigger than this is not read (it is not ours)."""

# season -> day -> field -> player id -> place
History = dict[str, dict[str, dict[str, dict[str, float]]]]


@dataclass(frozen=True)
class Move:
    change: float
    """Places gained (positive: drafted earlier now) since ``days`` days ago."""
    days: int


class AdpHistory:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._data: History = self._load()

    def _load(self) -> History:
        if self._path is None or not self._path.is_file():
            return {}
        try:
            if self._path.stat().st_size > MAX_FILE_BYTES:
                raise ValueError("file too large")
            raw = json.loads(self._path.read_text("utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("not an object")
            return {
                str(season): {
                    str(day): {
                        str(field): {str(pid): float(place) for pid, place in places.items()}
                        for field, places in fields.items()
                    }
                    for day, fields in days.items()
                }
                for season, days in raw.items()
            }
        except (OSError, ValueError, AttributeError, TypeError):
            log.warning("the ADP history file could not be read; starting a new one")
            return {}

    def record(self, season: str, rows: Iterable[SleeperStatRow], today: date) -> bool:
        """Keep today's places for ``season`` (replacing the same day's earlier copy).
        Returns whether anything was kept (a payload with no ADP keeps nothing)."""
        rows = list(rows)
        fields: dict[str, dict[str, float]] = {}
        for field in FIELDS:
            places = listed_places(rows, field)
            best = sorted(places.items(), key=lambda kv: kv[1])[:KEEP_PLAYERS]
            if best:
                fields[field] = {f"sleeper:{pid}": place for pid, place in best}
        if not fields:
            return False
        with self._lock:
            days = self._data.setdefault(season, {})
            days[today.isoformat()] = fields
            cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
            for day in [d for d in days if d < cutoff]:
                del days[day]
            while len(self._data) > MAX_SEASONS:
                del self._data[min(self._data)]
            self._save()
        return True

    def _save(self) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(self._data, separators=(",", ":")), "utf-8")
            os.replace(temp, self._path)
        except OSError:
            log.warning("the ADP history could not be saved")

    def has_day(self, season: str, day: date) -> bool:
        with self._lock:
            return day.isoformat() in self._data.get(season, {})

    def days_kept(self, season: str) -> int:
        with self._lock:
            return len(self._data.get(season, {}))

    def series(self, field: str, player_id: str) -> tuple[str | None, list[tuple[str, float]]]:
        """``(the first day kept, [(day, place)])`` of the newest season on list
        ``field``, oldest first; a day without the player has no entry."""
        with self._lock:
            history = self._data[max(self._data)] if self._data else {}
            held = sorted(day for day, fields in history.items() if field in fields)
            places = [
                (day, history[day][field][player_id])
                for day in held
                if player_id in history[day][field]
            ]
        return (held[0] if held else None), places

    def moves(self, season: str, field: str, today: date, days: int = 7) -> dict[str, Move]:
        """Per player, how far he moved on list ``field`` against the newest copy at or
        before ``today - days`` (else the oldest copy that is at least a day older than
        the newest). Empty with fewer than two dated copies."""
        with self._lock:
            history = self._data.get(season, {})
            held = sorted(day for day, fields in history.items() if field in fields)
            if len(held) < 2:
                return {}
            newest = held[-1]
            target = (date.fromisoformat(newest) - timedelta(days=days)).isoformat()
            older = [d for d in held[:-1] if d <= target]
            base = older[-1] if older else held[0]
            span = (date.fromisoformat(newest) - date.fromisoformat(base)).days
            if span < 1:
                return {}
            now, then = history[newest][field], history[base][field]
            return {
                pid: Move(change=then[pid] - place, days=span)
                for pid, place in now.items()
                if pid in then
            }
