"""Who changed clubs (issue #2209): the part that remembers, so a page can list it later.

Sleeper's player list says where each player is today and nothing about yesterday. Once a
day this compares it with the clubs held and writes a row for each change: player, from,
to, the day seen. Public data, nothing about any account, one small file beside the
average pick history, kept all year.

* The first look has nothing to compare with: it only remembers.
* A player with no club for up to :data:`BACK_DAYS` days who returns to the same one never
  left. After that the row is written, dated the day the club first went empty.
* A player missing from the list is left as he was.
* A club's code renamed (everybody on X is now on Y) is no move.
* More than :data:`MOST_A_DAY` changes in one look is a suspect list: nothing is written.
  A real rush (cut-down day, rookies arriving) is still there the next days, so after
  :data:`RUSH_DAYS` looks in a row it is written, dated the day it was first seen.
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
from typing import Any

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import normalize_team

log = logging.getLogger(__name__)

CLUBS_FILE = "club_changes.json"
MOST_A_DAY = 60
RUSH_DAYS = 3
BACK_DAYS = 3
KEEP_DAYS = 400
MAX_ROWS = 5000
MAX_FILE_BYTES = 8_000_000
"""A file bigger than this is not read (it is not ours)."""
RENAME_LEAST = 5
"""Fewer players than this all moving from one code to another are moves, not a rename."""

_FANTASY = frozenset({Position.QB, Position.RB, Position.WR, Position.TE, Position.K})


@dataclass(frozen=True)
class Change:
    player_id: str
    name: str
    position: str
    before: str | None
    """``None``: he had no club."""
    after: str | None
    """``None``: he has none now."""
    day: str


@dataclass
class _State:
    day: str = ""
    """The day of the last look; empty before the first."""
    teams: dict[str, str] = field(default_factory=dict)
    gone: dict[str, list[str]] = field(default_factory=dict)
    """Player id -> [club he left, day], while it isn't known whether he's back."""
    rush: list[Any] = field(default_factory=list)
    """[first day, looks in a row] while looks are over the limit; else empty."""
    rows: list[Change] = field(default_factory=list)


class ClubChanges:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._state = self._load()

    def rows(self) -> list[Change]:
        """Every change held, oldest first."""
        with self._lock:
            return list(self._state.rows)

    def last_look(self) -> str | None:
        """The day of the newest look, ``None`` before the first."""
        with self._lock:
            return self._state.day or None

    def last_day(self) -> date | None:
        """The day of the newest look, ``None`` before the first."""
        with self._lock:
            return date.fromisoformat(self._state.day) if self._state.day else None

    def looked(self, today: date) -> bool:
        with self._lock:
            return self._state.day == today.isoformat()

    def look(self, players: Mapping[str, SleeperPlayer], today: date) -> int:
        """Compare today's list with the clubs held; how many rows it wrote."""
        with self._lock:
            state = self._state
            if state.day == today.isoformat():
                return 0
            listed = {pid: player for pid, player in players.items() if player.position in _FANTASY}
            if not state.day:
                state.teams = {pid: p.team for pid, p in listed.items() if p.team}
                state.day = today.isoformat()
                self._save()
                return 0
            written = len(state.rows)
            _compare(state, listed, today)
            added = len(state.rows) - written
            _prune(state, today)
            state.day = today.isoformat()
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
                day=str(raw["day"]),
                teams={str(k): normalize_team(str(v)) or "" for k, v in raw["teams"].items()},
                gone={str(k): [str(v[0]), str(v[1])] for k, v in raw["gone"].items()},
                rush=list(raw["rush"]),
                rows=[Change(**row) for row in raw["rows"]],
            )
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
            log.warning("the club changes file could not be read; it is set aside")
            try:
                os.replace(self._path, self._path.with_suffix(".damaged"))
            except OSError:
                log.warning("the unreadable club changes file could not be moved")
            return _State()

    def _save(self) -> None:
        if self._path is None:
            return
        state = self._state
        body = {
            "day": state.day,
            "teams": state.teams,
            "gone": state.gone,
            "rush": state.rush,
            "rows": [vars(row) for row in state.rows],
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(body, separators=(",", ":")), "utf-8")
            os.replace(temp, self._path)
        except OSError:
            log.warning("the club changes could not be saved")


def _moved(state: _State, listed: Mapping[str, SleeperPlayer]) -> dict[str, tuple[str, str]]:
    """Player id -> (club held, club listed), for those that differ ("" is no club)."""
    moved = {}
    for pid, player in listed.items():
        before, after = state.teams.get(pid, ""), player.team or ""
        if before != after:
            moved[pid] = (before, after)
    return moved


def _renamed(state: _State, moved: dict[str, tuple[str, str]]) -> None:
    """Take clubs whose code changed out of ``moved``, keeping the new code."""
    by_club: dict[str, set[str]] = {}
    for pid, club in state.teams.items():
        by_club.setdefault(club, set()).add(pid)
    for club, pids in by_club.items():
        to = {moved[pid][1] if pid in moved else club for pid in pids}
        new = next(iter(to))
        if len(pids) >= RENAME_LEAST and len(to) == 1 and new not in ("", club):
            for pid in pids:
                state.teams[pid] = new
                del moved[pid]


def _compare(state: _State, listed: Mapping[str, SleeperPlayer], today: date) -> None:
    moved = _moved(state, listed)
    _renamed(state, moved)
    seen = today.isoformat()
    if len(moved) > MOST_A_DAY:
        first, looks = state.rush or [seen, 0]
        if looks + 1 < RUSH_DAYS:
            state.rush = [first, looks + 1]
            log.warning("%d club changes at once: nothing written yet", len(moved))
            return
        seen = first
    state.rush = []
    _settle_gone(state, listed, today)
    for pid, (before, after) in moved.items():
        if not after:
            state.gone[pid] = [before, seen]
            del state.teams[pid]
            continue
        state.teams[pid] = after
        if pid in state.gone:
            before = state.gone.pop(pid)[0]
        if before != after:
            state.rows.append(_row(listed[pid], before, after, seen))


def _settle_gone(state: _State, listed: Mapping[str, SleeperPlayer], today: date) -> None:
    """Write the players whose club has been empty too long to be a slip of the list."""
    for pid, (club, since) in list(state.gone.items()):
        if (today - date.fromisoformat(since)).days > BACK_DAYS and pid in listed:
            state.rows.append(_row(listed[pid], club, "", since))
            del state.gone[pid]


def _row(player: SleeperPlayer, before: str, after: str, day: str) -> Change:
    position = player.position.value if player.position else ""
    return Change(player.player_id, player.name, position, before or None, after or None, day)


def _prune(state: _State, today: date) -> None:
    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    state.rows = [row for row in state.rows if row.day >= cutoff][-MAX_ROWS:]
