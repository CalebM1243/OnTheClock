"""The average picks a caller may be shown (#2918).

Sleeper's list is shown to the owner only (switch ``site_average_picks``). Everyone else is
shown Fantasy Football Calculator's, which says its numbers are free to use with a mention
(https://help.fantasyfootballcalculator.com/article/42-adp-rest-api). It is read once a day
for the whole server, never per visitor, and kept on disk.

Only what is shown changes: advice, predictions and the order of every list keep reading
what they read before.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

from ontheclock.adapters.sleeper.projections import (
    LIST_FIELDS,
    SleeperStatRow,
    player_name,
    position_of,
)
from ontheclock.domain.nfl import name_key
from ontheclock.ffc.snapshot import (
    BASE_URL,
    Fetch,
    NotOpenError,
    RefusedError,
    check_answer,
    http_fetch,
)

log = logging.getLogger(__name__)

SITE: Final = "sleeper"
OTHERS: Final = "ffc"
FILE_NAME = "ffc-shown.json"
TEAMS = 12
"""The league size their places are read for."""
FORMAT_OF = {"adp_ppr": "ppr", "adp_half_ppr": "half-ppr", "adp_std": "standard", "adp_2qb": "2qb"}
"""Sleeper's list fields and their format of the same scoring."""
FRESH = timedelta(hours=20)
TOO_OLD = timedelta(days=14)
RETRY = timedelta(hours=1)
SOON_SECONDS = 2.0
_THEIR_POSITIONS = {"PK": "K", "DST": "DEF"}


@dataclass(frozen=True)
class Theirs:
    name: str
    position: str
    team: str
    pick: float


@dataclass(frozen=True)
class Ours:
    """One of our players, as much as a match needs."""

    key: str
    name: str
    position: str
    team: str | None


def _their_rows(raw: object) -> tuple[Theirs, ...]:
    players = raw.get("players") if isinstance(raw, dict) else None
    out = []
    for one in players if isinstance(players, list) else []:
        position = _THEIR_POSITIONS.get(one["position"], one["position"])
        out.append(Theirs(one["name"], position, str(one.get("team") or ""), float(one["adp"])))
    return tuple(out)


def _match_key(name: str, position: str, team: str | None) -> tuple[str, str]:
    # A defense is its club: the two lists name it differently.
    return (team or "", position) if position == "DEF" else (name_key(name), position)


def match(theirs: Iterable[Theirs], ours: Iterable[Ours]) -> dict[str, float]:
    """``{our key: their pick}``. By name and position; where either list has two of those,
    by club too, and if that does not tell them apart, neither gets a number."""
    listed: dict[tuple[str, str], list[Theirs]] = {}
    for one in theirs:
        listed.setdefault(_match_key(one.name, one.position, one.team), []).append(one)
    mine: dict[tuple[str, str], list[Ours]] = {}
    for player in ours:
        mine.setdefault(_match_key(player.name, player.position, player.team), []).append(player)
    out: dict[str, float] = {}
    for key, players in mine.items():
        found = listed.get(key, [])
        if len(players) == 1 and len(found) == 1:
            out[players[0].key] = found[0].pick
            continue
        for player in players:
            same = [t for t in found if t.team == player.team]
            if len(same) == 1 and sum(p.team == player.team for p in players) == 1:
                out[player.key] = same[0].pick
    return out


