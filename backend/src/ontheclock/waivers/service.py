"""Reads a live Sleeper league and answers this week's waiver advice for one team.

Projections are megabytes and the same for every league, so they are read once per
season and week and kept a while; each answer says when they were read. This week's
(which carry the injury news) are read again after 5 minutes in a news window (the day
before the league's waiver run, game days: :mod:`ontheclock.waivers.news`) and after
30 otherwise, or on a Refresh once they are a minute old. A league itself (settings,
rosters) is read on every ask: claims and drops change it by the minute.
"""

from __future__ import annotations

import asyncio
import logging
import math
import re
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

from ontheclock.adapters.errors import AdapterError, NotFoundError, UnexpectedPayloadError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.projections import (
    SleeperStatRow,
    league_points,
    league_table,
    position_of,
    rookie_season,
)
from ontheclock.adapters.sleeper.seasons import log_guillotine_shape, obj
from ontheclock.adapters.sleeper.team_names import team_names_of
from ontheclock.adapters.sleeper.whole import (
    NotWholeError,
    check_drafted,
    check_season,
    injuries_known,
)
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import ScoringSettings
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.sessions.tasks import looked_at
from ontheclock.shared_read import SharedReads
from ontheclock.waivers.addable import (
    Add,
    add_now_first,
    last_week_adds_matter,
    last_week_moves_matter,
    moves_matter,
    sleeper_addable,
    sleeper_claim_runs,
    sunday_played,
)
from ontheclock.waivers.advice_inputs import AdviceInputs
from ontheclock.waivers.claims import last_results
from ontheclock.waivers.defenders import Defender, defenders_in
from ontheclock.waivers.elimination_sleeper import (
    SleeperElimination,
    elimination_state,
    guillotine_view,
    is_guillotine,
)
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.ir_slots import ir_allowed
from ontheclock.waivers.keeping import ReadChart, keeping, keeps_players, kept_players, read_chart
from ontheclock.waivers.knowledge import Estimate, Knowledge, News
from ontheclock.waivers.last_week import with_last_week
from ontheclock.waivers.live import (
    MAX_SEATS,
    SMALL_MOVES_HELPER,
    LiveAdvice,
    LiveKnowledge,
    LiveOutlook,
    LivePlayer,
    Trending,
    advise,
    live_players,
    trending_adds,
    with_byes,
    with_doubts,
    with_unlisted,
)
from ontheclock.waivers.live_form import (
    LiveForm,
    WeeklyStatsStore,
    form_outlook,
    form_stats_of,
)
from ontheclock.waivers.matchup import EASTERN, GameLines, WeekLines, started_players
from ontheclock.waivers.news import CALM_SECONDS, NewsWindow, news_window, refresh_seconds
from ontheclock.waivers.replay import NOT_ROSTER, ReplayError, lineup_seats
from ontheclock.waivers.roster_size import (
    OverRoster,
    extra_players,
    over_roster,
    pickups_only,
)
from ontheclock.waivers.rules import position_limits
from ontheclock.waivers.season_end import (
    LAST_NFL_WEEK,
    final_week,
    sleeper_over,
    sleeper_season,
)
from ontheclock.waivers.sleeper_average import SleeperAverage
from ontheclock.waivers.small_moves import WednesdayOutlook, Window, week_window
from ontheclock.waivers.stand_in import (
    MIN_PROJECTED,
    Source,
    StandIn,
    Week,
    live_week,
    projected,
)
from ontheclock.waivers.stats import GAMES_PER_SEASON, SeasonStats
from ontheclock.waivers.team_advice import ClaimNews, TeamAdvice
from ontheclock.waivers.use_totals import StatRow
from ontheclock.waivers.wednesday import WednesdayStore

PROJECTIONS_TTL_SECONDS = float(CALM_SECONDS)
"""Next week's and the season's projections: half an hour (no news hangs on them)."""
STALE_FALLBACK_SECONDS = 2 * PROJECTIONS_TTL_SECONDS
"""When a re-read fails, the kept projections are shown instead while younger than
this (an hour); the answer's read time shows their age."""
NOT_WHOLE_FALLBACK_SECONDS = 24 * 3600.0
"""The same when Sleeper answers with something missing: that lasts until somebody mends it,
and the numbers of the same week, with their age, are better than none for a day."""
NOT_WHOLE_RETRY_SECONDS = 60.0
"""How long Sleeper isn't asked again for projections that came back not whole (several
megabytes a time, asked for by every page)."""
REREAD_WAIT_SECONDS = 8.0
"""The longest a page or an alert waits for projections to be read again while the ones it
has can still be shown. The read goes on without it, and the next ask gets what it brings."""
NEWS_GOOD_SECONDS = 600.0
"""The same for who is hurt, which the alerts go by: older than this they wait for the read
(``STALE`` in :mod:`ontheclock.alerts_push.loop`)."""
FORCED_MIN_SECONDS = 60.0
"""A Refresh reads this week's projections again only once they are this old, so a
row of Refresh taps costs Sleeper one big read a minute at most."""
TRENDING_TTL_SECONDS = 15 * 60.0
"""Trending adds move with the news, so they are read again sooner."""
TRENDING_LIMIT = 200
TRENDING_READ_SECONDS = 5.0
"""The longest the advice waits for the trending list: it is extra, never worth
holding an answer up for (the client alone can retry for half a minute)."""
TRENDING_RETRY_SECONDS = 5 * 60.0
"""After a failed read, how long requests go without asking Sleeper again."""
WEEKLY_READ_SECONDS = 8.0
DEFENDER_RETRY_SECONDS = 60.0
"""After a failed read of the defenders, how long until it is tried again: the pages that
ask for them don't each wait for a source that isn't answering."""
"""The longest an answer waits for this season's weekly stats, all weeks together. Weeks
read before the time ran out are kept, so a slow first read finishes over later asks."""
WEEKLY_RETRY_SECONDS = 60.0
"""After a failed weekly read, how long answers go without trying again."""
STATS_KEPT = 4
"""Built season stats kept, one per week and scoring table (building one takes most of a
second late in a season, on a thread that shares the interpreter with live drafts)."""
BUILDS_AT_ONCE = 2
"""Builds of season stats running at a time; the rest wait without holding a thread."""
NFL_STATE_SECONDS = 5 * 60.0
MAX_WEEK = 18
TRANSACTIONS_TTL_SECONDS = 60.0
TRANSACTIONS_KEPT = 32
BEST_BALL_KEPT = 1000
BEST_BALL_READ_SECONDS = 2.0
_log = logging.getLogger(__name__)
_SEASON = re.compile(r"\d{4}")


def _undrafted(league: Mapping[str, Any], rosters: object) -> bool:
    """A league whose draft is still ahead: Sleeper says ``pre_draft`` or ``drafting`` and
    no team has a player. A dynasty league before its rookie draft has players, so it is
    not one (its lineup and waivers are real)."""
    if league.get("status") not in ("pre_draft", "drafting"):
        return False
    return not any(
        _players(roster)
        for roster in (rosters if isinstance(rosters, list) else [])
        if isinstance(roster, dict)
    )


class LeagueNotReadyError(ValueError):
    """The league can't be advised now (not in season, the team not found, ...)."""


SEASON_IS_OVER = "this league's season is over"
NOT_DRAFTED = "this league hasn't drafted yet"
"""What a league that hasn't drafted is told once its season is on (issue #1228). The page
matches none of it: it shows the error as a calm line."""


EARLY_DAYS = 21
"""A drafted league gets week 1's advice from when the first game is this close."""
BEFORE_WEEK_ONE = "Your season starts with week 1."
"""What a drafted league is told before week 1 when the day of the first game is known
(:func:`first_game_words`); else it is told the page's own words. The client matches on
both."""
_SKILL = (Position.QB, Position.RB, Position.WR, Position.TE)


def first_game_words(day: date) -> str:
    """The sentence before week 1, with the day of the first game."""
    return f"{BEFORE_WEEK_ONE} The first game is {day:%A, %B} {day.day}."


def _day(first_game: datetime | date | None) -> date | None:
    """The day of a first game (Eastern, where the game has a time)."""
    return first_game.astimezone(EASTERN).date() if isinstance(first_game, datetime) else first_game


def opener_near(state: Mapping[str, Any], now: datetime) -> bool:
    """Whether Sleeper's state is ``pre`` with its ``season_start_date`` at most
    :data:`EARLY_DAYS` ahead (the week the schedule fallback may call week 1)."""
    said = state.get("season_start_date")
    if state.get("season_type") != "pre" or not isinstance(said, str):
        return False
    try:
        start = date.fromisoformat(said[:10])
    except ValueError:
        return False
    left = datetime.combine(start, datetime.min.time(), tzinfo=EASTERN) - now
    return timedelta(0) <= left <= timedelta(days=EARLY_DAYS)


def _early(state: Mapping[str, Any], season: str, league: Mapping[str, Any] | None) -> bool:
    """A drafted league of the season Sleeper's calendar is about to start (still ``pre``)."""
    return (
        league is not None
        and league.get("status") == "in_season"
        and state.get("season_type") == "pre"
        and str(state.get("season")) == season
    )


