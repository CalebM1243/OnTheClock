"""Last season's Steady lists (issue #2780), for the months before this season has one.

Counted once by :func:`ontheclock.waivers.steady.players` for the six positions and the
three usual scorings, kept in memory and, where the server keeps files, on disk. Only the
counted rows are kept, for one season.

It reads the weeks with a :class:`~ontheclock.waivers.live_form.WeeklyStatsStore` of its
own, one week at a time with a pause between: the store the League pages use holds one
season, and asking it for another would empty it for everybody."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from ontheclock.adapters.errors import AdapterError, UnexpectedPayloadError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.backtest.scoring import league_scoring
from ontheclock.waivers import steady
from ontheclock.waivers.live_form import WeeklyStatsStore, form_stats_of
from ontheclock.waivers.stats import SeasonStats

_log = logging.getLogger(__name__)

FOLDER: Final = "steady_past"
VERSION: Final = 1
UNTIL_WEEK: Final = 18
"""Weeks 1 to 17 are counted, as the list of a season just ended counts them."""
SCORINGS: Final[Mapping[str, float]] = {"standard": 0.0, "half": 0.5, "ppr": 1.0}
"""The usual scorings, by points per reception."""
FIRST_READ_SECONDS: Final = 150.0
BETWEEN_SECONDS: Final = 5.0
RETRY_SECONDS: Final = 3600.0
CHECK_SECONDS: Final = 86400.0


@dataclass(frozen=True)
class Calendar:
    season: int
    kind: str
    """Sleeper's ``season_type``: pre, regular, post or off."""
    week: int | None
    has_scores: bool = True
    """False while the calendar's season has no game played (Sleeper's word for it)."""

    @property
    def under_way(self) -> bool:
        return self.kind in ("regular", "post")


def calendar_of(state: object) -> Calendar | None:
    """Sleeper's calendar; ``None`` when it names no season."""
    found = obj(state)
    season = str(found.get("season") or "")
    if not season.isdecimal():
        return None
    week = found.get("week")
    return Calendar(
        int(season),
        str(found.get("season_type") or ""),
        week if isinstance(week, int) else None,
        found.get("season_has_scores") is not False,
    )


def finished_seasons(calendar: Calendar) -> tuple[int, ...]:
    """The seasons to try as "last season", newest first. After the playoffs begin the
    calendar's own season is finished; once it names the next one it has nothing to read
    yet, so the one before is tried too."""
    before = calendar.season - 1
    return (calendar.season, before) if calendar.kind in ("post", "off") else (before,)


@dataclass(frozen=True)
class PastList:
    season: int
    weeks: int
    players: Sequence[steady.Player]


@dataclass(frozen=True)
class _Kept:
    season: int
    weeks: int
    lists: Mapping[str, Mapping[str, Sequence[steady.Player]]]
    """By scoring, then position."""


def _packed_player(one: steady.Player) -> list[Any]:
    c = one.counted
    return [
        one.player_id,
        [c.games, c.median, c.low, c.high, c.best, c.worst, list(c.reached)],
        [[game.week, game.points, int(game.few_snaps)] for game in one.played],
        one.missed,
        one.starter_weeks,
    ]


def _unpacked_player(row: Any, position: str) -> steady.Player:
    player_id, (games, middle, low, high, best, worst, reached), played, missed, starts = row
    return steady.Player(
        str(player_id),
        position,
        steady.Counted(games, middle, low, high, best, worst, tuple(reached)),
        tuple(steady.Game(week, points, bool(few)) for week, points, few in played),
        missed,
        starts,
    )


def _packed(kept: _Kept) -> dict[str, Any]:
    return {
        "version": VERSION,
        "season": kept.season,
        "weeks": kept.weeks,
        "lists": {
            scoring: {
                position: [_packed_player(one) for one in found]
                for position, found in by_position.items()
            }
            for scoring, by_position in kept.lists.items()
        },
    }


def _unpacked(held: Any) -> _Kept:
    """A kept file's content; ``ValueError`` (or a kin of it) for one that isn't whole."""
    if not isinstance(held, dict) or held.get("version") != VERSION:
        raise ValueError("not a kept list")
    lists = {
        scoring: {
            position: [_unpacked_player(row, position) for row in held["lists"][scoring][position]]
            for position in steady.MARKS
        }
        for scoring in SCORINGS
    }
    return _Kept(int(held["season"]), int(held["weeks"]), lists)


