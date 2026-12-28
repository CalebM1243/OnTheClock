"""The trade chart (issue #2237, docs/TRADES.md): one number for every player, from the
values the trade check works with (:mod:`ontheclock.trades.no_league`), on a scale where
the best player is 100 and a free pickup is 0, and a copy of each week's numbers to say
who rose and who fell. Kickers and defenses aren't on it."""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ontheclock.trades.no_league import Read, free_worths

log = logging.getLogger(__name__)

SHOWN = 150
LAST_WEEK = 16
"""The chart is shown in weeks 1 to 16: after that almost no weeks are left."""
LATE_WEEK = 12
"""Most leagues' trade deadline is past from here."""
CHART_COPIES_FILE = "trade_chart_copies.json"
KEPT_WEEKS = 3
SHAPES = tuple((scoring, teams) for scoring in ("ppr", "half", "std") for teams in (8, 10, 12, 14))
"""The league shapes a copy is kept of each week (scoring, teams)."""
MAX_FILE_BYTES = 2_000_000


@dataclass(frozen=True)
class Chart:
    week: int
    weeks_counted: int
    values: Mapping[str, int]
    """Player id to value, best first, at most :data:`SHOWN`."""


def chart(teams: int, read: Read) -> Chart:
    worths, weeks = free_worths(teams, read)
    best = max(worths.values(), default=0.0)
    ordered = sorted(worths.items(), key=lambda item: (-item[1], item[0]))[:SHOWN]
    values = {p: round(100 * worth / best) if best > 0 else 0 for p, worth in ordered}
    return Chart(read.week, weeks, values)


class ChartCopies:
    """Each week's numbers, kept beside the accounts file (``None``: memory only)."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._kept: dict[str, dict[str, int]] | None = None

    def get(self, season: str, week: int, shape: str) -> Mapping[str, int] | None:
        with self._lock:
            return self._load().get(_key(season, week, shape))

    def keep(self, season: str, week: int, shape: str, values: Mapping[str, int]) -> None:
        """The first numbers seen in a week are its copy."""
        with self._lock:
            kept = self._load()
            key = _key(season, week, shape)
            if key in kept:
                return
            kept[key] = dict(values)
            oldest = week - KEPT_WEEKS
            for old in list(kept):
                year, past, _ = old.split("/")
                if year != season or int(past) <= oldest:
                    del kept[old]
            self._save(kept)

    def _load(self) -> dict[str, dict[str, int]]:
        if self._kept is None:
            self._kept = {} if self._path is None else _read(self._path)
        return self._kept

    def _save(self, kept: Mapping[str, Mapping[str, int]]) -> None:
        if self._path is None:
            return
        beside = self._path.with_name(self._path.name + ".new")
        try:
            beside.write_text(json.dumps(kept, separators=(",", ":")), encoding="utf-8")
            os.replace(beside, self._path)
        except OSError as exc:
            log.warning("the trade chart's copies could not be saved (%s)", type(exc).__name__)


def _key(season: str, week: int, shape: str) -> str:
    return f"{season}/{week}/{shape}"


def _read(path: Path) -> dict[str, dict[str, int]]:
    """A missing or damaged file means no copies: the changes come back with next week's."""
    try:
        with path.open("rb") as file:
            raw = file.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError("too long")
        return {
            str(key): {str(p): int(v) for p, v in values.items()}
            for key, values in json.loads(raw).items()
            if len(str(key).split("/")) == 3 and str(key).split("/")[1].isdecimal()
        }
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, TypeError, AttributeError, RecursionError) as exc:
        log.warning("the trade chart's copies could not be read (%s)", type(exc).__name__)
        return {}
