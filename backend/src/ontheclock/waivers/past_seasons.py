"""Finished seasons for the player view's "Earlier seasons" (issue #2076): each of the last
five, read once from Sleeper's season results, packed, kept on disk and never read again.
Shown only; no advice reads it.

A season being played is never kept: only seasons before the one Sleeper's calendar names
are read. The reads are made in the background after a start, well apart, and go through
the Sleeper client, so the health page's list of outside reads hears of them."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import os
import tempfile
from array import array
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.projections import SleeperStatRow, position_of
from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import team_code

log = logging.getLogger(__name__)

SEASONS = 5
FOLDER = "past_seasons"
VERSION = 1
MIN_PLAYERS = 300
"""A season in which fewer players got into a game is a cut-off or empty answer: it is not
kept, since a kept season is never read again. Real seasons have about 800."""
FIRST_READ_SECONDS = 90.0
BETWEEN_SECONDS = 120.0
RETRY_SECONDS = 3600.0
CHECK_SECONDS = 86400.0
"""How often to look whether another season has finished."""

_UNKEPT = ("adp", "pos_adp", "rank_", "pos_rank", "pts_ppr", "pts_half_ppr", "pts_idp")
_RATES = ("_ypa", "_ypc", "_ypr", "_ypt", "_pct", "_rtg", "_lng")
"""Places, other scorings and averages: nothing a league pays for, and no stat line says them."""


class Client(Protocol):
    async def get_raw_nfl_state(self) -> Any: ...

    async def get_raw_season_stats(self, season: str) -> Any: ...


@dataclass(frozen=True, slots=True)
class PastPlayer:
    position: Position | None
    """His position now, by Sleeper's player list when the season was read."""
    team: str | None
    """His club in that season (its last, for a player who moved)."""
    rookie_year: int | None
    keys: array[int]
    values: array[float]


@dataclass(frozen=True)
class PastSeason:
    year: int
    keys: tuple[str, ...]
    players: Mapping[str, PastPlayer]
    """Only those who got into a game."""
    rookies: Mapping[str, int]
    """The rookie year of players listed with no game, where Sleeper gives one."""

    def stats(self, player: PastPlayer) -> dict[str, float]:
        keys = self.keys
        return {keys[i]: v for i, v in zip(player.keys, player.values, strict=True)}


def _rookie_year(row: SleeperStatRow) -> int | None:
    metadata = None if row.player is None else row.player.metadata
    year = None if metadata is None else metadata.rookie_year
    return int(year) if year is not None and year.isdecimal() and int(year) > 0 else None


def _kept_stat(key: str) -> bool:
    return not key.startswith(_UNKEPT) and not key.endswith(_RATES)


def compact(year: int, payload: object) -> dict[str, Any]:
    """Sleeper's season results as the file keeps them. Rows that can't be read are left out."""
    keys: dict[str, int] = {}
    players: dict[str, list[Any]] = {}
    rookies: dict[str, int] = {}
    for raw in payload if isinstance(payload, list) else []:
        try:
            row = SleeperStatRow.model_validate(raw)
        except ValueError:
            continue
        rookie = _rookie_year(row)
        if row.stats.get("gp", 0.0) < 1.0:
            if rookie is not None:
                rookies[row.player_id] = rookie
            continue
        flat: list[float] = []
        for key, value in row.stats.items():
            if value and math.isfinite(value) and _kept_stat(key):
                flat += [keys.setdefault(key, len(keys)), value]
        position = position_of(row)
        players[row.player_id] = [
            None if position is None else position.value,
            team_code(row.team),
            rookie,
            flat,
        ]
    return {
        "version": VERSION,
        "year": year,
        "keys": list(keys),
        "players": players,
        "rookies": rookies,
    }


