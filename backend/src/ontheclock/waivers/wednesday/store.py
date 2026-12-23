"""The background job that keeps the Wednesday forecast's inputs, and its reader.

:meth:`WednesdayStore.refresh` runs in the weekly stand-in's thread after that has
fetched the shared files; it blocks. :meth:`WednesdayStore.week` is what a page asks: it
downloads no file, never raises, and answers ``None`` whenever there is no forecast, so
the caller keeps today's numbers. The forecast is made once per week and data copy.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.nflverse.cache import Cache, NflverseError, NotPublishedError
from ontheclock.sessions.kept import KeptCopies
from ontheclock.waivers.live_form import WeeklyStatsStore
from ontheclock.waivers.reports import SeasonReports
from ontheclock.waivers.wednesday import files, panel

log = logging.getLogger(__name__)

WAIT_SECONDS = 10.0
"""The longest a page waits for a forecast; a slower one goes on for the next page."""
READ_SECONDS = 20.0
"""The most a read of Sleeper may take."""
RETRY_SECONDS = 600.0
"""After a week with no forecast, it is not tried again for this long (unless the files
change)."""
ROSTER_COLUMNS = ("game_type", "week", "team", "jersey_number", "sleeper_id", "gsis_id", "status")
"""All a forecast reads of the season's weekly rosters. Every column of every row took
about 100 MB more, too much for the server's 512 MB."""


