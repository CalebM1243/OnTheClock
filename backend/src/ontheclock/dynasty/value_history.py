"""A daily copy of the dynasty trade values, so the values page can show who rose and fell.

A day that isn't kept can't be shown later, so the server keeps one dated copy a day
(:mod:`ontheclock.board.snapshots` calls :func:`keep_today`): for both formats, each of the
top :data:`KEEP_PLAYERS` players' value and place, with the season whose list it was and
what the curves were fitted on. Values move in jumps when either changes, so copies are
only comparable while both stay the same. Public data, nothing about any account. Kept
:data:`KEEP_DAYS` days, in one small JSON file beside the accounts file (memory only on a
server without one); a file that can't be read is replaced by a new one.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from ontheclock.dynasty.current_chart import current_chart
from ontheclock.dynasty.trade_value import Chart, TradeFormat, load_chart_file
from ontheclock.sessions.advice import (
    ProjectionStore,
    ProjectionsUnavailableError,
    current_draft_season,
)

log = logging.getLogger(__name__)

VALUES_FILE = "dynasty_values.json"
KEEP_DAYS = 120
KEEP_PLAYERS = 300
MAX_FILE_BYTES = 8_000_000
"""A file bigger than this is not read (it is not ours)."""


@dataclass(frozen=True)
class DayValues:
    """One format's chart as it stood on one day."""

    season: str
    fitted_on: str
    players: dict[str, tuple[float, int]]
    """Player id to value and place."""


MONTH_AGO = 30
"""A change is against the copy this many days old,"""
LEAST_DAYS = 7
"""or, until there is one, against the oldest copy at least this old."""


@dataclass(frozen=True)
class Change:
    """A player against an earlier copy; both ``None`` for one who wasn't in it."""

    places: int | None
    """Places gained (positive: higher on the list now)."""
    value: float | None


def comparable(
    history: ValueHistory, fmt: TradeFormat, season: str, fitted_on: str
) -> list[tuple[date, DayValues]]:
    """The copies taken from the same season's list and the same curves, oldest first:
    values jump when either changes, so nothing is compared across it."""
    return [
        (day, held)
        for day, held in history.days(fmt)
        if (held.season, held.fitted_on) == (season, fitted_on)
    ]


def changes(
    kept: list[tuple[date, DayValues]], chart: Chart, today: date
) -> tuple[int, dict[str, Change]] | None:
    """How many days back, and each of the chart's top :data:`KEEP_PLAYERS` against
    then; ``None`` while no copy is :data:`LEAST_DAYS` old."""
    month = [(d, h) for d, h in kept if (today - d).days >= MONTH_AGO]
    if month:
        day, then = month[-1]
    elif kept and (today - kept[0][0]).days >= LEAST_DAYS:
        day, then = kept[0]
    else:
        return None
    found: dict[str, Change] = {}
    for player in chart.players:
        if player.place > KEEP_PLAYERS:
            continue
        before = then.players.get(player.player_id)
        found[player.player_id] = (
            Change(None, None)
            if before is None
            else Change(before[1] - player.place, round(player.value - before[0], 1))
        )
    return (today - day).days, found


def _read_day(raw: Any) -> DayValues:
    return DayValues(
        str(raw["season"]),
        str(raw["fitted_on"]),
        {str(pid): (float(value), int(place)) for pid, (value, place) in raw["players"].items()},
    )


class ValueHistory:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._days: dict[str, dict[TradeFormat, DayValues]] = self._load()

    def _load(self) -> dict[str, dict[TradeFormat, DayValues]]:
        if self._path is None or not self._path.is_file():
            return {}
        try:
            if self._path.stat().st_size > MAX_FILE_BYTES:
                raise ValueError("file too large")
            raw = json.loads(self._path.read_text("utf-8"))
            return {
                date.fromisoformat(day).isoformat(): {
                    TradeFormat(fmt): _read_day(held) for fmt, held in formats.items()
                }
                for day, formats in raw.items()
            }
        except (OSError, ValueError, KeyError, AttributeError, TypeError, OverflowError):
            log.warning("the dynasty value history could not be read; starting a new one")
            return {}

    def record(self, day: date, chart: Chart, season: str, fitted_on: str) -> None:
        """Keep ``chart`` as ``day``'s copy of its format, replacing an earlier one."""
        top = sorted(chart.players, key=lambda p: p.place)[:KEEP_PLAYERS]
        held = DayValues(season, fitted_on, {p.player_id: (p.value, p.place) for p in top})
        with self._lock:
            self._days.setdefault(day.isoformat(), {})[chart.format] = held
            cutoff = (day - timedelta(days=KEEP_DAYS)).isoformat()
            for old in [d for d in self._days if d < cutoff]:
                del self._days[old]
            self._save()

    def _save(self) -> None:
        if self._path is None:
            return
        data = {
            day: {
                fmt.value: {"season": d.season, "fitted_on": d.fitted_on, "players": d.players}
                for fmt, d in formats.items()
            }
            for day, formats in self._days.items()
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(data, separators=(",", ":")), "utf-8")
            os.replace(temp, self._path)
        except OSError:
            log.warning("the dynasty value history could not be saved")

    def has_day(self, day: date, fmt: TradeFormat) -> bool:
        with self._lock:
            return fmt in self._days.get(day.isoformat(), {})

    def days(self, fmt: TradeFormat) -> list[tuple[date, DayValues]]:
        """The kept copies of one format, oldest first."""
        with self._lock:
            return [
                (date.fromisoformat(day), formats[fmt])
                for day, formats in sorted(self._days.items())
                if fmt in formats
            ]


async def keep_today(
    history: ValueHistory,
    store: ProjectionStore,
    today: date,
    drafted: Callable[[], str] = current_draft_season,
) -> bool:
    """Keep today's chart for each format that is missing it; whether any was kept. A
    list saved before a restart is not today's and is left for the next look."""
    kept = False
    for fmt in TradeFormat:
        if history.has_day(today, fmt):
            continue
        found = await current_chart(store, fmt, drafted())
        if found is None:
            continue
        chart, season = found
        try:
            payload = await store.payload(season)
        except ProjectionsUnavailableError:
            continue
        if payload.saved_copy:
            continue
        fitted_on = load_chart_file().fitted_on
        history.record(today, chart, season, fitted_on)
        kept = True
    if kept:
        log.info("kept today's dynasty values")
    return kept
