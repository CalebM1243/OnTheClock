"""Whose injury status changed (issue #2708): the part that remembers, so the card "Since
you last looked" can say it later.

Sleeper's player list says today's word and nothing about yesterday's. Once a day this
compares it with the words held and writes a row for each fantasy player whose word
differs. Public data, nothing about any account, one small file beside the average pick
history.

* The first look has nothing to compare with: it only remembers.
* A player missing from the list is left as he was.
* A look where far fewer men are hurt than are held is skipped, not read as "all healthy".
  One that stays so for :data:`SHORT_LOOKS` looks in a row is taken as true.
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

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.domain.enums import Position
from ontheclock.sessions.depth_chart import Condition

log = logging.getLogger(__name__)

INJURY_FILE = "injury_changes.json"
KEEP_DAYS = 400
MAX_ROWS = 12_000
"""Keeps the file under 2 MB; the oldest rows go first."""
MAX_FILE_BYTES = 4_000_000
"""A file bigger than this is not read (it is not ours)."""
LEAST_SHARE = 0.5
SHORT_ABOVE = 20
"""With this few held, any drop is believed."""
SHORT_LOOKS = 7

_FANTASY = frozenset({Position.QB, Position.RB, Position.WR, Position.TE, Position.K})


@dataclass(frozen=True)
class Change:
    player_id: str
    name: str
    position: str
    before: str | None
    """``None``: he had no injury word."""
    after: str | None
    """``None``: he has none now."""
    day: str


@dataclass
class _State:
    since: str = ""
    day: str = ""
    """The day of the last look; empty before the first."""
    held: dict[str, str] = field(default_factory=dict)
    """Player id -> injury word, only for those who have one."""
    short: int = 0
    rows: list[Change] = field(default_factory=list)


class InjuryChanges:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._state = self._load()

    def rows(self) -> list[Change]:
        """Every change held, oldest first."""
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

    def look(
        self,
        players: Mapping[str, SleeperPlayer],
        conditions: Mapping[str, Condition],
        today: date,
    ) -> int:
        """Compare today's words with those held; how many rows it wrote."""
        hurt = {
            pid: condition.injury
            for pid, condition in conditions.items()
            if condition.injury and (p := players.get(pid)) and p.position in _FANTASY
        }
        with self._lock:
            state = self._state
            seen = today.isoformat()
            # Nobody at all hurt is no read of the list.
            if not hurt or state.day == seen:
                return 0
            if not state.day:
                state.since = state.day = seen
                state.held = hurt
                self._save()
                return 0
            state.day = seen
            short = len(state.held) > SHORT_ABOVE and len(hurt) < len(state.held) * LEAST_SHARE
            state.short = state.short + 1 if short else 0
            if 0 < state.short < SHORT_LOOKS:
                log.warning("far fewer players are listed as hurt than before: skipped")
                self._save()
                return 0
            written = len(state.rows)
            _compare(state, players, hurt, seen)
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
                held={str(k): str(v) for k, v in raw["held"].items()},
                short=int(raw["short"]),
                rows=[Change(**row) for row in raw["rows"]],
            )
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            log.warning("the injury changes file could not be read; it is set aside")
            try:
                os.replace(self._path, self._path.with_suffix(".damaged"))
            except OSError:
                log.warning("the unreadable injury changes file could not be moved")
            return _State()

    def _save(self) -> None:
        if self._path is None:
            return
        state = self._state
        body = {
            "since": state.since,
            "day": state.day,
            "held": state.held,
            "short": state.short,
            "rows": [vars(row) for row in state.rows],
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(body, separators=(",", ":")), "utf-8")
            os.replace(temp, self._path)
        except OSError:
            log.warning("the injury changes could not be saved")


def _compare(
    state: _State,
    players: Mapping[str, SleeperPlayer],
    hurt: Mapping[str, str],
    seen: str,
) -> None:
    for pid in sorted(state.held.keys() | hurt.keys()):
        player = players.get(pid)
        before, after = state.held.get(pid), hurt.get(pid)
        if player is None or before == after:
            continue
        position = player.position.value if player.position else ""
        state.rows.append(Change(pid, player.name, position, before, after, seen))
        if after is None:
            del state.held[pid]
        else:
            state.held[pid] = after


def _prune(state: _State, today: date) -> None:
    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    state.rows = [row for row in state.rows if row.day >= cutoff][-MAX_ROWS:]