class ShownPicks:
    """Their lists, read at most once a day for each season and format."""

    def __init__(
        self,
        path: Path | None,
        fetch: Fetch = http_fetch,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        pause: Callable[[float], None] = time.sleep,
    ) -> None:
        self._path = path
        self._fetch = fetch
        self._now = now
        self._pause = pause
        self._lock = threading.Lock()
        self._tried: dict[str, datetime] = {}
        self._kept: dict[str, tuple[datetime, str]] = self._load()

    def held(self, season: str, fmt: str) -> tuple[Theirs, ...]:
        """:meth:`listed` as it is held now: no read and no wait."""
        held = self._kept.get(f"{season}/{fmt}")
        if held is None or self._now() - held[0] > TOO_OLD:
            return ()
        return _their_rows(json.loads(held[1]))

    def listed(self, season: str, fmt: str) -> tuple[Theirs, ...]:
        """Their list; empty when there is none under 14 days old. Blocks on a read: call
        off the event loop."""
        key = f"{season}/{fmt}"
        with self._lock:
            now = self._now()
            held = self._kept.get(key)
            tried = self._tried.get(key)
            stale = held is None or now - held[0] >= FRESH
            if stale and (tried is None or now - tried >= RETRY):
                self._tried[key] = now
                held = self._read(season, fmt, key, now) or held
            if held is None or now - held[0] > TOO_OLD:
                return ()
            return _their_rows(json.loads(held[1]))

    def _read(self, season: str, fmt: str, key: str, now: datetime) -> tuple[datetime, str] | None:
        url = f"{BASE_URL}/{fmt}?teams={TEAMS}&year={season}&position=all"
        try:
            status, body = self._fetch(url)
            if status != 200:
                raise RefusedError(f"HTTP {status}")
            raw, _ = check_answer(body)
        except NotOpenError:
            return None
        except Exception as exc:  # their server: any failure is no new list
            log.warning("the other average picks could not be read (%s)", type(exc).__name__)
            return None
        kept = (now, json.dumps(raw, separators=(",", ":")))
        self._kept[key] = kept
        self._save()
        return kept

    def _load(self) -> dict[str, tuple[datetime, str]]:
        if self._path is None:
            return {}
        try:
            raw = json.loads(self._path.read_text("utf-8"))
            return {
                key: (datetime.fromisoformat(one["at"]), json.dumps(one["answer"]))
                for key, one in raw.items()
            }
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            log.warning("the kept average picks could not be read; reading them again")
            return {}

    def _save(self) -> None:
        if self._path is None:
            return
        out = {
            key: {"at": at.isoformat(), "answer": json.loads(text)}
            for key, (at, text) in self._kept.items()
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(out, separators=(",", ":")), "utf-8")
            os.replace(temp, self._path)
        except OSError:
            log.warning("the average picks could not be saved")

    async def soon(self, season: str, field: str) -> tuple[Theirs, ...]:
        """Their list for a draft under way, which must not wait on their server: after
        :data:`SOON_SECONDS` what is held is used, and the read goes on for the next asker."""
        fmt = FORMAT_OF[field]
        if self._lock.locked():
            return self.held(season, fmt)
        try:
            return await asyncio.wait_for(asyncio.to_thread(self.listed, season, fmt), SOON_SECONDS)
        except TimeoutError:
            return self.held(season, fmt)

    def places(self, season: str, field: str, ours: Iterable[Ours]) -> dict[str, float]:
        """``{our key: average pick}`` of their list for Sleeper's list field ``field``."""
        return match(self.listed(season, FORMAT_OF[field]), ours)


def our_players(rows: Iterable[SleeperStatRow]) -> list[Ours]:
    """Sleeper's rows as :class:`Ours`, keyed by player id."""
    out: dict[str, Ours] = {}
    for row in rows:
        position = position_of(row)
        if position is None:
            continue
        team = row.player.team if row.player is not None else None
        out[row.player_id] = Ours(row.player_id, player_name(row), position.value, team)
    return list(out.values())


def with_picks(
    rows: Iterable[SleeperStatRow], places: Mapping[str, Mapping[str, float]]
) -> tuple[SleeperStatRow, ...]:
    """``rows`` with their list fields replaced by ``places`` (field -> player id -> pick):
    everything that reads a place from a row then reads theirs, or none."""
    listed = set(LIST_FIELDS.values()) | set(FORMAT_OF)
    out = []
    for row in rows:
        stats = {name: value for name, value in row.stats.items() if name not in listed}
        stats.update(
            {field: at[row.player_id] for field, at in places.items() if row.player_id in at}
        )
        out.append(row.model_copy(update={"stats": stats}))
    return tuple(out)


def rows_for_others(
    picks: ShownPicks, season: str, rows: Iterable[SleeperStatRow], fields: Iterable[str]
) -> tuple[SleeperStatRow, ...]:
    """:func:`with_picks` with their lists for ``fields``. Blocks on a read."""
    rows = tuple(rows)
    ours = our_players(rows)
    return with_picks(rows, {field: picks.places(season, field, ours) for field in fields})