def week_to_advise(
    state: Mapping[str, Any],
    season: str,
    week: object,
    before_season: str,
    *,
    league: Mapping[str, Any] | None = None,
    first_game: datetime | date | None = None,
    now: datetime | None = None,
) -> tuple[int | None, str | None]:
    """The week a Sleeper league is advised for, and why there is none. Exactly one of the
    two is ``None``. ``before_season`` is the page's own words for a season that hasn't
    begun. A league whose season Sleeper's state has moved past (the NFL postseason, or a
    later season) is over, which is not the same as one that hasn't started.

    From the regular season on the answer is the state's own week. Before it (state
    ``pre``) a league that has drafted (``league`` is given, its ``status`` is
    ``in_season``) is advised for week 1 once ``first_game`` is at most
    :data:`EARLY_DAYS` away from ``now``; otherwise it gets ``before_season``, followed by
    the day of the first game where that is known (:func:`first_game_words`)."""
    now_season = str(state.get("season"))
    if (now_season == season and state.get("season_type") == "post") or (
        now_season.isdecimal() and season.isdecimal() and int(now_season) > int(season)
    ):
        return None, SEASON_IS_OVER
    if state.get("season_type") != "regular" or not isinstance(week, int):
        if _early(state, season, league):
            day = _day(first_game)
            if first_game is not None and now is not None:
                left = (
                    first_game - now
                    if isinstance(first_game, datetime)
                    else datetime.combine(first_game, datetime.min.time(), tzinfo=EASTERN) - now
                )
                if timedelta(0) <= left <= timedelta(days=EARLY_DAYS):
                    return 1, None
            return None, before_season if day is None else first_game_words(day)
        return None, before_season
    if now_season != season or not 1 <= week <= MAX_WEEK:
        return None, "this league is not playing this season"
    return week, None


def not_in_season(
    state: Mapping[str, Any], season: str, week: object, before_season: str
) -> str | None:
    """Why a Sleeper league has no week to advise now, or ``None`` when it has one (the
    state's own week; :func:`week_to_advise` also knows the days before week 1)."""
    return week_to_advise(state, season, week, before_season)[1]


async def _nothing() -> None:
    return None


def _same_rows(old: list[SleeperStatRow], new: list[SleeperStatRow]) -> bool:
    return old is new or old == new


async def _byes(lines: GameLines | None, season: str) -> Mapping[str, int] | None:
    return None if lines is None or not season.isdecimal() else await lines.byes(int(season))


async def settled(*reads: Awaitable[Any]) -> list[Any]:
    """Run ``reads`` side by side and wait for every one, whatever happens to the others
    (none is left running unobserved). Each answer is its result, or the error it raised
    as a value: pass it to :func:`value` where the sequential code would have awaited it,
    so the same error wins as before when several fail."""
    return list(await asyncio.gather(*reads, return_exceptions=True))


def value(answer: Any) -> Any:
    """A :func:`settled` answer's result, or raise the error it holds."""
    if isinstance(answer, BaseException):
        raise answer
    return answer


@dataclass(frozen=True)
class _Kept:
    rows: list[SleeperStatRow]
    read_at: datetime
    at: float
    same_since: float | None = None
    """When these exact rows were first read (``None``: at ``at``). A re-read that
    returns the same rows keeps the older time, so what is built from the rows isn't
    thrown away."""

    @property
    def stable_at(self) -> float:
        return self.at if self.same_since is None else self.same_since


@dataclass(frozen=True)
class _Numbers:
    """What a page's week is valued from: Sleeper's rows, or a stand-in."""

    this_week: _Kept
    next_week: _Kept | None
    season: _Kept
    stand_in: Week | None = None

    @property
    def source(self) -> Source:
        return "sleeper" if self.stand_in is None else self.stand_in.source

    @property
    def read_at(self) -> datetime | None:
        return self.this_week.read_at if self.stand_in is None else self.stand_in.read_at


def _settings_unless_over(league: Mapping[str, Any], week: int, teams: int) -> dict[str, float]:
    """The league's numeric settings; a Sleeper league (not a guillotine one) past its
    last week gets one plain answer instead (issue #813)."""
    settings = finite_numbers(league.get("settings"))
    if not is_guillotine(league) and (over := sleeper_over(settings, week, teams)):
        raise LeagueNotReadyError(over)
    return settings


OVER_SECONDS = 5.0
"""The longest the Lineup page waits to hear whom to drop."""


def _count_alone(league: Mapping[str, Any], team: Mapping[str, Any]) -> OverRoster | None:
    count = extra_players(league, team)
    return OverRoster(count, pickups_only=pickups_only(league)) if count else None


