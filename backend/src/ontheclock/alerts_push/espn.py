"""An ESPN league for an alert (docs/ALERTS.md).

The server can't read a private ESPN league by itself and keeps no ESPN sign-in, so this
is **the last read the extension sent** (a visit, or the extension reading the league in
the background), worked out as the Lineup tab does it, with Sleeper's newer injury news
and numbers. Every alert says how old that read is, and without a read from this NFL week
the person is told the lineup wasn't checked. The Sunday waiver alert names what the
Waivers tab answers from that read, or nobody when it is more than a day old.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Collection
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from ontheclock.alerts_push.followed import Pool
from ontheclock.alerts_push.store import League
from ontheclock.alerts_push.words import AGE_LINE
from ontheclock.api.waivers import WaiverAdvice
from ontheclock.lineups.league import LineupWeek
from ontheclock.practice.espn import KeptLeague
from ontheclock.waivers.addable import espn_claim_runs
from ontheclock.waivers.elimination import league_inputs
from ontheclock.waivers.espn import EspnWaiverSnapshot, season_ended
from ontheclock.waivers.espn_news import News
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.matchup import GameLines, Slate

from .evening import OPEN_ESPN as EVENING_OPEN_ESPN
from .evening import espn_run, is_due
from .loop import (
    MAX_AGE_SECONDS,
    READ_SECONDS,
    STALE,
    EveningLook,
    PoolReader,
    Read,
    WaiverRead,
    clock_text,
    in_zone,
)

log = logging.getLogger(__name__)

FRESH_ENOUGH = timedelta(minutes=15)
"""A read this new needs no newer injury news to count as checked."""
TOO_OLD_FOR_WAIVERS = timedelta(hours=24)
"""Free players change too fast for an older read to name anyone."""
OPEN_ESPN = "Open your league on ESPN to see Sunday's waiver moves."

NAME_SECONDS = 5.0
"""The longest wait for a league's name: the check before kickoff goes on without it."""

KeptReader = Callable[[int, str], Awaitable[Kept | None]]
"""``(account, league id)``: the league as last read, restored after a restart."""
PageReader = Callable[[int], Awaitable[list[tuple[KeptLeague, float]]]]
"""``account``: the ESPN league pages kept for practice drafts, each with its age."""
NewsReader = Callable[[int, int, float], Awaitable[News | None]]
"""``(season, week, max age in seconds)``: Sleeper's injury news."""
WeekOf = Callable[
    [EspnWaiverSnapshot, datetime, News | None], Awaitable[tuple[LineupWeek, datetime | None]]
]
"""``(snapshot, read at, news)``: the week the Lineup tab works from, and when the injury
news in it was read."""
EndedReader = Callable[[int, str], Awaitable[int]]
"""``(account, league id)``: the last week (season * 100 + week) of a league whose finished
season is still kept, else 0."""
Labeler = Callable[[int, str, LineupWeek], Awaitable[LineupWeek]]
"""``(account, league id, week)``: the week, with what a playoff week is called."""


TabReader = Callable[[int, str], Awaitable[tuple[WaiverAdvice, Kept] | None]]
"""``(account, league id)``: what the Waivers tab answers now, and the read it is from."""


def read_note(read_at: datetime, zone: str) -> str:
    """ "From ESPN, Sat 9:10 PM.", in the person's time zone when known."""
    local, label = in_zone(read_at, zone)
    return f"{AGE_LINE}{local:%a} {clock_text(local)}{label}."