def unpacked(held: object) -> PastSeason:
    """A kept file's content; ``ValueError`` (or a kin of it) for one that isn't whole."""
    if not isinstance(held, dict) or held.get("version") != VERSION:
        raise ValueError("not a kept season")
    keys = tuple(str(key) for key in held["keys"])
    players: dict[str, PastPlayer] = {}
    for player_id, (position, team, rookie, flat) in held["players"].items():
        indexes = array("H", (int(i) for i in flat[0::2]))
        if len(flat) % 2 or any(i >= len(keys) for i in indexes):
            raise ValueError("not a kept season")
        players[player_id] = PastPlayer(
            None if position is None else Position(position),
            team_code(team),
            rookie,
            indexes,
            array("f", flat[1::2]),
        )
    rookies = {str(p): int(y) for p, y in held["rookies"].items()}
    return PastSeason(int(held["year"]), keys, players, rookies)


def _write(path: Path, held: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(held, file, separators=(",", ":"))
        os.replace(temporary, path)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(temporary)


class PastSeasons:
    """The finished seasons held now. Requests only ever read what is held."""

    def __init__(
        self,
        kept_dir: Path | None,
        client: Callable[[], Client | None],
        *,
        min_players: int = MIN_PLAYERS,
        between: float = BETWEEN_SECONDS,
    ) -> None:
        self._folder = None if kept_dir is None else kept_dir / FOLDER
        self._client = client
        self._min_players = min_players
        self._between = between
        self._held: dict[int, PastSeason] = {}
        self.current: int | None = None
        """The season Sleeper's calendar named when last asked."""

    def held(self) -> list[PastSeason]:
        """The newest five held, newest first."""
        return [self._held[year] for year in sorted(self._held, reverse=True)[:SEASONS]]

    def wanted(self) -> list[int]:
        """The finished seasons that should be held, newest first."""
        if self.current is None:
            return []
        return list(range(self.current - 1, self.current - 1 - SEASONS, -1))

    def load(self) -> None:
        """What a run before this one kept. A broken file is left out, to be read again."""
        if self._folder is None:
            return
        found: dict[int, PastSeason] = {}
        for path in self._folder.glob("[0-9][0-9][0-9][0-9].json"):
            try:
                season = unpacked(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
                log.warning("a kept season can't be read: %s", path.name)
                continue
            if season.year == int(path.stem) and len(season.players) >= self._min_players:
                found[season.year] = season
        self._held = found

    async def _read(self, client: Client, year: int) -> None:
        compacted = await asyncio.to_thread(
            compact, year, await client.get_raw_season_stats(str(year))
        )
        if len(compacted["players"]) < self._min_players:
            raise ValueError(f"only {len(compacted['players'])} players in {year}")
        self._held = {**self._held, year: unpacked(compacted)}
        if self._folder is not None:
            try:
                await asyncio.to_thread(_write, self._folder / f"{year}.json", compacted)
            except OSError as exc:
                log.warning("season %s could not be kept (%s)", year, type(exc).__name__)

    async def refresh(self) -> bool:
        """Read the finished seasons not held, one at a time; ``False``: try again later."""
        client = self._client()
        if client is None:
            return False
        try:
            state = await client.get_raw_nfl_state()
            season = str(state.get("season") or "") if isinstance(state, dict) else ""
            if not season.isdecimal():
                return False
            self.current = int(season)
            missing = [year for year in self.wanted() if year not in self._held]
            for place, year in enumerate(missing):
                if place:
                    await asyncio.sleep(self._between)
                await self._read(client, year)
        except (AdapterError, ValueError) as exc:
            log.warning("an earlier season could not be read (%s)", type(exc).__name__)
            return False
        return True

    async def run(self) -> None:
        await asyncio.to_thread(self.load)
        await asyncio.sleep(FIRST_READ_SECONDS)
        while True:
            try:
                done = await self.refresh()
            except Exception as exc:  # an extra: never let the loop die
                log.warning("reading earlier seasons stopped (%s)", type(exc).__name__)
                done = False
            await asyncio.sleep(CHECK_SECONDS if done else RETRY_SECONDS)