class WaiverService:
    def __init__(
        self,
        client: SleeperClient,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        in_season_form: bool = True,
        stand_in: StandIn | None = None,
        wednesday: WednesdayStore | None = None,
        lines: GameLines | None = None,
        average: SleeperAverage | None = None,
        dynasty_chart: ReadChart | None = None,
    ) -> None:
        """``lines``: the schedule, for the kickoffs that end a Questionable player's
        doubt where a page passes none. ``average``: ESPN's number, for the pages that
        ask for the average (:meth:`league_players`); ``None``: Sleeper's alone."""
        self._client = client
        self._average = average
        self._dynasty_chart = dynasty_chart
        self._lines = lines
        self._stand_in = stand_in
        self._wednesday = wednesday
        """The Wednesday forecast (#723), for the owner's account only."""
        self._monotonic = monotonic
        self._clock = clock
        self._defenders: dict[tuple[str, int], tuple[float, dict[str, Defender]]] = {}
        self._defenders_failed = float("-inf")
        self._defender_lock = asyncio.Lock()
        self._kept: dict[tuple[str, int], _Kept] = {}
        self._reading = SharedReads[_Kept]()
        self._not_whole: dict[tuple[str, int], tuple[float, str]] = {}
        self._trending: tuple[Trending, float] | None = None
        self._trending_lock = asyncio.Lock()
        self._trending_failed: float | None = None
        self._moves_kept: OrderedDict[tuple[str, int], tuple[list[object], float]] = OrderedDict()
        self._best_ball_kept: OrderedDict[str, bool] = OrderedDict()
        self._league_read: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._weekly = WeeklyStatsStore(client, monotonic=monotonic) if in_season_form else None
        self._weekly_failed: float | None = None
        if wednesday is not None and self._weekly is not None:
            wednesday.use_weekly(self._weekly)
        self._nfl: tuple[tuple[str, int] | None, float] | None = None
        self._stats: OrderedDict[tuple[object, ...], SeasonStats] = OrderedDict()
        self._building: dict[tuple[object, ...], asyncio.Task[SeasonStats]] = {}
        self._builds = asyncio.Semaphore(BUILDS_AT_ONCE)

    @property
    def client(self) -> SleeperClient:
        return self._client

    async def nfl_week(self) -> tuple[str, int] | None:
        """The NFL's season and week in the regular season, else ``None``; kept a few
        minutes."""
        kept = self._nfl
        if kept is not None and self._monotonic() - kept[1] < NFL_STATE_SECONDS:
            return kept[0]
        state = obj(await self._client.get_raw_nfl_state())
        week = state.get("week")
        found = None
        if state.get("season_type") == "regular" and isinstance(week, int):
            found = (str(state.get("season")), week)
        self._nfl = (found, self._monotonic())
        return found

    async def week_for(
        self,
        state: Mapping[str, Any],
        league: Mapping[str, Any],
        rosters: object,
        before_season: str,
        *,
        lines: GameLines | None = None,
    ) -> int:
        """The week to advise ``league`` for (:func:`week_to_advise`), or raise
        :class:`LeagueNotReadyError` with why not. Before the regular season a drafted
        league is advised for week 1 when the first game is near *and* Sleeper's week 1
        projections hold points for at least half of the league's rostered quarterbacks,
        backs, receivers and tight ends; otherwise it is told what it was told before."""
        check_season(league)
        season = str(league.get("season") or "")
        week = state.get("week")
        early = _early(state, season, league) and state.get("season_type") != "regular"
        first = await self._first_game(state, lines) if early else None
        now = self._clock()
        found, why = week_to_advise(
            state, season, week, before_season, league=league, first_game=first, now=now
        )
        if found is None:
            raise LeagueNotReadyError(why or before_season)
        check_drafted(league, rosters)
        if _undrafted(league, rosters):
            raise LeagueNotReadyError(NOT_DRAFTED)
        if early and not await self._week_one_usable(season, rosters):
            day = _day(first)
            raise LeagueNotReadyError(before_season if day is None else first_game_words(day))
        return found

    async def _first_game(
        self, state: Mapping[str, Any], lines: GameLines | None
    ) -> datetime | date | None:
        """The first game of week 1: from the schedule, else the day in Sleeper's state."""
        lines = lines if lines is not None else self._lines
        season = str(state.get("season"))
        if lines is not None and season.isdecimal():
            try:
                week_one = await lines.week(int(season), 1)
            except Exception:  # an extra: the state's date will do
                week_one = None
            if week_one is not None and week_one.games:
                return min(g.kickoff for g in week_one.games.values())
        said = state.get("season_start_date")
        if isinstance(said, str):
            try:
                return date.fromisoformat(said[:10])
            except ValueError:
                return None
        return None

    async def _week_one_usable(self, season: str, rosters: object) -> bool:
        """Whether week 1's projections (and week 2's, which the page reads with them) can
        be read and give points to at least half of the rostered QB, RB, WR and TE. A
        missing number is never a zero in a move."""
        try:
            first, second, whole = await asyncio.gather(
                self._rows(season, 1), self._rows(season, 2), self._rows(season, 0)
            )
        except AdapterError:
            return False
        kinds: dict[str, Position | None] = {}
        for row in (*whole.rows, *first.rows):
            if (kind := position_of(row)) is not None:
                kinds[row.player_id] = kind
        with_points = {r.player_id for r in first.rows if (r.stats.get("pts_std") or 0.0) > 0.0}
        rostered = {
            p
            for r in (rosters if isinstance(rosters, list) else [])
            if isinstance(r, dict)
            for p in _players(r)
            if kinds.get(p) in _SKILL
        }
        del second
        return bool(rostered) and 2 * len(rostered & with_points) >= len(rostered)

    async def warm(self) -> None:
        """Read what the first page after a start would read, once: this and next week's
        projections, the season's, this season's weekly stats, the schedule and ESPN's
        week, through the stores the pages use. Only in the regular season. Never raises:
        a read that fails here fails again, with its own handling, when a page asks."""
        try:
            now = await self.nfl_week()
            if now is None:
                return
            season, week = now
            reads: list[Awaitable[Any]] = [self._rows(season, 0), self._rows(season, week)]
            if week < MAX_WEEK:
                reads.append(self._rows(season, week + 1))
            if self._weekly is not None:
                reads.append(asyncio.wait_for(self._weekly.read(season, week), WEEKLY_READ_SECONDS))
            if self._lines is not None and season.isdecimal():
                reads.append(self._lines.week(int(season), week))
            if self._average is not None:
                reads.append(self._average.warm(season, week))
            await settled(*reads)
        except Exception as exc:  # a warm-up is an extra
            _log.info("warm-up stopped (%s)", type(exc).__name__)

    async def week_rows(
        self, season: str, week: int, *, max_age: float
    ) -> tuple[list[SleeperStatRow], datetime]:
        """Week ``week``'s projection rows and when they were read, from the kept copy
        while younger than ``max_age`` seconds. For alerts and for an ESPN league's injury
        news, so rows that no longer say who is hurt are :class:`NotWholeError`."""
        kept = await self._rows(season, week, max_age=max_age, good_for=NEWS_GOOD_SECONDS)
        if not injuries_known(kept.rows, self._clock().date()):
            raise NotWholeError("nobody has an injury status")
        return kept.rows, kept.read_at

    async def league_players(
        self,
        league: Mapping[str, Any],
        season: str,
        week: int,
        rosters: object = (),
        *,
        lines: GameLines | None = None,
        owner: bool = False,
        doubt: bool = True,
        average: bool = False,
    ) -> tuple[dict[str, LivePlayer], datetime | None, LiveOutlook, dict[str, Position], Source]:
        """Everyone this week's projections list, in the league's scoring, when the
        projections were read (the kept copies, as for advice), and what each player is
        expected to score. ``rosters``: the league's, as Sleeper sends them; a rostered
        player the week leaves out (a bye) is filled in as for advice, so every tab
        shows and values him. Then the positions of the others it leaves out, and
        where this week's numbers came from. ``owner``: the person asking is the
        server's owner, who may be given the stand-in. ``doubt``: mark Questionable
        players down (:meth:`_doubted`); off for an ESPN league's trade ideas, where
        ESPN's own read carries the doubt. ``average``: this week's number is the average
        of Sleeper's and ESPN's where both have one (:mod:`.sleeper_average`), before the
        Questionable mark-down; the Lineup tab and the kickoff alert ask for it, and only
        when the average is switched on. A stand-in forecast is left as it is."""
        # Inactives are out 90 minutes before kickoff: the Lineup tab can't wait long.
        kickoffs = await self._week_times(lines or self._lines, int(season), week)
        max_age = refresh_seconds(news_window(self._clock(), kickoffs=kickoffs))
        numbers = await self._numbers(season, week, owner=owner, max_age=max_age)
        season_rows = numbers.season
        scoring = finite_numbers(league.get("scoring_settings"))
        table = league_scoring(
            scoring.get("rec", 0.0), scoring.get("bonus_rec_te", 0.0), table=scoring
        )
        players = await self._players_of(numbers, season, week, table)
        if average and self._average is not None and numbers.stand_in is None:
            players = await self._average.apply(
                players, numbers.this_week.rows, season, week, table
            )
        if doubt:
            players = await self._doubted(players, numbers, season, week, lines)
        rostered = [
            p
            for r in (rosters if isinstance(rosters, list) else [])
            if isinstance(r, dict)
            for p in _players(r)
        ]
        unlisted = live_players(season_rows.rows, None, season_rows.rows, table)
        byes = await _byes(lines, season)
        players = with_byes(with_unlisted(players, unlisted, rostered), byes)
        outlook = await self._outlook(season, week, players, numbers, table)
        unseated = {
            p: pl.position
            for p, pl in unlisted.items()
            if p not in players and pl.position is not None
        }
        return players, numbers.read_at, outlook, unseated, numbers.source

    async def shown_numbers(
        self,
        league_id: str,
        season: int | None,
        week: int,
        *,
        lines: GameLines | None = None,
        owner: bool = False,
    ) -> dict[str, LivePlayer]:
        """The players whose number this week the Lineup tab shows as the average, as it
        shows them, for pages that print it beside advice made from Sleeper's alone
        (issue #1470). For display only. Empty when the average is off or ESPN's week
        isn't already held. Never raises."""
        average = self._average
        if average is None or season is None or not average.held(str(season), week):
            return {}
        try:
            league = await self._last_read(league_id)
            numbers = await self._numbers(str(season), week, owner=owner)
            if numbers.stand_in is not None:
                return {}
            scoring = finite_numbers(league.get("scoring_settings"))
            table = league_scoring(
                scoring.get("rec", 0.0), scoring.get("bonus_rec_te", 0.0), table=scoring
            )
            # Off the event loop: every player's numbers, again.
            players = await asyncio.to_thread(
                live_players,
                numbers.this_week.rows,
                None if numbers.next_week is None else numbers.next_week.rows,
                numbers.season.rows,
                table,
            )
            players = await average.apply(
                players, numbers.this_week.rows, str(season), week, table, held_only=True
            )
            players = await self._doubted(players, numbers, str(season), week, lines)
        except (AdapterError, ValueError) as exc:  # an extra: Sleeper's number stays
            _log.warning("the averaged numbers can't be shown (%s)", type(exc).__name__)
            return {}
        return {key: player for key, player in players.items() if player.averaged}

    def _remember_league(self, league_id: str, league: dict[str, Any]) -> dict[str, Any]:
        self._league_read[league_id] = league
        self._league_read.move_to_end(league_id)
        while len(self._league_read) > BEST_BALL_KEPT:
            self._league_read.popitem(last=False)
        return league

    async def _last_read(self, league_id: str) -> dict[str, Any]:
        """The league as :meth:`advice` last read it, for what is added to its answer
        without asking Sleeper again; read now when it never was."""
        kept = self._league_read.get(league_id)
        return obj(await self._client.get_raw(f"/league/{league_id}")) if kept is None else kept

    async def season_rows(self, season: str, *, owner: bool = False) -> list[SleeperStatRow]:
        """The season projections (the copy kept for advice). ``owner``: as for
        :meth:`league_players`, an older or saved copy will do when they can't be read."""
        try:
            return (await self._rows(season, 0)).rows
        except AdapterError:
            stand_in = self._stand_in if owner else None
            if stand_in is None or stand_in.mode == "sleeper":
                raise
            held = await self._held_season(stand_in, season)
            if held is None:
                raise
            return held.rows

    async def _held_season(self, stand_in: StandIn, season: str) -> _Kept | None:
        """The season projections however old: from memory, else the copy on disk."""
        held = self._kept.get((season, 0))
        if held is not None:
            return held
        saved = await stand_in.kept_season_rows(season)
        return None if saved is None else _Kept(saved, self._clock(), self._monotonic())

    def kept_defenders(self, season: str, week: int) -> Mapping[str, Defender]:
        """The last good copy of :meth:`defenders`, however long a new read takes; empty
        when there is none or it is too old to stand in."""
        kept = self._defenders.get((season, week))
        if kept is None or self._monotonic() - kept[0] >= STALE_FALLBACK_SECONDS:
            return {}
        return kept[1]

    async def defenders(self, season: str, week: int) -> Mapping[str, Defender]:
        """This week's defensive players by id, one copy for everybody, read again as often
        as the projections are. Empty when it can't be read: the pages are then as they
        are without it."""
        # A week Sleeper has none for is not a failed read: it starts no rest for others.
        if not season.isdecimal() or not 1 <= week <= 18:
            return {}
        async with self._defender_lock:
            kept = self._defenders.get((season, week))
            kickoffs = await self._week_times(self._lines, int(season), week)
            max_age = refresh_seconds(news_window(self._clock(), kickoffs=kickoffs))
            if kept is not None and self._monotonic() - kept[0] < max_age:
                return kept[1]
            if self._monotonic() - self._defenders_failed < DEFENDER_RETRY_SECONDS:
                return {} if kept is None else kept[1]
            try:
                rows = await asyncio.wait_for(
                    self._client.get_week_defenders(season, week), WEEKLY_READ_SECONDS
                )
            except (AdapterError, ValueError, TimeoutError) as exc:
                _log.warning("the defenders can't be read (%s)", type(exc).__name__)
                self._defenders_failed = self._monotonic()
                if kept is not None and self._monotonic() - kept[0] < STALE_FALLBACK_SECONDS:
                    return kept[1]
                return {}
            found = defenders_in(rows, await _byes(self._lines, season))
            self._defenders[(season, week)] = (self._monotonic(), found)
            return found

    async def _week_times(
        self, lines: GameLines | None, season: int, week: int
    ) -> list[datetime] | None:
        """The week's kickoffs, or ``None`` when there is no schedule."""
        games = None if lines is None else await lines.week(season, week)
        return None if games is None else [g.kickoff for g in games.games.values()]

    async def _news_window(
        self, settings: Mapping[str, Any], lines: GameLines | None, season: int, week: int
    ) -> NewsWindow | None:
        """The league's news window now; a game day needs a kickoff of this week near."""
        run_day = settings.get("waiver_day_of_week")
        return news_window(
            self._clock(),
            kickoffs=await self._week_times(lines, season, week),
            run_day=None if run_day is None else int(run_day),
            daily=bool(settings.get("daily_waivers")),
        )

    async def advice(
        self,
        league_id: str,
        username: str,
        *,
        refresh: bool = False,
        lines: GameLines | None = None,
        owner: bool = False,
        leave_out: frozenset[Position] = frozenset(),
    ) -> LiveAdvice:
        """``owner``: as for :meth:`league_players`. ``refresh``: the person asked for the
        newest news (Refresh), so this week's projections are read again if a minute old.
        ``leave_out``: positions nobody is added from (:func:`~ontheclock.waivers.live.advise`)."""
        read = await self.advice_inputs(
            league_id, username, refresh=refresh, lines=lines, owner=owner, leave_out=leave_out
        )
        return await self._advised(league_id, read)

    async def advice_and_roster_size(
        self,
        league_id: str,
        username: str,
        *,
        refresh: bool = False,
        lines: GameLines | None = None,
        owner: bool = False,
        leave_out: frozenset[Position] = frozenset(),
        names: bool = True,
        seen: Callable[[AdviceInputs], None] | None = None,
    ) -> tuple[LiveAdvice, OverRoster | None]:
        """:meth:`advice`, and what to do first when the team holds too many players.
        ``names``: also work out whom to drop. ``seen``: handed what the advice was made
        from."""
        read = await self.advice_inputs(
            league_id, username, refresh=refresh, lines=lines, owner=owner, leave_out=leave_out
        )
        if seen is not None:
            seen(read)
        advice = await self._advised(league_id, read)
        return advice, await self._over(read, owner=owner, names=names)

    async def team_advice(
        self,
        league_id: str,
        username: str,
        *,
        refresh: bool = False,
        lines: GameLines | None = None,
        owner: bool = False,
    ) -> TeamAdvice:
        """:meth:`advice`, and what the page says about the team beside it."""
        read = await self.advice_inputs(
            league_id, username, refresh=refresh, lines=lines, owner=owner
        )
        advice = await self._advised(league_id, read)
        news = await self._claim_news(league_id, read, lines)
        over = await self._over(read, owner=owner, names=True)
        roster = read.team.get("roster_id")
        return TeamAdvice(advice, news, over, roster if type(roster) is int else None)

    async def _over(self, read: AdviceInputs, *, owner: bool, names: bool) -> OverRoster | None:
        gone = read.chop is not None and read.team.get("roster_id") in read.chop.gone
        if gone or not extra_players(read.league, read.team):
            return None
        if not names:
            return _count_alone(read.league, read.team)
        return await self._drops(read, owner=owner)

    async def _claim_news(
        self, league_id: str, read: AdviceInputs, lines: GameLines | None
    ) -> ClaimNews | None:
        """What became of the team's claims in the last run (issue #1715), from the
        transactions the advice has just read: it asks Sleeper for none itself. The team
        names, needed for a lost claim only, are kept a day by the client."""
        roster, week = read.team.get("roster_id"), read.inputs["week"]
        if lines is None or type(roster) is not int:
            return None
        # Sleeper files Wednesday's run under the week that has just ended.
        kept = [self._moves_kept.get((league_id, n)) for n in (week - 1, week)]
        moves = [move for found in kept if found is not None for move in found[0]]
        now = lines.now()
        found = last_results(moves, roster, _players(read.team), now)
        if found is None:
            return None
        until = found.until(await self._week_times(lines, read.inputs["season"], week) or ())
        if now >= until:
            return None
        lost = any(c.winner is not None for c in found.claims)
        names = team_names_of(await self._league_users(league_id), read.rosters) if lost else {}
        return ClaimNews(found, until, names, {**read.inputs["unlisted"], **read.inputs["players"]})

    async def over_roster(
        self,
        league_id: str,
        username: str,
        league: Mapping[str, Any],
        team: Mapping[str, Any],
        *,
        owner: bool = False,
        names: bool = True,
    ) -> OverRoster | None:
        """For pages that don't work out waiver advice; reads nothing more unless the
        team is over. The count alone when the rest can't be worked out in
        :data:`OVER_SECONDS`, or without ``names``."""
        alone = _count_alone(league, team)
        if alone is None or not names:
            return alone
        try:
            async with asyncio.timeout(OVER_SECONDS):
                read = await self.advice_inputs(league_id, username, owner=owner)
                return await self._over_roster(read, owner=owner)
        except Exception as exc:  # the page it rides on must still come
            _log.warning("who to drop wasn't worked out (%s)", type(exc).__name__)
            return alone

    async def _drops(self, read: AdviceInputs, *, owner: bool) -> OverRoster | None:
        """:meth:`_over_roster`, or the count alone: the page it rides on must still come."""
        try:
            return await self._over_roster(read, owner=owner)
        except Exception as exc:
            _log.warning("who to drop wasn't worked out (%s)", type(exc).__name__)
            return _count_alone(read.league, read.team)

    async def _over_roster(self, read: AdviceInputs, *, owner: bool) -> OverRoster | None:
        inputs = read.inputs
        season, week = inputs["season"], inputs["week"]
        numbers = await self._numbers(str(season), week, owner=owner, max_age=read.fresh)
        rookies = {r.player_id for r in numbers.season.rows if rookie_season(r) == season}
        chart = None
        if read.keeps:
            chart = await read_chart(self._dynasty_chart, lineup_seats(inputs["roster_positions"]))
        return await asyncio.to_thread(
            over_roster,
            inputs,
            league=read.league,
            team=read.team,
            stash=inputs["stash"],
            open_ir=inputs["open_ir"],
            rookies=rookies,
            values=None if chart is None else {p.player_id: p.value for p in chart.players},
            keeps=read.keeps,
            kept=inputs["keep"],
            # Leagues close the taxi squad on a day of their own, mostly before week 1. What
            # Sleeper's ``taxi_deadline`` numbers mean isn't documented (in 539 leagues of
            # 2025: 4 in 483, 0 in 55, 1 in one), so none is offered once the season is on.
            taxi_open=read.before_week_1,
        )

    async def _advised(self, league_id: str, read: AdviceInputs) -> LiveAdvice:
        # Off the event loop: the lineup search takes a fair part of a second in big leagues.
        plain = await asyncio.to_thread(advise, **read.inputs)
        advice: LiveAdvice = with_last_week(plain, read.inputs)
        if read.chop is not None:
            advice = await self._chopped(
                advice, read.chop, league_id, read.league, read.rosters, read.team
            )
        if read.keeps:
            advice = keeping(advice)
        return replace(
            advice,
            claim_place=_claim_place(read.league, read.team),
            news_window=None if read.window is None else read.window.value,
            refresh_seconds=read.fresh,
            weekly_source=read.source,
            small_moves=read.helper is not None,
            wednesday_forecast=read.forecast is not None,
        )

    async def advice_inputs(
        self,
        league_id: str,
        username: str,
        *,
        refresh: bool = False,
        lines: GameLines | None = None,
        owner: bool = False,
        leave_out: frozenset[Position] = frozenset(),
    ) -> AdviceInputs:
        """Everything :meth:`advice` reads, as the arguments of
        :func:`~ontheclock.waivers.live.advise` with the league as read."""
        # Side by side; their errors are raised in the order the reads used to run.
        client = self._client
        league_r, rosters_r, state_r, user_r, trending_r = await settled(
            client.get_raw(f"/league/{league_id}"),
            client.get_raw(f"/league/{league_id}/rosters"),
            client.get_raw_nfl_state(),
            client.get_user(username),
            self._trending_adds(),
        )
        league, rosters, state = (
            self._remember_league(league_id, obj(value(league_r))),
            value(rosters_r),
            obj(value(state_r)),
        )
        season, week = str(league.get("season") or ""), state.get("week")
        week = await self.week_for(
            state, league, rosters, "waiver advice is for the regular season", lines=lines
        )
        if not _SEASON.fullmatch(season):
            raise UnexpectedPayloadError(f"not a season: {season!r}")
        if not isinstance(rosters, list):
            raise UnexpectedPayloadError("rosters are not a list")
        settings = _settings_unless_over(league, week, len(rosters))
        user = value(user_r)
        team = _team_of(rosters, user.user_id)
        lineup = _lineup(league)
        window = await self._news_window(settings, lines, int(season), week)
        fresh = refresh_seconds(window)
        numbers = await self._numbers(
            season,
            week,
            owner=owner,
            max_age=fresh,
            min_age=FORCED_MIN_SECONDS if refresh else None,
        )
        season_rows = numbers.season
        scoring = finite_numbers(league.get("scoring_settings"))
        table = league_scoring(
            scoring.get("rec", 0.0), scoring.get("bonus_rec_te", 0.0), table=scoring
        )
        byes = await _byes(lines, season)
        players = with_byes(
            await self._doubted(
                await self._players_of(numbers, season, week, table), numbers, season, week, lines
            ),
            byes,
        )
        rostered = frozenset(p for r in rosters if isinstance(r, dict) for p in _players(r))
        # Who must leave IR or may go there goes by this week's list alone.
        returning, stash, open_ir = _injured_reserve(team, settings, players)
        # Filled in before the outlook is built, which reads ``players`` too.
        unlisted = with_byes(live_players(season_rows.rows, None, season_rows.rows, table), byes)
        players = with_unlisted(players, unlisted, [*_active(team), *returning])
        outlook = await self._outlook(season, week, players, numbers, table)
        budget_left = budget_left_of(settings, obj(team.get("settings")))
        roster = _active(team)
        started, locked = await self._kickoffs(lines, int(season), week, players, team, lineup)
        # Off the event loop: the lineup search takes a fair part of a second in big leagues.
        regular, _, playoffs = season_weeks(settings, len(rosters))
        last_week, season_end = last_regular_week(settings), final_week(regular, playoffs)
        chop: SleeperElimination | None = None
        if is_guillotine(league):
            log_guillotine_shape(league, rosters)
            chop = elimination_state(league, rosters, week=week)
        if chop is not None:
            # No playoffs: moves count weeks to the last one the league scores, and a
            # chopped team's players are free even where Sleeper still lists them.
            last_week = season_end = chop.final_week
            rostered = frozenset(p for t in chop.alive for p in t.players)
            mine = next((t for t in chop.alive if t.roster_id == team.get("roster_id")), None)
            budget_left = None if mine is None else mine.budget_left
        helper, forecast = await self._small_moves(
            season, week, players, outlook, numbers, table, lines, asked=owner and chop is None
        )
        addable, sunday, played_sunday = await self._addable(
            lines, league_id, int(season), week, players, rostered, rosters, settings
        )
        bench_locked = _bench_locked(settings, roster, started, locked)
        keep = await self._kept_for_later(settings, len(rosters), lineup)
        inputs: dict[str, Any] = dict(
            week=week,
            roster_positions=lineup,
            roster=roster,
            rostered=rostered,
            players=players,
            budget_left=budget_left,
            budget_total=_budget_total(settings),
            projections_at=numbers.read_at,
            trending=value(trending_r),
            last_week=last_week,
            season=int(season),
            unlisted=unlisted,
            knowledge=outlook if forecast is None else forecast,
            lineup=outlook,
            helper=helper,
            season_end=season_end,
            position_limits=position_limits(settings),
            returning=returning,
            stash=stash,
            open_ir=open_ir,
            started=started,
            locked=locked,
            bench_locked=bench_locked,
            keep=keep or frozenset(),
            min_bid=_min_bid(settings),
            addable=addable,
            add_now_first=sunday,
            claims_after=played_sunday,
            leave_out=leave_out,
            set_lineup=frozenset(str(p) for p in _list(team.get("starters")) if str(p) != "0")
            or None,
        )
        return AdviceInputs(
            inputs, chop, league, rosters, team, window, fresh, numbers.source, helper, forecast,
            keeps=keep is not None, before_week_1=state.get("season_type") == "pre",
        )  # fmt: skip

    async def _kept_for_later(
        self, settings: Mapping[str, float], teams: int, lineup: Sequence[str]
    ) -> frozenset[str] | None:
        """The players worth keeping in a league that keeps its players, else ``None``."""
        if not keeps_players(settings):
            return None
        seats = lineup_seats(lineup)
        return await kept_players(self._dynasty_chart, settings, teams=teams, seats=seats)

    async def _chopped(
        self,
        advice: LiveAdvice,
        chop: SleeperElimination,
        league_id: str,
        league: Mapping[str, Any],
        rosters: Sequence[Any],
        team: Mapping[str, Any],
    ) -> LiveAdvice:
        """The guillotine card's facts, and no advice to a team that is out or once
        the season is decided."""
        users = await self._league_users(league_id)
        my_team = team.get("roster_id")
        view = guillotine_view(
            chop, league, rosters, users, my_team if isinstance(my_team, int) else 0
        )
        advice = replace(advice, guillotine=view)
        if not view.over and my_team not in chop.gone:
            return advice
        return replace(
            advice,
            starters=(),
            roster=(),
            moves=(),
            alerts=(),
            ir_returns=(),
            trending=(),
            trending_at=None,
            budget_left=None,
            stream_pool=None,
        )

    async def is_best_ball(self, league_id: str) -> bool:
        """Whether a Sleeper league is best ball (its lineup sets itself). Kept per league
        (it doesn't change in a season); a slow or failed read is not kept."""
        kept = self._best_ball_kept.get(league_id)
        if kept is not None:
            return kept
        try:
            async with asyncio.timeout(BEST_BALL_READ_SECONDS):
                league = obj(await self._client.get_raw(f"/league/{league_id}"))
        except Exception:  # the flag only trims wording; the answer stands
            return False
        found = bool(finite_numbers(league.get("settings")).get("best_ball"))
        self._best_ball_kept[league_id] = found
        while len(self._best_ball_kept) > BEST_BALL_KEPT:
            self._best_ball_kept.popitem(last=False)
        return found

    async def adds_off(self, league_id: str) -> bool:
        """Whether the league's commissioner has pickups switched off now (it can change any
        day, so it is read each time)."""
        try:
            league = obj(await self._client.get_raw(f"/league/{league_id}"))
        except Exception:  # the flag only trims wording; the answer stands
            return False
        return finite_numbers(league.get("settings")).get("disable_adds") == 1

    async def league_users(self, league_id: str) -> object:
        """:meth:`_league_users`, for the team pictures."""
        return await self._league_users(league_id)

    async def _league_users(self, league_id: str) -> object:
        """The league's members (the client keeps them a day); ``None`` when unreadable:
        only the team names come from it, never worth failing the page for."""
        try:
            return await self._client.get_raw(f"/league/{league_id}/users")
        except AdapterError:
            return None

    async def _small_moves(
        self,
        season: str,
        week: int,
        players: Mapping[str, LivePlayer],
        today: LiveOutlook,
        numbers: _Numbers,
        scoring: ScoringSettings,
        lines: GameLines | None,
        *,
        asked: bool,
    ) -> tuple[Helper | None, WednesdayOutlook | None]:
        """The helper with the lower floor (``None``: the usual one) and the outlook
        with the Wednesday forecast (``None``: today's numbers). The floor, and the
        forecast, only where they were tested: Sleeper's own numbers with this season's
        games. ``asked``: the owner asks, about a league that isn't a guillotine."""
        if (
            not asked
            or numbers.stand_in is not None
            or not isinstance(today, LiveForm)
            or lines is None
        ):
            return None, None
        when = week_window(await lines.week(int(season), week), lines.now())
        if when is Window.GAMES_ON:
            return SMALL_MOVES_HELPER, None
        if when is not Window.BEFORE_KICKOFF:
            return None, None
        forecast = await self._forecast(season, week, players, today, numbers, scoring)
        return (None if forecast is None else SMALL_MOVES_HELPER), forecast

    async def _forecast(
        self,
        season: str,
        week: int,
        players: Mapping[str, LivePlayer],
        today: LiveForm,
        numbers: _Numbers,
        scoring: ScoringSettings,
    ) -> WednesdayOutlook | None:
        """``today``'s outlook with the Wednesday forecast; ``None``: there is none."""
        if self._wednesday is None:
            return None
        made = await self._wednesday.week(season, week)
        if made is None:
            return None
        ppr = await self._played(season, week, numbers.season, league_scoring(1.0))
        if ppr is None:
            return None
        outlook = WednesdayOutlook(
            today,
            week,
            players,
            made,
            today.knowledge,
            Knowledge(ppr, News.RESULTS, estimate=Estimate.FORM),
        )
        if not outlook.used:
            return None
        if outlook.ruled_out:
            _log.info(
                "waivers: %d players with a forecast are ruled out today (%d used)",
                len(outlook.ruled_out),
                len(outlook.used),
            )
        return outlook

    async def season_history(self, season: str, week: int) -> Knowledge | None:
        """This season's games before ``week``, to tell who has missed how many
        (ESPN leagues). ``None``: switched off or can't be read. Never raises."""
        if self._weekly is None:
            return None
        failed = self._weekly_failed
        if failed is not None and self._monotonic() - failed < WEEKLY_RETRY_SECONDS:
            return None
        try:
            season_rows = await self._rows(season, 0)
            await asyncio.wait_for(self._weekly.read(season, week), WEEKLY_READ_SECONDS)
            stats = await self._season_stats(
                self._weekly, season, week, season_rows, ScoringSettings()
            )
        except Exception:  # an extra input: it must never fail the page
            _log.warning("weekly stats unavailable for ESPN reserve odds", exc_info=True)
            self._weekly_failed = self._monotonic()
            return None
        self._weekly_failed = None
        return Knowledge(stats, News.RESULTS, estimate=Estimate.FORM)

    async def _outlook(
        self,
        season: str,
        week: int,
        players: Mapping[str, LivePlayer],
        numbers: _Numbers,
        scoring: ScoringSettings,
    ) -> LiveOutlook:
        """This week from Sleeper's projection, later weeks from this season's games
        (:mod:`ontheclock.waivers.live_form`). Switched off, or when the weekly stats
        can't be read in time, :class:`~ontheclock.waivers.live.LiveKnowledge`."""
        stats = await self._played(season, week, numbers.season, scoring)
        if stats is None:
            return LiveKnowledge(week, players)
        stand_in = numbers.stand_in
        rows = numbers.this_week.rows if stand_in is None else stand_in.playing_rows()
        form = form_outlook(week, stats, players, rows, sleeper_weight=1.0)
        return form if stand_in is None else replace(form, mix_this_week=False)

    async def season_stats(
        self, season: str, week: int, scoring: ScoringSettings
    ) -> SeasonStats | None:
        """The season before ``week`` in ``scoring``, for a league read elsewhere (ESPN);
        ``None`` where the Sleeper pages would fall back to season projections. The
        caller checks that ``week`` of ``season`` is not ahead of the NFL's."""
        if self._weekly is None:
            return None
        season_rows = await self._rows(season, 0)
        return await self._played(season, week, season_rows, scoring)

    async def played_rows(
        self, season: str, week: int
    ) -> tuple[Callable[[], list[list[SleeperStatRow]]], int] | None:
        """What gives the rows of weeks 1 to ``week - 1``, and a number that grows when any
        of them is read again; ``None`` when the server keeps no weekly stats. The rows
        take a while to unpack: call it on a thread, and only when the number is new."""
        if self._weekly is None:
            return None
        await asyncio.wait_for(self._weekly.read(season, week), WEEKLY_READ_SECONDS)
        return self._weekly.unpacking(week), self._weekly.generation

    def week_stats(self, season: str, week: int, player_id: str) -> dict[int, dict[str, float]]:
        """One player's stats in each week before ``week``, as :meth:`season_stats` just
        read them; nothing when they are not held."""
        return {} if self._weekly is None else self._weekly.stats_of(season, week, player_id)

    def held_rows(self, season: str, week: int) -> Sequence[Sequence[StatRow]]:
        """Everyone's rows of each week before ``week``, as :meth:`season_stats` just
        read them; nothing when they are not held."""
        return () if self._weekly is None else self._weekly.held_of(season, week)

    async def _played(
        self, season: str, week: int, season_rows: _Kept, scoring: ScoringSettings
    ) -> SeasonStats | None:
        if self._weekly is None:
            return None
        failed = self._weekly_failed
        if failed is not None and self._monotonic() - failed < WEEKLY_RETRY_SECONDS:
            return None
        try:
            await asyncio.wait_for(self._weekly.read(season, week), WEEKLY_READ_SECONDS)
            stats = await self._season_stats(self._weekly, season, week, season_rows, scoring)
        except Exception:  # an extra input: it must never fail the page
            _log.warning("weekly stats unavailable, using season projections", exc_info=True)
            self._weekly_failed = self._monotonic()
            return None
        self._weekly_failed = None
        return stats

    async def _numbers(
        self,
        season: str,
        week: int,
        *,
        owner: bool,
        max_age: float = PROJECTIONS_TTL_SECONDS,
        min_age: float | None = None,
    ) -> _Numbers:
        """Sleeper's rows. For the owner, the stand-in when this week's can't be read or
        hold almost nobody (or the server is set to always use it)."""
        stand_in = self._stand_in if owner else None
        if stand_in is not None and stand_in.mode == "sleeper":
            stand_in = None
        if stand_in is not None and stand_in.mode == "own":
            if numbers := await self._stood_in(stand_in, season, week):
                return numbers
            stand_in = None
        # This week, next week and the season side by side. This week's failure alone
        # decides the stand-in; the others' errors come after it, in the old order.
        this_r, next_r, season_r = await settled(
            self._rows(season, week, max_age=max_age, min_age=min_age),
            self._rows(season, week + 1) if week < MAX_WEEK else _nothing(),
            self._rows(season, 0),
        )
        if isinstance(this_r, AdapterError):
            if stand_in is not None and (numbers := await self._stood_in(stand_in, season, week)):
                return numbers
            raise this_r
        this_week = value(this_r)
        if (
            stand_in is not None
            and projected(this_week.rows) < MIN_PROJECTED
            and (numbers := await self._stood_in(stand_in, season, week))
        ):
            return numbers
        next_week = value(next_r)
        return _Numbers(this_week, next_week, value(season_r))

    async def _stood_in(self, stand_in: StandIn, season: str, week: int) -> _Numbers | None:
        """``None`` when the stand-in can't be had: no season projections anywhere, or
        no player list."""
        try:
            season_rows = await self._rows(season, 0)
        except AdapterError:
            held = await self._held_season(stand_in, season)
            if held is None:
                return None
            season_rows = held
        made = await stand_in.week(season, week)
        if made is None:
            return None
        nothing = _Kept([], self._clock(), self._monotonic())
        return _Numbers(nothing, None, season_rows, made)

    async def _players_of(
        self, numbers: _Numbers, season: str, week: int, scoring: ScoringSettings
    ) -> dict[str, LivePlayer]:
        stand_in = numbers.stand_in
        if stand_in is None:
            return live_players(
                numbers.this_week.rows,
                None if numbers.next_week is None else numbers.next_week.rows,
                numbers.season.rows,
                scoring,
            )
        ppr = league_scoring(1.0)
        form = await self._form(season, week, numbers.season, scoring)
        form_ppr = await self._form(season, week, numbers.season, ppr)
        return await asyncio.to_thread(
            live_week, stand_in, numbers.season.rows, league_table(scoring), form, form_ppr
        )

    async def _doubted(
        self,
        players: dict[str, LivePlayer],
        numbers: _Numbers,
        season: str,
        week: int,
        lines: GameLines | None,
    ) -> dict[str, LivePlayer]:
        """Questionable players marked down until the inactive list is out: Sleeper's
        number is a healthy player's (issue #739). The stand-in's own forecast already
        uses the injury report, so it is left as it is."""
        if numbers.stand_in is not None or all(
            p.status != "questionable" for p in players.values()
        ):
            return players
        lines = lines or self._lines
        games = None
        if lines is not None and season.isdecimal():
            games = await lines.week(int(season), week)
        return with_doubts(players, games, numbers.read_at)

    async def _form(
        self, season: str, week: int, season_rows: _Kept, scoring: ScoringSettings
    ) -> Callable[[str], float]:
        """``FORM`` points per game by player; the season projection per game when this
        season's weekly stats can't be read."""
        if self._weekly is not None:
            try:
                await asyncio.wait_for(self._weekly.read(season, week), WEEKLY_READ_SECONDS)
                stats = await self._season_stats(self._weekly, season, week, season_rows, scoring)
                knowledge = Knowledge(stats, News.RESULTS, estimate=Estimate.FORM)
                return lambda player: knowledge.per_game(player, week)
            except Exception:  # as in _outlook: an extra input
                _log.warning("weekly stats unavailable for the stand-in", exc_info=True)
        table = league_table(scoring)
        per_game = {
            r.player_id: points / GAMES_PER_SEASON
            for r in season_rows.rows
            if (points := league_points(r, table)) is not None
        }
        return lambda player: per_game.get(player, 0.0)

    async def _season_stats(
        self,
        weekly: WeeklyStatsStore,
        season: str,
        week: int,
        season_rows: _Kept,
        scoring: ScoringSettings,
    ) -> SeasonStats:
        """:func:`~ontheclock.waivers.live_form.form_stats`, kept until a week or the
        season projections are read again."""
        source = (weekly.generation, season_rows.stable_at)
        key = (season, week, scoring.model_dump_json(), *source)
        if (stats := self._stats.get(key)) is not None:
            self._stats.move_to_end(key)
            return stats
        for old in [k for k in self._stats if k[-2:] != source]:
            del self._stats[old]
        task = self._building.get(key)
        if task is None:
            held = weekly.held(week)  # taken on the loop: the store may change under a thread
            task = asyncio.create_task(
                self._build_stats(key, week, held, season_rows.rows, scoring), name="season-stats"
            )
            self._building[key] = task
            task.add_done_callback(lambda _: self._building.pop(key, None))
            task.add_done_callback(looked_at)
        return await asyncio.shield(task)  # one build for everyone who asks meanwhile

    async def _build_stats(
        self,
        key: tuple[object, ...],
        week: int,
        held: tuple[tuple[Any, ...], ...],
        rows: list[SleeperStatRow],
        scoring: ScoringSettings,
    ) -> SeasonStats:
        async with self._builds:
            # Unpacked in the thread too: live drafts wait on the loop.
            stats = await asyncio.to_thread(form_stats_of, week, held, rows, scoring)
        self._stats[key] = stats
        while len(self._stats) > STATS_KEPT:
            self._stats.popitem(last=False)
        return stats

    async def _kickoffs(
        self,
        lines: GameLines | None,
        season: int,
        week: int,
        players: Mapping[str, LivePlayer],
        team: Mapping[str, Any],
        lineup: Sequence[str],
    ) -> tuple[frozenset[str], dict[str, RosterSlot] | None]:
        """Who can score nothing more this week, and which of the team's starters are
        among them (by slot; ``None`` when Sleeper sends no starters). The team's own
        bench counts only when its starters are known."""
        if lines is None:
            return frozenset(), None
        games = await lines.week(season, week)
        started = started_players(games, {p: x.team for p, x in players.items()}, lines.now())
        if not started:
            return started, None
        starters = _list(team.get("starters"))
        if not starters:
            return started - frozenset(_players(team)), None
        slots = [p for p in lineup if p not in NOT_ROSTER and p != RosterSlot.BENCH.value]
        locked = {
            str(pid): RosterSlot(slot)
            for slot, pid in zip(slots, starters, strict=False)
            if str(pid) in started
        }
        return started, locked

    async def _addable(
        self,
        lines: GameLines | None,
        league_id: str,
        season: int,
        week: int,
        players: Mapping[str, LivePlayer],
        rostered: frozenset[str],
        rosters: Sequence[Any],
        settings: Mapping[str, float],
    ) -> tuple[dict[str, Add], bool, bool]:
        """Who of the free players can be added now, and whether those come first (a
        Sunday before the games). Never raises for an unreadable extra."""
        if lines is None:
            return {}, False, False
        this = await lines.week(season, week)
        last = await lines.week(season, week - 1) if week > 1 else None
        weeks: list[WeekLines] | None = None
        if this is not None and (last is not None or week == 1):
            weeks = [w for w in (last, this) if w is not None]
        now = lines.now()
        transactions = await self._recent_moves(league_id, week, settings, weeks, this, now)
        free = [p for p in players if p not in rostered]
        teams = {p: players[p].team for p in free}
        states = sleeper_addable(free, teams, settings, transactions, weeks, now)
        # A chopped team's players still listed on it can't be added by anyone.
        listed = {p for r in rosters if isinstance(r, dict) for p in _players(r)}
        states.update({p: Add.UNKNOWN for p in states.keys() & listed})
        return states, add_now_first(now, this), sunday_played(now, this)

    async def _recent_moves(
        self,
        league_id: str,
        week: int,
        settings: Mapping[str, float],
        weeks: Sequence[WeekLines] | None,
        this: WeekLines | None,
        now: datetime,
    ) -> list[object] | None:
        """This week's transactions, and last week's where they can still change who is on
        waivers (each week is a call); ``None``: one couldn't be read."""
        if not moves_matter(settings, weeks):
            return []
        if week > 1 and last_week_moves_matter(settings, this, now):
            last, found = await asyncio.gather(
                self._transactions(league_id, week - 1), self._transactions(league_id, week)
            )
            return None if last is None or found is None else [*last, *found]
        found = await self._transactions(league_id, week)
        if found is None or week == 1 or not last_week_adds_matter(settings, this, found, now):
            return found
        last = await self._transactions(league_id, week - 1)
        return None if last is None else [*last, *found]

    async def claim_runs(
        self, league_id: str, advice: LiveAdvice, lines: GameLines
    ) -> dict[str, datetime]:
        """When a claim for each player ``advice`` suggests runs, where that is sure
        (:func:`~ontheclock.waivers.addable.sleeper_claim_runs`). It only adds a time to
        the page, so an unreadable extra leaves it out."""
        pool = advice.stream_pool
        named = [m.add for m in advice.moves] + ([] if pool is None else list(pool.free))
        teams = {p.player_id: p.team for p in named if advice.addable.get(p.player_id) == Add.CLAIM}
        if advice.season is None:
            return {}
        return await self.claim_runs_of(league_id, teams, advice.season, advice.week, lines)

    async def claim_runs_of(
        self,
        league_id: str,
        teams: Mapping[str, str | None],
        season: int,
        week: int,
        lines: GameLines,
    ) -> dict[str, datetime]:
        """The same for ``teams`` (player id -> NFL team) of players who must be claimed."""
        if not teams:
            return {}
        numbers = range(max(1, week - 1), week + 1)
        games = [await lines.week(season, n) for n in numbers]
        try:
            league = await self._last_read(league_id)
            moves = [await self._transactions(league_id, n) for n in numbers]
        except AdapterError:
            return {}
        settings = finite_numbers(league.get("settings"))
        weeks = [w for w in games if w is not None]
        if len(weeks) < len(games) or any(m is None for m in moves):
            return {}
        transactions = [move for found in moves if found is not None for move in found]
        return sleeper_claim_runs(teams, settings, transactions, weeks, lines.now())

    async def waiting_runs(
        self, league_id: str, read: AdviceInputs, players: Collection[str], lines: GameLines
    ) -> dict[str, datetime]:
        """:meth:`claim_runs` for any of ``players``, from what ``read`` was made with (the
        same kept transactions, so Sleeper isn't asked again)."""
        season, week = read.inputs["season"], read.inputs["week"]
        this = await lines.week(season, week)
        last = await lines.week(season, week - 1) if week > 1 else None
        if this is None or (week > 1 and last is None):
            return {}
        weeks = [w for w in (last, this) if w is not None]
        settings = finite_numbers(read.league.get("settings"))
        now = lines.now()
        moves = await self._recent_moves(league_id, week, settings, weeks, this, now)
        if moves is None:
            return {}
        known: Mapping[str, LivePlayer] = read.inputs["players"]
        teams = {p: known[p].team for p in players if p in known}
        return sleeper_claim_runs(teams, settings, moves, weeks, now)

    async def _transactions(self, league_id: str, week: int) -> list[object] | None:
        key = (league_id, week)
        kept = self._moves_kept.get(key)
        if kept is not None and self._monotonic() - kept[1] < TRANSACTIONS_TTL_SECONDS:
            return kept[0]
        try:
            found = await self._client.get_raw(f"/league/{league_id}/transactions/{week}")
        except AdapterError:
            return None
        if not isinstance(found, list):
            return None
        self._moves_kept[key] = (found, self._monotonic())
        self._moves_kept.move_to_end(key)
        while len(self._moves_kept) > TRANSACTIONS_KEPT:
            self._moves_kept.popitem(last=False)
        return found

    async def _rows(
        self,
        season: str,
        week: int,
        *,
        max_age: float = PROJECTIONS_TTL_SECONDS,
        min_age: float | None = None,
        good_for: float = STALE_FALLBACK_SECONDS,
    ) -> _Kept:
        """Week ``week``'s projections (0: the season's), kept up to ``max_age``
        seconds; with ``min_age``, read again once that old (a Refresh). ``good_for``: how
        old the kept ones may be to be given when a new read is slow."""
        key = (season, week)
        kept = self._kept.get(key)
        age = math.inf if kept is None else self._monotonic() - kept.at
        if kept is not None and age < max_age and (min_age is None or age < min_age):
            return kept
        read = self._reading.get(f"{season}/{week}", lambda: self._read_rows(key))
        if kept is None or age >= good_for:
            return await read
        try:
            return await asyncio.wait_for(read, REREAD_WAIT_SECONDS)
        except TimeoutError:
            return kept

    async def _read_rows(self, key: tuple[str, int]) -> _Kept:
        """One read for :meth:`_rows`, for everyone who asks meanwhile."""
        kept = self._kept.get(key)
        try:
            rows = await self._projections(key)
        except NotWholeError:
            if kept is not None and self._monotonic() - kept.at < NOT_WHOLE_FALLBACK_SECONDS:
                return kept
            raise
        except AdapterError:
            # A failed re-read shows the copy kept (its read time says how old it
            # is) rather than failing the advice, while it isn't too old.
            if kept is not None and self._monotonic() - kept.at < STALE_FALLBACK_SECONDS:
                return kept
            raise
        now_at = self._monotonic()
        if kept is not None and await asyncio.to_thread(_same_rows, kept.rows, rows):
            # Same rows again: keep the old list (and what was built from it), but
            # say they were read just now.
            kept = _Kept(kept.rows, self._clock(), now_at, kept.stable_at)
        else:
            kept = _Kept(rows, self._clock(), now_at)
        self._kept[key] = kept
        return kept

    async def _projections(self, key: tuple[str, int]) -> list[SleeperStatRow]:
        """One read for :meth:`_rows`; soon after one that wasn't whole, that error again."""
        season, week = key
        failed = self._not_whole.get(key)
        if failed is not None and self._monotonic() - failed[0] < NOT_WHOLE_RETRY_SECONDS:
            raise NotWholeError(failed[1])
        try:
            rows = await (
                self._client.get_season_projections(season)
                if week == 0
                else self._client.get_week_projections(season, week)
            )
        except NotWholeError as exc:
            self._not_whole[key] = (self._monotonic(), str(exc))
            raise
        self._not_whole.pop(key, None)
        return rows

    def standing_in(self, season: str, week: int) -> timedelta | None:
        """How old the projections kept for ``week`` are while they stand in for ones that
        came back not whole; ``None`` when they don't."""
        kept = self._kept.get((season, week))
        if kept is None or (season, week) not in self._not_whole:
            return None
        return timedelta(seconds=self._monotonic() - kept.at)

    def injuries_known(self, season: str, week: int) -> bool:
        """Whether the projections kept for ``week`` say who is hurt (nothing read: yes)."""
        kept = self._kept.get((season, week))
        return kept is None or injuries_known(kept.rows, self._clock().date())

    def news_at(self, player_id: str) -> datetime | None:
        """When Sleeper's news about a player last changed, by the weekly projections held
        now (read again every few minutes around the news); ``None`` when they don't say."""
        newest = 0
        for (_, week), kept in self._kept.items():
            if week == 0:
                continue  # the season's projections: read once a day
            for row in kept.rows:
                if row.player_id == player_id and row.player is not None:
                    newest = max(newest, row.player.news_updated or 0)
                    break
        try:
            return datetime.fromtimestamp(newest / 1000, UTC) if newest > 0 else None
        except (OverflowError, OSError, ValueError):
            return None

    async def directory(self, season: str, week: int | None) -> dict[str, LivePlayer]:
        """Every player the season's projections list, with week ``week``'s club and injury
        where that week lists him. For pages with no league: scored in full PPR."""
        table = league_scoring(1.0)
        whole = await self._rows(season, 0)
        players = live_players(whole.rows, None, whole.rows, table)
        if week is not None:
            this = await self._rows(season, week)
            players.update(live_players(this.rows, None, whole.rows, table))
        return players

    async def added_today(self, player_id: str) -> int | None:
        """How many times a player was added across Sleeper in the last day, when he is
        among the most added (the list the Waivers page already keeps); else ``None``."""
        trending = await self._trending_adds()
        count = None if trending is None else trending.adds.get(player_id)
        return count if count is not None and count > 0 else None

    async def _trending_adds(self) -> Trending | None:
        """The players most added across Sleeper in the last day, kept for a while.
        A failed or slow read shows the last list (or none) rather than failing or
        holding up the advice, and Sleeper isn't asked again for a few minutes."""
        async with self._trending_lock:
            if self._trending is not None:
                kept, at = self._trending
                if self._monotonic() - at < TRENDING_TTL_SECONDS:
                    return kept
            last = None if self._trending is None else self._trending[0]
            failed = self._trending_failed
            if failed is not None and self._monotonic() - failed < TRENDING_RETRY_SECONDS:
                return last
            try:
                raw = await asyncio.wait_for(
                    self._client.get_raw_trending("add", limit=TRENDING_LIMIT),
                    TRENDING_READ_SECONDS,
                )
            except (AdapterError, TimeoutError):
                self._trending_failed = self._monotonic()
                return last
            self._trending_failed = None
            kept = Trending(trending_adds(raw), self._clock())
            self._trending = (kept, self._monotonic())
            return kept