class EspnReader:
    def __init__(
        self,
        kept: KeptReader,
        news: NewsReader,
        week_of: WeekOf,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        label: Labeler | None = None,
        pages: PageReader | None = None,
        ended: EndedReader | None = None,
    ) -> None:
        self._pages = pages
        self._ended = ended
        self._label = label
        self._kept = kept
        self._news = news
        self._week_of = week_of
        self._clock = clock

    async def __call__(self, account: int, league: League, slate: Slate) -> Read:
        try:
            async with asyncio.timeout(READ_SECONDS):
                return await self._read(account, league, slate)
        except Exception as exc:
            log.warning("phone alerts: an ESPN league wasn't read (%s)", type(exc).__name__)
            return Read(failed=True)

    async def _read(self, account: int, league: League, slate: Slate) -> Read:
        kept = await self._kept(account, league.league_id)
        if kept is None or not kept.upload:
            # The read expires after 7 days; a finished season's history is kept for longer.
            ended = 0 if self._ended is None else await self._ended(account, league.league_id)
            if ended // 100 == slate.season and ended < slate.season * 100 + slate.week:
                return Read(last_week=ended)
            return Read(missing=True, unopened=True)
        last_week = self._last_week(kept)
        now_week = slate.season * 100 + max(slate.week, kept.period)
        if last_week and kept.season == slate.season and now_week > last_week:
            # The league's last period is behind this NFL week, whichever week it was read
            # in (the background reader stops by itself once the league is over): there
            # is nothing to alert about, and no "couldn't check".
            return Read(last_week=last_week)
        if (kept.season, kept.period) != (slate.season, slate.week):
            return Read(missing=True, unopened=self._drafted(kept), last_week=last_week)
        snapshot = EspnWaiverSnapshot.model_validate_json(kept.sent())
        news = await self._news(snapshot.season, snapshot.period, MAX_AGE_SECONDS)
        if news is not None and news.moved_on:
            return Read(missing=True, unopened=snapshot.drafted is not False)
        week, injuries_at = await self._week_of(snapshot, kept.read_at, news)
        now = self._clock()
        current = injuries_at is not None and now - injuries_at <= STALE
        if not current and now - kept.read_at > FRESH_ENOUGH:
            # Neither the read nor the injury news is current: nothing was checked.
            return Read(failed=True)
        if week.mine.starters is None and not week.out:
            # Without the set lineup there is nothing to compare: not "all fine".
            return Read(missing=True, outdated=True)
        if self._label is not None:
            week = await self._label(account, league.league_id, week)
        name = await self._name(account, kept)
        if name:
            week = replace(week, league_name=name)
        note = read_note(kept.read_at, league.zone)
        return Read(week, note=note, read_at=kept.read_at, last_week=last_week)

    async def _name(self, account: int, kept: Kept) -> str:
        """The league's own name: from this read, else from the page kept for practice
        drafts; ``""`` when neither has one (the person's team names it then)."""
        if kept.shape is not None and kept.shape.name:
            return kept.shape.name
        if self._pages is None:
            return ""
        try:
            async with asyncio.timeout(NAME_SECONDS):
                pages = await self._pages(account)
        except Exception as exc:  # a name is never worth the check
            log.warning("phone alerts: an ESPN league's name wasn't read (%s)", type(exc).__name__)
            return ""
        named = (p.league.settings.name for p, _ in pages if p.league_id == kept.league_id)
        return next(named, None) or ""

    @staticmethod
    def _drafted(kept: Kept) -> bool:
        """Whether the league has drafted, as far as the kept read says; one that can't
        be parsed counts as drafted."""
        try:
            return EspnWaiverSnapshot.model_validate_json(kept.sent()).drafted is not False
        except Exception:
            return True

    @staticmethod
    def _last_week(kept: Kept) -> int:
        """The league's last week (season * 100 + week) as the kept read says it, else 0."""
        try:
            sent = EspnWaiverSnapshot.model_validate_json(kept.sent())
        except Exception:
            return 0
        final = sent.final_scoring_period
        return 0 if final is None else sent.season * 100 + final


