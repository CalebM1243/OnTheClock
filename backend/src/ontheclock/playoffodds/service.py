"""Playoff odds for a live Sleeper league: read the league, then run the weekly odds."""

from __future__ import annotations

import asyncio
import logging
import math
import re
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.no_bracket import BracketNotSharedError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.seasons import obj, to_league_season
from ontheclock.adapters.sleeper.team_names import read_team_names, rosters_by_owner
from ontheclock.adapters.sleeper.weeks import (
    NO_MATCHUPS,
    in_week_order,
    read_week,
    with_set_scores,
    without_matchups,
)
from ontheclock.playoffodds.convert import NotASeasonError, games_of
from ontheclock.playoffodds.lineup_basis import TeamLine, fill_all, lineup_forecast
from ontheclock.playoffodds.title import BASIS_LINEUP, BracketReport, bracket_report, parse_bracket
from ontheclock.playoffodds.weekly import (
    GameChance,
    SeasonGames,
    TeamOdds,
    chances_ahead,
    odds_after,
    swing_weeks,
)
from ontheclock.shared_read import SharedReads

MAX_WEEK = 18
BRACKET_SECONDS = 15.0
LINEUP_SECONDS = 25.0
KEEP_SECONDS = 600.0
PLAYOFF_KEEP_SECONDS = 120.0
"""While the playoffs run, injuries and lineups move the title chance: read them again
after this long."""
MAX_KEPT = 50
MAX_USERS = 1000
log = logging.getLogger(__name__)
LineRead = Callable[[str], Awaitable[tuple[int, Mapping[int, TeamLine], str | None]]]
"""League id -> the NFL week, each team's roster read for it (the Lineup tab's way, games
already played included) and a note when the scores or the schedule could not be read."""
_SEASON = re.compile(r"\d{4}")


NO_PLAYOFFS = "This league has no playoffs, so there are no playoff odds."
"""What a league with playoffs switched off (``playoff_week_start`` or ``playoff_teams`` 0)
is told. The start of the sentence is also in ``clients/src/league/season-over.ts``."""


NO_MATCHUPS_NO_ODDS = f"{NO_MATCHUPS}, so there are no playoff odds."


class OddsNotReadyError(ValueError):
    """The league has no played regular-season week, or no playoffs to reach."""


@dataclass(frozen=True)
class TeamCurve:
    team: int
    playoffs: tuple[float, ...]
    title: tuple[float, ...]
    places: tuple[float, ...] = ()
    """Share for each regular-season finishing place, first place first, as of the latest
    week only."""


@dataclass(frozen=True)
class OddsReport:
    weeks: tuple[int, ...]
    """League week numbers the odds are for (the odds after that week was played)."""
    teams: tuple[TeamCurve, ...]
    playoff_teams: int
    regular_weeks: int
    in_season: bool
    swings: tuple[tuple[int, int, float], ...]
    """``(team, week, change)``: the biggest one-week moves of any team's playoff odds."""
    read_at: datetime
    team_names: Mapping[int, str] = field(default_factory=dict)
    """Team number -> the name its manager gave it; teams without one show as "Team N"."""
    bracket: BracketReport | None = None
    """Once the playoffs have started: who is still in and each team's chance at the title."""
    ahead: tuple[GameChance, ...] = ()
    """The regular-season games still to play (empty once the regular season is over), with
    ``week`` as a league week and ``team`` and ``opponent`` as team numbers."""
    median_game: bool = False
    """Each week also holds a game against the league's median score."""
    own_order: bool = False
    """The league's table is not only wins then points scored (it has divisions)."""
    best_ball: bool = False


def report_of(
    season: Any,
    *,
    through: int | None,
    divisions: Mapping[int, int] | None,
    sims: int,
    now: datetime,
) -> OddsReport:
    """The weekly odds of ``season`` (a LeagueSeason) over the weeks played, up to
    ``through`` (a league week number) when given."""
    try:
        games, done, ids = games_of(season, divisions)
    except NotASeasonError as exc:
        raise OddsNotReadyError(str(exc)) from exc
    start = int(season.settings.get("start_week") or 1)
    if through is not None:
        done = min(done, through - start + 1)
    return report_of_games(games, done, ids, start=start, sims=sims, now=now)


