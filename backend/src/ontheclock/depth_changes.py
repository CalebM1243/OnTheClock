"""Who moved up or down a depth chart (issue #2707): the part that remembers, so a page can
list it later.

Sleeper's player list says today's order and nothing about yesterday's. Once a day this takes
each club's first :data:`PLACES` at QB, RB, WR and TE, in the order the team pages show
(:func:`~ontheclock.nfl_team.depth_of`), and writes a row for each man whose place or club
differs from the one held. Public data, nothing about any account, one small file beside the
average pick history, kept all year.

* The first look has nothing to compare with: it only remembers.
* A change is written only once two copies agree on it, dated to the first, so an edit undone
  the next day leaves nothing.
* A club with nobody on today's chart is left as it was.
* A chart much smaller than the one held is skipped, not read as "everybody gone". One that
  stays so for :data:`SHORT_LOOKS` looks in a row is taken as true.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from ontheclock import nfl_team
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.sessions.depth_chart import Condition, Depth

log = logging.getLogger(__name__)

DEPTH_FILE = "depth_changes.json"
PLACES = 4
POSITIONS = frozenset({"QB", "RB", "WR", "TE"})
KEEP_DAYS = 400
MAX_ROWS = 12_000
"""Keeps the file under 2 MB; the oldest rows go first."""
MAX_FILE_BYTES = 4_000_000
"""A file bigger than this is not read (it is not ours)."""
LEAST_SHARE = 0.8
SHORT_LOOKS = 7


@dataclass(frozen=True)
class Spot:
    """A man on a chart: his club, position and place there."""

    name: str
    position: str
    club: str
    place: int


@dataclass(frozen=True)
class Change:
    player_id: str
    name: str
    position: str
    club: str
    """The club of the chart he moved on: the new one, or the one he left the chart of."""
    was_club: str | None
    """Set when he also changed clubs: the club he was on the chart of before."""
    before: int | None
    """``None``: he wasn't on the chart."""
    after: int | None
    """``None``: he is off it now."""
    day: str


def chart_of(
    players: Mapping[str, SleeperPlayer],
    depth: Mapping[str, Depth],
    conditions: Mapping[str, Condition],
) -> dict[str, Spot]:
    """Player id -> his spot, for the first :data:`PLACES` of every club's chart."""
    found: dict[str, Spot] = {}
    clubs = {p.team for pid in depth if (p := players.get(pid)) is not None and p.team}
    for club in clubs:
        for group in nfl_team.depth_of(club, players, depth, conditions):
            if group.position in POSITIONS:
                for spot in group.players[:PLACES]:
                    found[spot.player_id] = Spot(spot.name, group.position, club, spot.place)
    return found


@dataclass
class _State:
    since: str = ""
    """The day of the first look: what the rows go back to."""
    day: str = ""
    """The day of the last look; empty before the first."""
    held: dict[str, Spot] = field(default_factory=dict)
    pending: dict[str, tuple[Spot | None, str]] = field(default_factory=dict)
    """Player id -> (what one copy said, its day), until another agrees."""
    short: int = 0
    rows: list[Change] = field(default_factory=list)


class DepthChanges:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._state = self._load()

    def rows(self) -> list[Change]:
        """Every change held, in the order they were confirmed."""
        with self._lock:
            return list(self._state.rows)

    def since(self) -> str | None:
        """The day of the first look, ``None`` before it."""
        with self._lock:
            return self._state.since or None

    def last_day(self) -> date | None:
        """The day of the newest look, ``None`` before the first."""
        with self._lock:
            return date.fromisoformat(self._state.day) if self._state.day else None

    def looked(self, today: date) -> bool:
        with self._lock:
            return self._state.day == today.isoformat()

    def look(self, chart: Mapping[str, Spot], today: date) -> int:
        """Compare today's chart with the one held; how many rows it wrote."""
        with self._lock:
            state = self._state
            seen = today.isoformat()
            # An empty chart is no chart: the list has not said anything.
            if not chart or state.day == seen:
                return 0
            if not state.day:
                state.since = state.day = seen
                state.held = dict(chart)
                self._save()
                return 0
            state.day = seen
            state.short = state.short + 1 if len(chart) < len(state.held) * LEAST_SHARE else 0
            if 0 < state.short < SHORT_LOOKS:
                log.warning("the depth chart is much smaller than the one held: skipped")
                self._save()
                return 0
            written = len(state.rows)
            _compare(state, chart, seen)
            added = len(state.rows) - written
            _prune(state, today)
            self._save()
            return added

    def _load(self) -> _State:
        if self._path is None or not self._path.is_file():
            return _State()
        try:
            if self._path.stat().st_size > MAX_FILE_BYTES:
                raise ValueError("file too large")
            raw = json.loads(self._path.read_text("utf-8"))
            return _State(
                since=str(raw["since"]),
                day=str(raw["day"]),
                held={str(k): Spot(*v) for k, v in raw["held"].items()},
                pending={
                    str(k): (None if v[0] is None else Spot(*v[0]), str(v[1]))
                    for k, v in raw["pending"].items()
                },
                short=int(raw["short"]),
                rows=[Change(**row) for row in raw["rows"]],
            )
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
            log.warning("the depth changes file could not be read; it is set aside")
            try:
                os.replace(self._path, self._path.with_suffix(".damaged"))
            except OSError:
                log.warning("the unreadable depth changes file could not be moved")
            return _State()

    def _save(self) -> None:
        if self._path is None:
            return
        state = self._state
        body = {
            "since": state.since,
            "day": state.day,
            "held": {pid: _listed(spot) for pid, spot in state.held.items()},
            "pending": {
                pid: [None if spot is None else _listed(spot), day]
                for pid, (spot, day) in state.pending.items()
            },
            "short": state.short,
            "rows": [vars(row) for row in state.rows],
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(body, separators=(",", ":")), "utf-8")
            os.replace(temp, self._path)
        except OSError:
            log.warning("the depth changes could not be saved")


def _listed(spot: Spot) -> list[str | int]:
    return [spot.name, spot.position, spot.club, spot.place]


def _where(spot: Spot | None) -> tuple[str, str, int] | None:
    """What makes two copies agree; a name respelled is no move."""
    return None if spot is None else (spot.position, spot.club, spot.place)


def _compare(state: _State, chart: Mapping[str, Spot], seen: str) -> None:
    charted = {spot.club for spot in chart.values()}
    for pid in sorted(state.held.keys() | chart.keys() | state.pending.keys()):
        was, now = state.held.get(pid), chart.get(pid)
        # A club that vanished from the list says nothing about its men.
        if now is None and was is not None and was.club not in charted:
            continue
        waiting = state.pending.pop(pid, None)
        if _where(now) == _where(was):
            continue
        if waiting is None or _where(waiting[0]) != _where(now):
            state.pending[pid] = (now, seen)
            continue
        row = _row(pid, was, now, waiting[1])
        if row is not None:
            state.rows.append(row)
        if now is None:
            del state.held[pid]
        else:
            state.held[pid] = now


def _row(pid: str, was: Spot | None, now: Spot | None, day: str) -> Change | None:
    spot = now or was
    if spot is None:
        return None
    return Change(
        pid,
        spot.name,
        spot.position,
        spot.club,
        was.club if was is not None and was.club != spot.club else None,
        None if was is None else was.place,
        None if now is None else now.place,
        day,
    )


def _prune(state: _State, today: date) -> None:
    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    state.rows = [row for row in state.rows if row.day >= cutoff][-MAX_ROWS:]