def _write(folder: Path, kept: _Kept) -> None:
    """Saves the season's file and removes every other season's."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{kept.season}.json"
    handle, temporary = tempfile.mkstemp(dir=folder, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(_packed(kept), file, separators=(",", ":"))
        os.replace(temporary, path)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
    for other in folder.glob("[0-9][0-9][0-9][0-9].json"):
        if other != path:
            other.unlink(missing_ok=True)


def _count(season: int, stats_of: Callable[[float], SeasonStats]) -> _Kept:
    lists: dict[str, Mapping[str, Sequence[steady.Player]]] = {}
    weeks = 0
    for scoring, per_catch in SCORINGS.items():
        stats = stats_of(per_catch)
        weeks = stats.weeks
        lists[scoring] = {position: steady.players(stats, position) for position in steady.MARKS}
    return _Kept(season, weeks, lists)


class _Paced:
    """The client, one week's read at a time with a pause after each."""

    def __init__(self, client: SleeperClient, pause: float) -> None:
        self._client = client
        self._pause = pause
        self._one = asyncio.Lock()
        self._failed = False

    async def get_week_stats(
        self, season: str, week: int, *, fresh: bool = False
    ) -> list[SleeperStatRow]:
        async with self._one:
            # The store asks for every week at once: after one fails, ask for no more.
            if self._failed:
                raise UnexpectedPayloadError("an earlier week could not be read")
            try:
                rows = await self._client.get_week_stats(season, week, fresh=fresh)
                if not rows:
                    raise UnexpectedPayloadError(f"no stats for week {week}")
            except AdapterError:
                self._failed = True
                raise
            await asyncio.sleep(self._pause)
            return rows


class SteadyPast:
    """Last season's lists as held now. Requests only ever read what is held."""

    def __init__(
        self,
        kept_dir: Path | None,
        client: Callable[[], SleeperClient | None],
        *,
        between: float = BETWEEN_SECONDS,
    ) -> None:
        self._folder = None if kept_dir is None else kept_dir / FOLDER
        self._client = client
        self._between = between
        self._kept: _Kept | None = None

    def get(self, scoring: str, position: str) -> PastList | None:
        kept = self._kept
        if kept is None:
            return None
        return PastList(kept.season, kept.weeks, kept.lists[scoring][position])

    def load(self) -> None:
        """What a run before this one kept. A broken file is left out, to be read again."""
        if self._folder is None:
            return
        for path in sorted(self._folder.glob("[0-9][0-9][0-9][0-9].json"), reverse=True):
            try:
                self._kept = _unpacked(json.loads(path.read_text(encoding="utf-8")))
                return
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                _log.warning("a kept steady list can't be read: %s", path.name)

    async def _count_season(self, client: SleeperClient, season: int) -> None:
        """Counts the season; raises, keeping what is held, when a week can't be read."""
        store = WeeklyStatsStore(_Paced(client, self._between))  # type: ignore[arg-type]
        await store.read(str(season), UNTIL_WEEK)
        held = store.held(UNTIL_WEEK)

        def stats_of(per_catch: float) -> SeasonStats:
            return form_stats_of(UNTIL_WEEK, held, [], league_scoring(per_catch))

        kept = await asyncio.to_thread(_count, season, stats_of)
        self._kept = kept
        if self._folder is not None:
            try:
                await asyncio.to_thread(_write, self._folder, kept)
            except OSError as exc:
                _log.warning("last season's steady list could not be kept (%s)", type(exc).__name__)

    async def refresh(self) -> bool:
        """Count last season if it isn't held; ``False``: try again later."""
        client = self._client()
        if client is None:
            return False
        try:
            calendar = calendar_of(await client.get_raw_nfl_state())
        except (AdapterError, ValueError) as exc:
            _log.warning("the calendar could not be read (%s)", type(exc).__name__)
            return False
        if calendar is None:
            return False
        for season in finished_seasons(calendar):
            if self._kept is not None and self._kept.season >= season:
                return True
            try:
                await self._count_season(client, season)
                return True
            except (AdapterError, ValueError) as exc:
                _log.warning("season %s could not be counted (%s)", season, type(exc).__name__)
        return False

    async def run(self) -> None:
        await asyncio.to_thread(self.load)
        await asyncio.sleep(FIRST_READ_SECONDS)
        while True:
            try:
                done = await self.refresh()
            except Exception as exc:  # an extra: never let the loop die
                _log.warning("counting last season stopped (%s)", type(exc).__name__)
                done = False
            await asyncio.sleep(CHECK_SECONDS if done else RETRY_SECONDS)