class EspnWaiverReader:
    def __init__(
        self,
        tab: TabReader,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        lines: GameLines | None = None,
    ):
        """``lines``: the schedule, for who has whom (``None``: followed players aren't
        spoken of)."""
        self._tab = tab
        self._clock = clock
        self._lines = lines

    def _pool(self, kept: Kept, snapshot: EspnWaiverSnapshot | None) -> PoolReader | None:
        """Who has whom in the read, worked out as the Waivers tab does it."""
        lines = self._lines
        if lines is None or snapshot is None:
            return None

        async def pool(players: Collection[str]) -> Pool:
            games = await lines.week(kept.season, kept.period)
            inputs, _, _ = league_inputs(snapshot, kept.read_at, games, self._clock())
            taken = frozenset(str(p) for team in snapshot.teams for p in team.players)
            stamps = {str(p.id): (p.status, p.waiver_process_date) for p in snapshot.players}
            return Pool(taken, inputs["addable"], espn_claim_runs(stamps, self._clock()))

        return pool

    async def __call__(self, account: int, league: League, slate: Slate) -> WaiverRead:
        try:
            async with asyncio.timeout(READ_SECONDS):
                found = await self._tab(account, league.league_id)
        except Exception as exc:
            name = type(exc).__name__
            log.warning("phone alerts: an ESPN league's waivers weren't read (%s)", name)
            return WaiverRead(failed=True)
        if found is None:
            return WaiverRead(say=OPEN_ESPN)
        advice, kept = found
        snapshot = kept.snapshot
        if snapshot is None and kept.upload:
            snapshot = EspnWaiverSnapshot.model_validate_json(kept.sent())
        if snapshot is not None and season_ended(snapshot, slate.week):
            return WaiverRead()
        now = self._clock()
        this_week = (kept.season, kept.period) == (slate.season, slate.week)
        if not this_week or now - kept.read_at > TOO_OLD_FOR_WAIVERS:
            return WaiverRead(say=OPEN_ESPN)
        checked = advice.injuries_at
        if (checked is None or now - checked > STALE) and now - kept.read_at > FRESH_ENOUGH:
            return WaiverRead(failed=True)
        note = read_note(kept.read_at, league.zone)
        return WaiverRead(advice, note=note, pool=self._pool(kept, snapshot))

    async def evening(
        self, account: int, league: League, slate: Slate, now: datetime
    ) -> EveningLook:
        """For the alert the evening before the league's main run. ESPN's settings aren't
        read: the run is the ``waiverProcessDate`` most free players on waivers share in
        the last read. Without a usable read, one line on Tuesday says to open the league.
        The week just being finished counts (Monday evening, slate already on next week)."""
        try:
            async with asyncio.timeout(READ_SECONDS):
                found = await self._tab(account, league.league_id)
        except Exception as exc:
            name = type(exc).__name__
            log.warning("phone alerts: an ESPN league's waivers weren't read (%s)", name)
            return EveningLook(failed=True)
        say = EveningLook(read=WaiverRead(say=EVENING_OPEN_ESPN))
        if found is None:
            return say
        advice, kept = found
        snapshot = kept.snapshot
        if snapshot is None and kept.upload:
            snapshot = EspnWaiverSnapshot.model_validate_json(kept.sent())
        if snapshot is not None and season_ended(snapshot, slate.week):
            return EveningLook()  # a league that has ended has nothing to alert about
        recent = (kept.season, kept.period) in {
            (slate.season, slate.week),
            (slate.season, slate.week - 1),
        }
        if not recent or now - kept.read_at > TOO_OLD_FOR_WAIVERS or snapshot is None:
            return say
        rostered = {p for team in snapshot.teams for p in team.players}
        free = [p for p in snapshot.players if p.id not in rostered]
        run = espn_run(
            (p.waiver_process_date for p in free if p.status == "WAIVERS"), now, len(free)
        )
        if run is None or not is_due(now, run):
            return EveningLook(run)
        checked = advice.injuries_at
        if (checked is None or now - checked > STALE) and now - kept.read_at > FRESH_ENOUGH:
            return EveningLook(run, read=WaiverRead(failed=True))
        note = read_note(kept.read_at, league.zone)
        read = WaiverRead(advice, note=note, pool=self._pool(kept, snapshot))
        return EveningLook(run, read=read)