def _players(roster: Mapping[str, Any], key: str = "players") -> list[str]:
    players = roster.get(key)
    return (
        [str(p) for p in players if isinstance(p, str | int)] if isinstance(players, list) else []
    )


def _active(roster: Mapping[str, Any]) -> list[str]:
    """The team's players outside IR and taxi slots: those still count as rostered
    (never free) but are neither in the lineup nor offered as a drop."""
    away = set(_players(roster, "reserve")) | set(_players(roster, "taxi"))
    return [p for p in _players(roster) if p not in away]


def _bench_locked(
    settings: Mapping[str, float],
    roster: Sequence[str],
    started: frozenset[str],
    locked: Mapping[str, RosterSlot] | None,
) -> frozenset[str]:
    """The bench players Sleeper won't let the team drop: with ``bench_lock`` on, anyone
    whose game has started (a locked starter is kept by ``locked``)."""
    if settings.get("bench_lock") != 1:
        return frozenset()
    return (started & frozenset(roster)) - frozenset(locked or {})


def _injured_reserve(
    team: Mapping[str, Any], settings: Mapping[str, float], players: Mapping[str, LivePlayer]
) -> tuple[list[str], list[str], int]:
    """``(who must leave IR, who may go there, empty slots)``. A player this week's
    projections don't list has no known status, so he is in neither list."""

    def allowed(player_id: str) -> bool | None:
        player = players.get(player_id)
        return None if player is None else ir_allowed(player.injury, settings)

    reserve = _players(team, "reserve")
    returning = [p for p in reserve if allowed(p) is False]
    stash = [p for p in _active(team) if allowed(p) is True]
    return returning, stash, max(0, int(settings.get("reserve_slots", 0)) - len(reserve))


