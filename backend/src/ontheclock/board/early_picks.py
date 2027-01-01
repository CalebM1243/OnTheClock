"""One copy a week of the next season's draft list, all year (issue #2260).

The early-picks page shows where players go in drafts for next season, and how that has
moved. :mod:`.adp_history` can't serve it: it keeps 45 days of the season the board
shows. This keeps one small copy a week (the top ``KEEP_PLAYERS`` of each list, about
20 kB) of the next season's list, in one JSON file beside the accounts file (memory only
on a server without one): public data, nothing about any account.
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

EARLY_FILE = "early_picks.json"
FIELDS = ("adp_ppr", "adp_half_ppr", "adp_std", "adp_2qb")
KEEP_PLAYERS = 300
MAX_SEASONS = 2
MAX_WEEKS = 60
MAX_FILE_BYTES = 4_000_000
"""A file bigger than this is not read (it is not ours)."""

Fields = dict[str, dict[str, float]]
"""List field -> player id -> average pick."""


@dataclass(frozen=True)
class Copy:
    day: date
    places: dict[str, float]


def week_of(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


class EarlyPicks:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()
        # season -> ISO week -> (day it was taken, lists)
        self._data: dict[str, dict[str, tuple[str, Fields]]] = self._load()

    def _load(self) -> dict[str, dict[str, tuple[str, Fields]]]:
        if self._path is None or not self._path.is_file():
            return {}
        try:
            if self._path.stat().st_size > MAX_FILE_BYTES:
                raise ValueError("file too large")
            raw = json.loads(self._path.read_text("utf-8"))
            return {
                str(season): {
                    str(week): (
                        date.fromisoformat(copy["day"]).isoformat(),
                        {
                            str(field): {str(pid): float(at) for pid, at in places.items()}
                            for field, places in copy["lists"].items()
                        },
                    )
                    for week, copy in weeks.items()
                }
                for season, weeks in raw.items()
            }
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            log.warning("the early picks file could not be read; starting a new one")
            return {}

    def has_week(self, season: str, day: date) -> bool:
        with self._lock:
            return week_of(day) in self._data.get(season, {})

    def record(self, season: str, rows: Iterable[SleeperStatRow], today: date) -> bool:
        """Keep this week's copy of ``season``'s lists unless one is already kept.
        Returns whether anything was kept (a payload that lists nobody keeps nothing)."""
        rows = list(rows)
        fields: Fields = {}
        for field in FIELDS:
            places = listed_places(rows, field)
            best = sorted(places.items(), key=lambda kv: (kv[1], kv[0]))[:KEEP_PLAYERS]
            if best:
                fields[field] = {f"sleeper:{pid}": at for pid, at in best}
        if not fields:
            return False
        with self._lock:
            weeks = self._data.setdefault(season, {})
            if week_of(today) in weeks:
                return False
            weeks[week_of(today)] = (today.isoformat(), fields)
            while len(weeks) > MAX_WEEKS:
                del weeks[min(weeks)]
            while len(self._data) > MAX_SEASONS:
                del self._data[min(self._data)]
            self._save()
        return True

    def week_ago(self, season: str, field: str, today: date) -> Copy | None:
        """The newest copy of ``field`` at least a week old; ``None`` before there is one."""
        latest = (today - timedelta(days=7)).isoformat()
        with self._lock:
            held = [
                (day, lists[field])
                for day, lists in self._data.get(season, {}).values()
                if field in lists and day <= latest
            ]
        if not held:
            return None
        day, places = max(held, key=lambda one: one[0])
        return Copy(day=date.fromisoformat(day), places=places)

    def by(self, season: str, field: str, day: date) -> Copy | None:
        """The newest copy of ``field`` taken on ``day`` or before; ``None`` with none."""
        with self._lock:
            held = [
                (taken, lists[field])
                for taken, lists in self._data.get(season, {}).values()
                if field in lists and taken <= day.isoformat()
            ]
        if not held:
            return None
        taken, places = max(held, key=lambda one: one[0])
        return Copy(day=date.fromisoformat(taken), places=places)

    def _save(self) -> None:
        if self._path is None:
            return
        data = {
            season: {week: {"day": day, "lists": lists} for week, (day, lists) in weeks.items()}
            for season, weeks in self._data.items()
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(data, separators=(",", ":")), "utf-8")
            os.replace(temp, self._path)
        except OSError:
            log.warning("the early picks could not be saved")