class WednesdayStore:
    """One server's Wednesday forecast. ``root``: the stand-in's cache directory."""

    def __init__(
        self,
        root: Path,
        client: SleeperClient,
        *,
        weekly: WeeklyStatsStore | None = None,
        cache: Cache | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._root = root
        self._client = client
        self._cache = cache or Cache(root)
        self._kept = KeptCopies(root / "wednesday-preseason")
        self._weekly = weekly or WeeklyStatsStore(client, monotonic=monotonic)
        self._monotonic = monotonic
        self._clock = clock
        self._files = 0
        """Grows with every refresh, so a forecast is made again from new files."""
        self._making: dict[tuple[str, int], asyncio.Task[panel.Forecast | None]] = {}
        self._held: dict[tuple[str, int], tuple[tuple[object, ...], panel.Forecast | None, float]]
        self._held = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def use_weekly(self, weekly: WeeklyStatsStore) -> None:
        """Share the app's store of weekly stats rather than keep a second one."""
        self._weekly = weekly

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        """The server's loop, for the reads of Sleeper the job asks for."""
        self._loop = loop

    # ------------------------------------------------------------ the job

    def refresh(self, season: int) -> bool:
        """Fetch the play by play and keep this refresh's copies (blocks). ``False``:
        something failed, which is logged."""
        ok = True
        steps: tuple[tuple[str, Callable[[int], None]], ...] = (
            ("play by play", self._keep_hurt),
            ("betting lines", self._keep_lines),
            ("ranks", self._keep_ranks),
            ("preseason projections", self._keep_preseason),
        )
        for name, step in steps:
            try:
                step(season)
            except Exception as error:  # one step must not stop the others
                log.warning("wednesday forecast: %s not kept: %r", name, error)
                ok = False
        self._files += 1
        self._warm(season)
        return ok

    def _keep_hurt(self, season: int) -> None:
        try:
            entry = self._cache.fetch("pbp", season, force=True, keep_share=0.9)
        except NotPublishedError:
            return  # before week 1
        path = files.hurt_path(self._root, season)
        if files.read_copy(path).get("sha256") != entry.sha256:
            events = files.hurt_events(self._cache.file_of(entry))
            files.write_copy(path, {"sha256": entry.sha256, "events": events})

    def _keep_lines(self, season: int) -> None:
        files.keep_lines(self._root, season, files.read_schedule(self._cache, season))

    def _keep_ranks(self, season: int) -> None:
        files.keep_ids(self._root, season, self._cache.rows("player_ids"))
        files.keep_ranks(self._root, season, self._cache.rows("expert_ranks"))

    def _keep_preseason(self, season: int) -> None:
        """Sleeper's season projections as they stand before week 1: the test used
        those, and Sleeper rewrites them during the season."""
        schedule = files.read_schedule(self._cache, season)
        if self._loop is None or self._clock().date() >= schedule.first_day[1]:
            return
        read = asyncio.run_coroutine_threadsafe(
            asyncio.wait_for(self._client.get_season_projections(str(season)), READ_SECONDS),
            self._loop,
        )
        rows = read.result(READ_SECONDS + 5)
        if rows:
            self._kept.save_projections(str(season), rows, self._clock())

    def _warm(self, season: int) -> None:
        """Make this week's forecast before a page asks."""
        if self._loop is None:
            return
        try:
            week = files.read_schedule(self._cache, season).week_at(self._clock())
            if 2 <= week <= panel.WEEKS:
                asyncio.run_coroutine_threadsafe(self.week(str(season), week), self._loop)
        except Exception as error:
            log.warning("wednesday forecast: not made ahead: %r", error)

    # ------------------------------------------------------------ reading

    async def week(self, season: str, week: int) -> panel.Forecast | None:
        """Week ``week``'s forecast; ``None`` when there is none (week 1, week 18, the
        last week's games not all in, a file missing or damaged, or not made in time).
        **Ask only on the owner's behalf.**"""
        if not 2 <= week <= panel.WEEKS or not season.isdecimal():
            return None
        key = (season, week)
        task = self._making.get(key)
        if task is None or task.done():
            task = self._making[key] = asyncio.create_task(self._current(season, week))
        try:
            return await asyncio.wait_for(asyncio.shield(task), WAIT_SECONDS)
        except TimeoutError:
            log.warning("wednesday forecast: week %d is still being made", week)
        except Exception:  # an extra input: it must never fail a page
            log.warning("wednesday forecast unavailable", exc_info=True)
        return None

    async def _current(self, season: str, week: int) -> panel.Forecast | None:
        key = (season, week)
        try:
            await asyncio.wait_for(self._weekly.read(season, week), READ_SECONDS)
        except Exception as error:
            log.warning("wednesday forecast: weekly stats not read: %r", error)
            return None
        source = (self._files, self._weekly.generation)
        held = self._held.get(key)
        if (
            held is not None
            and held[0] == source
            and (held[1] is not None or self._monotonic() - held[2] < RETRY_SECONDS)
        ):
            return held[1]
        rows = self._weekly.rows(week)  # taken on the loop: the store may change
        age = self._weekly.age(week - 1)
        made: panel.Forecast | None = None
        try:
            preseason = await self._preseason(season)
            started = time.perf_counter()
            made = await asyncio.to_thread(self._make, int(season), week, rows, preseason, age)
            if made is not None:
                log.info(
                    "wednesday forecast: week %d, %d players in %.1f s",
                    week,
                    len(made.points),
                    time.perf_counter() - started,
                )
        except Exception:
            log.warning("wednesday forecast: week %d not made", week, exc_info=True)
        self._held[key] = (source, made, self._monotonic())
        return made

    async def _preseason(self, season: str) -> Sequence[SleeperStatRow]:
        kept = await asyncio.to_thread(self._kept.load_projections, season)
        if kept is not None:
            return kept[0]
        log.warning("wednesday forecast: no preseason copy, using today's season projections")
        return await asyncio.wait_for(self._client.get_season_projections(season), READ_SECONDS)

    def _make(
        self,
        season: int,
        week: int,
        weekly: Sequence[Sequence[SleeperStatRow]],
        preseason: Sequence[SleeperStatRow],
        age: float = 0.0,
    ) -> panel.Forecast | None:
        """``age``: seconds since last week's stats were read."""
        schedule = files.read_schedule(self._cache, season)
        now = self._clock()
        if week - 1 not in schedule.last_day:
            return None
        # both the clock and the copy of the stats must be past last week's last game
        if (now - schedule.over(week - 1)).total_seconds() < age:
            return None
        injuries, rosters = panel.cut(
            week,
            self._optional("injuries", season),
            self._rosters(season),
        )
        if not any(int(r["week"]) == week - 1 for r in rosters):
            log.warning("wednesday forecast: no rosters for week %d yet", week - 1)
            return None
        if not any(int(r["week"]) == week - 1 for r in injuries):
            log.warning("wednesday forecast: no injury report for week %d", week - 1)
        games = [
            {
                "week": str(g.week),
                "home_team": g.home,
                "away_team": g.away,
                "weekday": "",
            }
            for g in schedule.games
        ]
        reports = SeasonReports.build(injuries, rosters, games)
        if not self._stats_complete(week, weekly, reports):
            return None
        hurt = panel.hurt_players(
            files.read_hurt(self._root, season, week), panel.jerseys_of(rosters)
        )
        return panel.forecast_week(
            season=season,
            week=week,
            weekly=weekly,
            preseason=preseason,
            reports=reports,
            hurt=hurt,
            schedule=schedule.games,
            copies=files.read_lines(self._root, season, week),
            ranks=files.read_ranks(self._root, season, schedule, week),
            made_at=now,
        )

    def _rosters(self, season: int) -> list[dict[str, str]]:
        """Streamed, keeping :data:`ROSTER_COLUMNS` and one copy of each repeated value."""
        return [
            {name: sys.intern(row[name] or "") for name in ROSTER_COLUMNS if name in row}
            for row in self._cache.rows("weekly_rosters", season)
        ]

    def _optional(self, table: str, season: int) -> list[dict[str, str]]:
        try:
            return list(self._cache.rows(table, season))
        except NflverseError as error:
            log.warning("wednesday forecast: going without %s: %s", table, error)
            return []

    def _stats_complete(
        self,
        week: int,
        weekly: Sequence[Sequence[SleeperStatRow]],
        reports: SeasonReports,
    ) -> bool:
        """Whether every team that played last week has a player with points."""
        seen = panel.season_so_far(week, weekly, (), reports).teams_playing[week - 2]
        missing = reports.playing[week - 2] - seen
        if missing:
            log.info(
                "wednesday forecast: week %d stats still lack %d teams", week - 1, len(missing)
            )
        return not missing