def report_of_games(
    games: SeasonGames,
    done: int,
    ids: Sequence[int],
    *,
    start: int,
    sims: int,
    now: datetime,
) -> OddsReport:
    """The weekly odds of ``games`` after each of its first ``done`` weeks (week numbers
    count from ``start``); ``ids`` names the teams in row order."""
    shown = min(done, games.fmt.regular_weeks)
    if shown < 1:
        raise OddsNotReadyError("no regular-season week has been played yet")
    rows: list[list[TeamOdds]] = [odds_after(games, w, sims=sims) for w in range(1, shown + 1)]
    teams = tuple(
        TeamCurve(
            team=rid,
            playoffs=tuple(row[i].playoffs for row in rows),
            title=tuple(row[i].title for row in rows),
            places=rows[-1][i].places,
        )
        for i, rid in enumerate(ids)
    )
    swings = swing_weeks([t.playoffs for t in teams])
    in_season = done < games.fmt.regular_weeks
    ahead = tuple(
        GameChance(start + g.week - 1, ids[g.team], ids[g.opponent], g.chance)
        for g in (chances_ahead(games, done) if in_season else ())
    )
    return OddsReport(
        weeks=tuple(start + i for i in range(shown)),
        teams=teams,
        playoff_teams=games.fmt.playoff_teams,
        regular_weeks=games.fmt.regular_weeks,
        in_season=in_season,
        swings=tuple((ids[t], start + w - 1, c) for t, w, c in swings),
        read_at=now,
        ahead=ahead,
        median_game=games.fmt.median_game,
    )


@dataclass(frozen=True)
class _Kept:
    report: OddsReport
    owners: Mapping[str, int]
    """Sleeper user id (owner or co-owner) -> roster id, from the rosters read."""
    at: float


