"""Count the absences into the file the server reads (``ontheclock time-out count``).

For each body part and position: how many absences there were, the share back by each week
(Kaplan-Meier: an absence the season cut short says only that he was still out after that
many weeks, so it counts among those "still out" up to then and no further), and how often
those who came back missed another game hurt within four weeks. Run again each summer.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from pathlib import Path

from ontheclock.nflverse.cache import Cache, NflverseError
from ontheclock.time_out.cases import POSITIONS, Case, season_cases
from ontheclock.time_out.parts import LABELS

TABLES = ("injuries", "weekly_rosters", "snap_counts")
FIRST_SEASON = 2013
"""Snap counts start here."""
RESERVE_FROM = 2020
"""The rules for reserve changed: older stays on it are not comparable."""
MIN_CASES = 40
MAX_WEEKS = 12
ALL = "ALL"
_log = logging.getLogger(__name__)


def curve(cases: Sequence[Case]) -> list[float]:
    """The share back within 1, 2, ... :data:`MAX_WEEKS` weeks."""
    still_out = 1.0
    found: list[float] = []
    for week in range(1, MAX_WEEKS + 1):
        at_risk = sum(c.weeks >= week for c in cases)
        back = sum(c.back and c.weeks == week for c in cases)
        if at_risk:
            still_out *= 1 - back / at_risk
        found.append(round(1 - still_out, 3))
    return found


def summary(cases: Sequence[Case]) -> dict[str, object]:
    """One group's numbers; under :data:`MIN_CASES`, only how many."""
    if len(cases) < MIN_CASES:
        return {"cases": len(cases)}
    later = [c.again for c in cases if c.again is not None]
    return {
        "cases": len(cases),
        "back": curve(cases),
        "again": round(sum(later) / len(later), 3) if later else None,
    }


def groups(cases: Sequence[Case]) -> dict[str, object]:
    return {
        "all": summary(cases),
        "off_reserve": summary([c for c in cases if not c.reserve]),
        "on_reserve": summary([c for c in cases if c.reserve and c.season >= RESERVE_FROM]),
    }


def table(cases: Sequence[Case], seasons: Sequence[int]) -> dict[str, object]:
    parts: dict[str, object] = {}
    for part in sorted(LABELS):
        mine = [c for c in cases if c.part == part]
        if not mine:
            continue
        parts[part] = {
            position: groups([c for c in mine if position in (ALL, c.position)])
            for position in (ALL, *POSITIONS)
        }
    return {"first": min(seasons), "last": max(seasons), "parts": parts}


def load(root: Path, seasons: Sequence[int]) -> list[Case]:
    """The absences of ``seasons`` from the nflverse cache at ``root``."""
    cache = Cache(root)
    found: list[Case] = []
    share: dict[str, float] = {}
    for season in sorted(seasons):
        try:
            rows, share = season_cases(
                season,
                cache.rows("weekly_rosters", season),
                cache.rows("snap_counts", season),
                cache.rows("injuries", season),
                share,
            )
        except NflverseError as error:
            raise NflverseError(
                f"{error}. Run: ontheclock nflverse fetch --out {root} --seasons "
                f"{min(seasons)}-{max(seasons)} --tables {' '.join(TABLES)}"
            ) from error
        found += rows
        _log.info("%s: %d absences", season, len(rows))
    return found


def text(cases: Sequence[Case], seasons: Sequence[int]) -> str:
    """The file's content: the same cases always give the same bytes."""
    return json.dumps(table(cases, seasons), sort_keys=True, separators=(",", ":")) + "\n"