def _lineup(league: Mapping[str, Any]) -> list[str]:
    """The league's ``roster_positions``; a lineup the helper can't seat (no starting
    slot, or a slot it doesn't know) is :class:`UnexpectedPayloadError`."""
    lineup = [p for p in _list(league.get("roster_positions")) if isinstance(p, str)]
    try:
        seats = lineup_seats(lineup)
    except ReplayError as exc:
        raise UnexpectedPayloadError(f"league lineup: {exc}") from None
    if len(seats) > MAX_SEATS:
        raise UnexpectedPayloadError(f"league lineup: more than {MAX_SEATS} starting seats")
    return lineup


def _list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _team_of(rosters: Sequence[Any], user_id: str) -> Mapping[str, Any]:
    for roster in rosters:
        if not isinstance(roster, dict):
            continue
        owners = [roster.get("owner_id"), *_list(roster.get("co_owners"))]
        if user_id in [str(o) for o in owners if o is not None]:
            return roster
    raise NotFoundError("that user has no team in this league")


def season_weeks(settings: Mapping[str, float], teams: int) -> tuple[int, int, int]:
    """:func:`~ontheclock.waivers.season_end.sleeper_season`, knowing that Sleeper's
    ``playoff_week_start`` 0 is a league without playoffs: every NFL week counts."""
    if settings.get("playoff_week_start") == 0:
        _, playoff_teams, _ = sleeper_season(settings, teams)
        return LAST_NFL_WEEK, playoff_teams, 0
    return sleeper_season(settings, teams)