class OddsService:
    def __init__(
        self,
        client: SleeperClient,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        sims: int = 300,
        lines: LineRead | None = None,
    ) -> None:
        self._client = client
        self._lines = lines
        self._monotonic = monotonic
        self._sims = sims
        self._kept: dict[str, _Kept] = {}
        self._users: dict[str, str | None] = {}
        """Sleeper username (lower case) -> user id, or ``None`` for no such user."""
        self._reading = SharedReads[_Kept]()
        """Reads in flight, per league: a second asker for the same league shares the
        answer, and a slow league holds up nobody else."""

    async def report(self, league_id: str, user: str | None) -> tuple[OddsReport, int | None]:
        """The league's odds, and the roster id of ``user`` in it (if named and found)."""
        kept = await self._league(league_id)
        mine = None
        if user:
            owner = await self.user_id(user)
            mine = kept.owners.get(owner) if owner is not None else None
        return kept.report, mine

    async def user_id(self, user: str) -> str | None:
        key = user.lower()
        if key not in self._users:
            try:
                found: str | None = (await self._client.get_user(user)).user_id
            except NotFoundError:
                found = None
            if len(self._users) >= MAX_USERS:
                self._users.pop(next(iter(self._users)))
            self._users[key] = found
        return self._users[key]

    async def _league(self, league_id: str) -> _Kept:
        kept = self._kept.get(league_id)
        keep = KEEP_SECONDS if kept is None or kept.report.bracket is None else PLAYOFF_KEEP_SECONDS
        if kept is not None and self._monotonic() - kept.at < keep:
            return kept
        return await self._reading.get(league_id, lambda: self._read_and_keep(league_id))

    async def _read_and_keep(self, league_id: str) -> _Kept:
        kept = await self._read(league_id)
        self._kept.pop(league_id, None)
        if len(self._kept) >= MAX_KEPT:
            self._kept.pop(next(iter(self._kept)))
        self._kept[league_id] = kept
        return kept

    async def _listed(
        self,
        league_id: str,
        number: int,
        league: Mapping[str, Any],
        state: Mapping[str, Any],
        playoff_start: int,
    ) -> tuple[int, Any] | None:
        """A week's matchups with its number; ``None`` for a playoff week the platform
        doesn't list, which was not played."""
        try:
            return number, await read_week(
                self._client, league_id, "matchups", number,
                league=league, state=state, monotonic=self._monotonic,
            )  # fmt: skip
        except NotFoundError:
            if number < playoff_start:
                raise
            return None

    async def _read(self, league_id: str) -> _Kept:
        league = obj(await self._client.get_raw(f"/league/{league_id}"))
        season = str(league.get("season") or "")
        if not _SEASON.fullmatch(season):
            raise UnexpectedPayloadError(f"not a season: {season!r}")
        settings = obj(league.get("settings"))
        start = _week(settings.get("start_week")) or 1
        playoff_start = _week(settings.get("playoff_week_start")) or 0
        if 0 in (_week(settings.get("playoff_week_start")), _week(settings.get("playoff_teams"))):
            raise OddsNotReadyError(NO_PLAYOFFS)
        # Weeks are read one call each from ``start``: a start outside the NFL season
        # (or a setting that is not a number) would read thousands of empty weeks.
        if not 1 <= start <= MAX_WEEK or playoff_start <= start:
            raise OddsNotReadyError("the league's settings do not say when its playoffs start")
        state = obj(await self._client.get_raw_nfl_state())
        week = state.get("week")
        through: int | None = None
        in_regular = str(state.get("season")) == season and state.get("season_type") == "regular"
        if in_regular and isinstance(week, int):
            through = week - 1  # this week's games are not finished
        rosters = await self._client.get_raw(f"/league/{league_id}/rosters")
        if not isinstance(rosters, list):
            raise UnexpectedPayloadError("rosters are not a list")
        # Every regular week is read: the played ones for points, the rest for who plays whom.
        # The playoff weeks already over are read too, once the playoffs have started: they
        # decide the bracket. Nothing more is read before then.
        last_read = min(playoff_start + _playoff_weeks(settings), MAX_WEEK + 1)
        if through is not None:
            last_read = min(last_read, max(through + 1, playoff_start))
        weeks: dict[int, tuple[Any, Any]] = {}

        listed_weeks = (
            self._listed(league_id, number, league, state, playoff_start)
            for number in range(start, last_read)
        )
        for found in await in_week_order(self._client, listed_weeks):
            if found is None:
                continue
            number, matchups = found
            if not isinstance(matchups, list):
                raise UnexpectedPayloadError("a week is not a list")
            weeks[number] = (with_set_scores(matchups), [])
        if without_matchups(rows for rows, _ in weeks.values()):
            raise OddsNotReadyError(NO_MATCHUPS_NO_ODDS)
        try:
            # The season is built from the weeks as read above, so text ("3") means the
            # same to the matchup reads and to the odds.
            parsed = {**settings, "start_week": start, "playoff_week_start": playoff_start}
            league_season = to_league_season(
                {**league, "settings": parsed}, rosters, weeks, hasher=lambda x: x
            )
        except ValueError as exc:
            raise OddsNotReadyError(str(exc)) from exc
        divisions = _divisions(league, rosters)
        report = await asyncio.to_thread(
            report_of,
            league_season,
            through=through,
            divisions=divisions,
            sims=self._sims,
            now=datetime.now(UTC),
        )
        names = await read_team_names(self._client, league_id, rosters)
        report = replace(
            report,
            own_order=bool(divisions),
            best_ball=obj(league.get("settings")).get("best_ball") == 1,
        )
        if not report.in_season:
            report = replace(
                report,
                bracket=await self._bracket(
                    league_id, league_season, settings, divisions, through, start
                ),
            )
        return _Kept(
            replace(report, team_names=names), rosters_by_owner(rosters), self._monotonic()
        )

    async def _bracket(
        self,
        league_id: str,
        league_season: Any,
        settings: Mapping[str, Any],
        divisions: Mapping[int, int],
        through: int | None,
        start: int,
    ) -> BracketReport | None:
        """Who is still in, once the regular season is over; ``None`` if it can't be told."""
        raw: object | None = None
        note: str | None = None
        try:
            raw = await asyncio.wait_for(
                self._client.get_raw(f"/league/{league_id}/winners_bracket"), BRACKET_SECONDS
            )
        except BracketNotSharedError as exc:
            note = str(exc)
        except (PlatformUnavailableError, NotFoundError, UnexpectedPayloadError, TimeoutError):
            note = (
                "We couldn't read the league's own bracket, so this one is rebuilt from the seeds."
            )
        try:
            games, done, ids = games_of(league_season, divisions)
            if through is not None:
                done = min(done, through - start + 1)
            reseed = _week(settings.get("playoff_seed_type")) == 1
            decided, _ = parse_bracket(games, ids, done, raw=raw, reseed=reseed)
            lines: Mapping[int, TeamLine] = {}
            lines_note: str | None = None
            if decided.field is not None:  # once the final is played there are no chances to word
                lines, lines_note = await self._read_lines(league_id, start + done)
            extra: dict[str, Any] = {}
            if lines:
                extra = {
                    "forecast_of": lambda f: lineup_forecast(games, ids, f, done, lines),
                    "filled_of": lambda f: lineup_forecast(games, ids, f, done, fill_all(lines)),
                    "holes": {t: line.holes for t, line in lines.items() if line.holes},
                    "basis": BASIS_LINEUP,
                }
            notes = [n for n in (note, lines_note) if n]
            return await asyncio.to_thread(
                lambda: bracket_report(
                    games,
                    ids,
                    done,
                    start=start,
                    now=datetime.now(UTC),
                    raw=raw,
                    reseed=reseed,
                    note=" ".join(notes) or None,
                    **extra,
                )
            )
        except (NotASeasonError, ValueError, KeyError, IndexError) as exc:
            log.info("no title odds for league %s: %s", league_id, exc)
            return None

    async def _read_lines(
        self, league_id: str, week: int
    ) -> tuple[Mapping[int, TeamLine], str | None]:
        """Each team's roster as the Lineup tab reads it for ``week`` (the first week not
        yet played), and why not when it can't be had: the odds are then on points so far."""
        if self._lines is None:
            return {}, None
        try:
            read_week_number, lines, read_note = await asyncio.wait_for(
                self._lines(league_id), LINEUP_SECONDS
            )
        except Exception as exc:
            log.info("no lineups for the title odds of league %s: %s", league_id, exc)
            return {}, "We couldn't read the lineups, so the chances use points so far."
        if read_week_number != week:
            return {}, "The lineups were read for another week: the chances use points so far."
        return lines, read_note


