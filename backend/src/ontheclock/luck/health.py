"""Who was out hurt, from nflverse's weekly rosters and injury reports (CC BY 4.0).

Read when a page first asks, kept in memory and read again after a day. The files are
downloaded to a temporary directory and not kept: only the players and weeks are.

**Out hurt** in a week is, for a player on a club's roster that week (a club on its bye
has no rows):

* on a reserve list for an injury: ``status`` RES with ``status_description_abbr`` R01
  (injured reserve), R04 (physically unable to perform), R05 (non-football injury) or
  R48 (injured reserve, to return). Other reserve codes are not counted: what they mean
  isn't certain enough.
* or listed Out on the injury report;
* or inactive on game day (INA) while listed Doubtful or Questionable.

A report line saying "Not injury related" counts for nothing. Practice squad, cut and
retired players (DEV, CUT, RET) and the exempt list (EXE) are not counted.
"""

from __future__ import annotations

import logging
import tempfile
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from ontheclock.domain.nfl import normalize_team
from ontheclock.luck.injuries import Health
from ontheclock.nflverse.cache import Cache, NflverseError

log = logging.getLogger(__name__)

HURT_CODES = frozenset({"R01", "R04", "R05", "R48"})
EVERY_S = 24 * 60 * 60.0
AFTER_FAILURE_S = 60 * 60.0

Rows = Iterable[Mapping[str, str]]

_ROSTER = (
    "game_type",
    "week",
    "team",
    "status",
    "status_description_abbr",
    "gsis_id",
    "sleeper_id",
    "espn_id",
)
_INJURY = ("game_type", "week", "gsis_id", "report_status", "report_primary_injury")


def _only(rows: Rows, keys: tuple[str, ...]) -> Iterable[dict[str, str]]:
    """The wanted columns of each row: the files have dozens."""
    return ({k: row.get(k) or "" for k in keys} for row in rows)


def _reports(rows: Rows) -> dict[tuple[str, int], str]:
    """Out, Doubtful or Questionable by player and week, injuries only."""
    found: dict[tuple[str, int], str] = {}
    for row in _only(rows, _INJURY):
        words = row["report_primary_injury"].lower()
        hurt = not words.startswith("not injury related")
        if row["game_type"] == "REG" and row["report_status"] and hurt:
            found[row["gsis_id"], int(row["week"])] = row["report_status"]
    return found


def _out_hurt(status: str, code: str, report: str | None) -> bool:
    if status == "RES" and code in HURT_CODES:
        return True
    if report == "Out":
        return status in ("ACT", "INA", "RES")
    return status == "INA" and report in ("Doubtful", "Questionable")


class _Kind:
    """The players of one site, by its own ids, as the roster file is read."""

    def __init__(self, ids: str) -> None:
        self._ids = ids
        self._hurt: dict[str, set[int]] = {}
        self._clubs: dict[str, str] = {}
        self._known: set[str] = set()

    def add(self, row: Mapping[str, str], week: int, team: str | None, hurt: bool) -> None:
        player = row[self._ids].split(".")[0]
        if not player:
            return
        self._known.add(player)
        if team:
            self._clubs[player] = team
        if hurt:
            self._hurt.setdefault(player, set()).add(week)

    def health(self, weeks: frozenset[int]) -> Health:
        hurt = {p: frozenset(w) for p, w in self._hurt.items()}
        return Health(hurt, frozenset(self._known), weeks, self._clubs)


def healths_of(rosters: Rows, injuries: Rows, kinds: tuple[str, ...]) -> list[Health]:
    """One :class:`Health` for each id column, from one reading of the files: the roster
    file has some 40,000 rows, which are most of the work."""
    reports = _reports(injuries)
    found = [_Kind(ids) for ids in kinds]
    weeks: set[int] = set()
    for row in _only(rosters, _ROSTER):
        if row["game_type"] != "REG":
            continue
        week = int(row["week"])
        weeks.add(week)
        team = normalize_team(row["team"])
        report = reports.get((row["gsis_id"], week))
        hurt = _out_hurt(row["status"], row["status_description_abbr"], report)
        for kind in found:
            kind.add(row, week, team, hurt)
    return [kind.health(frozenset(weeks)) for kind in found]


def health_of(rosters: Rows, injuries: Rows, ids: str = "sleeper_id") -> Health:
    """``ids``: the roster column that names the players, ``sleeper_id`` or ``espn_id``."""
    return healths_of(rosters, injuries, (ids,))[0]


@dataclass(frozen=True)
class Files:
    """One season's files, read for both platforms' player ids."""

    sleeper: Health
    espn: Health


def download(season: int) -> Files:
    with tempfile.TemporaryDirectory(prefix="injuries-") as folder:
        cache = Cache(Path(folder))
        cache.fetch("weekly_rosters", season)
        cache.fetch("injuries", season)
        sleeper, espn = healths_of(
            cache.rows("weekly_rosters", season),
            cache.rows("injuries", season),
            ("sleeper_id", "espn_id"),
        )
    found = Files(sleeper, espn)
    if not sleeper.weeks:
        raise NflverseError(f"no {season} weeks in the roster file")
    return found


@dataclass
class _Held:
    files: Files | None
    next_read: float


class HealthStore:
    """One reading of the files at a time; a failed one keeps the last good copy."""

    def __init__(
        self,
        read: Callable[[int], Files] = download,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._read = read
        self._clock = clock
        self._lock = threading.Lock()
        self._held: dict[int, _Held] = {}

    def get(self, season: int) -> Files | None:
        """``None``: the files can't be read now. Blocks while they download."""
        with self._lock:
            held = self._held.get(season)
            if held is not None and self._clock() < held.next_read:
                return held.files
            old = None if held is None else held.files
            try:
                found = self._read(season)
            except (NflverseError, OSError, ValueError, KeyError) as error:
                log.warning("injury files for %s not read: %s", season, error)
                self._held[season] = _Held(old, self._clock() + AFTER_FAILURE_S)
                return old
            self._held[season] = _Held(found, self._clock() + EVERY_S)
            return found