def last_regular_week(settings: Mapping[str, float]) -> int | None:
    """The league's last regular-season week: ``playoff_week_start`` less one (as the
    backtest's replay reads it), the last NFL week for 0 (no playoffs); ``None`` when
    missing or not a week."""
    start = settings.get("playoff_week_start")
    if start == 0:
        return LAST_NFL_WEEK
    if start is None or start != int(start) or not 2 <= start <= MAX_WEEK + 1:
        return None
    return int(start) - 1


def _claim_place(league: Mapping[str, Any], team: Mapping[str, Any]) -> int | None:
    """Your place in the claim order where claims go by order, not by bids."""
    if obj(league.get("settings")).get("waiver_type") not in (0, 1):
        return None
    place = obj(team.get("settings")).get("waiver_position")
    return place if isinstance(place, int) and place > 0 else None


def _budget_total(settings: Mapping[str, float]) -> int | None:
    """The league's full FAAB budget; ``None`` in a waiver-order league."""
    if settings.get("waiver_type") != 2:
        return None
    return int(settings.get("waiver_budget", 0))


def _min_bid(settings: Mapping[str, float]) -> int:
    """``waiver_bid_min``, the smallest bid a FAAB league takes; 0 without one."""
    least = settings.get("waiver_bid_min", 0)
    if settings.get("waiver_type") != 2 or least != int(least) or least < 0:
        return 0
    return int(least)


def budget_left_of(settings: Mapping[str, float], team: Mapping[str, Any]) -> int | None:
    """A team's FAAB money now; ``None`` in a league without bids."""
    budget = _budget_total(settings)
    if budget is None:
        return None
    used = team.get("waiver_budget_used")
    return max(0, budget - (used if isinstance(used, int) else 0))