def _playoff_weeks(settings: Mapping[str, Any]) -> int:
    """Weeks the league's playoffs last, from its settings (at most a few; 0 if unknown)."""
    teams = _week(settings.get("playoff_teams")) or 0
    if teams < 2 or teams > MAX_WEEK:
        return 0
    rounds = math.ceil(math.log2(teams))
    kind = _week(settings.get("playoff_round_type")) or 0
    return {1: rounds + 1, 2: 2 * rounds}.get(kind, rounds)


def _week(value: Any) -> int | None:
    """A week setting as Sleeper sends it (a whole number, perhaps as text), else ``None``."""
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().isdecimal() and len(value.strip()) <= 3:
        return int(value.strip())
    return value if isinstance(value, int) else None


def _divisions(league: Mapping[str, Any], rosters: list[Any]) -> dict[int, int]:
    """Each team's division in a league of two or more divisions, else nothing."""
    count = obj(league.get("settings")).get("divisions")
    if not isinstance(count, int) or count < 2:
        return {}
    out: dict[int, int] = {}
    for roster in rosters:
        if not isinstance(roster, dict):
            continue
        division = obj(roster.get("settings")).get("division")
        rid = roster.get("roster_id")
        if isinstance(rid, int) and isinstance(division, int) and 1 <= division <= count:
            out[rid] = division
    return out if len(set(out.values())) >= 2 else {}
