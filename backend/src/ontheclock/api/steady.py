"""How often each player gives a good week, for the Steady page (issue #2229): counts over
the games already played this season (:mod:`ontheclock.waivers.steady`). Read-only and no
advice. While this season has no list at a position, last season's is given instead
(issue #2780, :mod:`ontheclock.waivers.steady_past`), and ``season`` asks for one of the
two.

* ``GET /api/v1/steady?position=&scoring=``
* ``GET /api/v1/sleeper/leagues/{league_id}/steady?user=&position=``
* ``GET /api/v1/espn/leagues/{league_id}/steady?position=``

The first is in standard, half or full point-per-reception scoring; a league's is in its
own, with the caller's players marked and a word on how steady their team is. Last
season's is in the usual scoring nearest the league's."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.listed import DEFENDER, UNKNOWN_PLAYER, listed_players, read_players
from ontheclock.api.player import _sleeper_stats, sleeper_scoring
from ontheclock.api.player_list import _espn_read
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.swap import (
    SleeperLeagueId,
    SleeperUser,
    _espn_kept,
    _sleeper,
    _sleeper_errors,
    get_swap_reads,
)
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import (
    EspnLeagueId,
    Lines,
    _caller_key,
    _settled,
    get_waivers,
    league_place,
)
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.models import DomainModel, ScoringSettings
from ontheclock.league_copies import Kind, restored
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers import steady as counting
from ontheclock.waivers import steady_past
from ontheclock.waivers.espn_form import league_scoring_of
from ontheclock.waivers.live_form import SEASON_OVER
from ontheclock.waivers.season_end import season_over_text
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.swap_espn import kept_context
from ontheclock.waivers.swap_sleeper import SwapReads

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

Position = Literal["QB", "RB", "WR", "TE", "K", "DEF"]
Scoring = Literal["standard", "half", "ppr"]
SeasonAsked = Annotated[int | None, Query(ge=2000, le=2100)]


class SteadyGameOut(DomainModel):
    week: int
    points: float
    few_snaps: bool
    """He normally plays much of the game and played very little of this one."""


class SteadyRowOut(DomainModel):
    player_id: str
    name: str
    team: str | None
    mine: bool
    games: int
    missed: int
    """Weeks without a game, byes aside."""
    median: float
    low: float
    """With ``high``: the middle half of his games."""
    high: float
    best: float
    worst: float
    reached: list[int]
    """How many games reached each of ``marks``."""
    starter_weeks: int
    """Weeks among the best ``starters`` at his position."""
    played: list[SteadyGameOut]


class SteadyListOut(DomainModel):
    scored: bool
    """False: there is no season to count (the off-season, or scores that can't be read)."""
    weeks: int
    """Weeks of the season counted."""
    fewest: int
    """A player needs this many games to be listed."""
    position: Position
    marks: list[int]
    starters: int
    team: Literal["steadier", "less", "same"] | None
    """How the caller's best players compare with the other teams' in the league."""
    players: list[SteadyRowOut]
    season: int | None
    """The season the list is of."""
    last: bool
    """The list is of a season before the one Sleeper's calendar is on."""
    seasons: list[int]
    """The seasons with a list at this position, oldest first: two can be switched."""
    started: bool
    """False before this season's first week."""
    counted_in: Scoring | None
    """For a league whose own scoring differs: the usual one last season is counted in."""


def _name(listed: Mapping[str, object], player_id: str) -> str:
    name = getattr(listed.get(player_id), "name", None)
    if name and name != player_id:
        return str(name)
    return UNKNOWN_PLAYER if player_id.isdecimal() else DEFENDER


def _row(one: counting.Player, listed: Mapping[str, object], mine: bool) -> SteadyRowOut:
    found = one.counted
    return SteadyRowOut(
        player_id=one.player_id,
        name=_name(listed, one.player_id),
        team=getattr(listed.get(one.player_id), "team", None),
        mine=mine,
        games=found.games,
        missed=one.missed,
        median=round(found.median, 1),
        low=found.low,
        high=found.high,
        best=found.best,
        worst=found.worst,
        reached=list(found.reached),
        starter_weeks=one.starter_weeks,
        played=[
            SteadyGameOut(week=game.week, points=game.points, few_snaps=game.few_snaps)
            for game in one.played
        ],
    )


@dataclass(frozen=True)
class _Seasons:
    """What decides which season's list is given."""

    calendar: steady_past.Calendar | None
    past: steady_past.PastList | None
    asked: int | None = None
    counted_in: Scoring | None = None
    """Said with last season's list, where the league scores differently."""


@dataclass(frozen=True)
class _Teams:
    mine: frozenset[str] = frozenset()
    others: tuple[frozenset[str], ...] = ()


def _still_playing(
    found: Sequence[counting.Player], listed: Mapping[str, object]
) -> list[counting.Player]:
    """Without those who have left the league since: no club by Sleeper's list today."""
    if not listed:
        return list(found)
    return [
        one
        for one in found
        if one.position == "DEF" or getattr(listed.get(one.player_id), "team", None)
    ]


def _verdict(
    stats: SeasonStats, position: Position, found: list[counting.Player], teams: _Teams
) -> str | None:
    if not teams.mine:
        return None
    by_position = {
        one: found if one == position else counting.players(stats, one)
        for one in counting.TEAM_BEST
    }
    return counting.verdict(teams.mine, teams.others, by_position)


def _answer(
    stats: SeasonStats | None,
    position: Position,
    listed: Mapping[str, object],
    seasons: _Seasons,
    teams: _Teams = _Teams(),
) -> SteadyListOut:
    calendar, past = seasons.calendar, seasons.past
    year = None if calendar is None else calendar.season
    found = [] if stats is None else counting.players(stats, position)
    old = [] if past is None else _still_playing(past.players, listed)
    had = {year} if found and year is not None else set()
    if past is not None and old:
        had.add(past.season)
    # Last season's: while this one has no list, or when it is asked for by name.
    wanted = past is not None and (not found or past.season == seasons.asked != year)
    shown = past if old and wanted else None
    weeks = 0 if stats is None else stats.weeks
    team = None
    # Before this season's draft there is no team of the caller's to mark.
    mine = teams.mine
    if shown is not None:
        found, weeks = old, shown.weeks
        if calendar is None or calendar.kind != "regular":
            mine = frozenset()
    elif stats is not None:
        team = _verdict(stats, position, found, teams)
    found.sort(key=lambda one: (-one.counted.median, one.player_id))
    season = shown.season if shown is not None else year if stats is not None else None
    return SteadyListOut.model_validate(
        {
            "scored": weeks > 0,
            "weeks": weeks,
            "fewest": counting.MIN_GAMES,
            "position": position,
            "marks": list(counting.MARKS[position]),
            "starters": counting.STARTERS[position],
            "team": team,
            "players": [_row(one, listed, one.player_id in mine) for one in found],
            "season": season,
            "last": season is not None and year is not None and season < year,
            "seasons": sorted(had),
            "started": calendar is None or calendar.under_way,
            "counted_in": None if shown is None else seasons.counted_in,
        }
    )


async def _calendar(service: WaiverService) -> steady_past.Calendar | None:
    try:
        return steady_past.calendar_of(await service.client.get_raw_nfl_state())
    except (AdapterError, ValueError) as exc:
        _log.warning("the calendar could not be read (%s)", type(exc).__name__)
        return None


async def _season(
    service: WaiverService, calendar: steady_past.Calendar | None, scoring: Scoring
) -> SeasonStats | None:
    """This season so far; after the regular season, all of it. Only the season Sleeper's
    calendar is on, so the store every league page reads is never emptied."""
    # Nothing to read before the first game: asking for its empty weeks takes a while.
    if calendar is None or calendar.kind == "pre":
        return None
    if calendar.kind == "off" and not calendar.has_scores:
        return None
    week = calendar.week if calendar.kind == "regular" else SEASON_OVER
    if week is None or not 1 <= week <= SEASON_OVER:
        return None
    try:
        rules = league_scoring(steady_past.SCORINGS[scoring])
        return await service.season_stats(str(calendar.season), week, rules)
    except (AdapterError, ValueError) as exc:
        _log.warning("the season's games could not be read (%s)", type(exc).__name__)
        return None


def _nearest(rules: ScoringSettings | None) -> tuple[Scoring, Scoring | None]:
    """The usual scoring nearest the league's, and the same again when the league's own
    differs from it (a catch worth something else, a tight end bonus, another passing
    touchdown)."""
    if rules is None:
        return "ppr", None
    nearest: Scoring = min(
        ("standard", "half", "ppr"),
        key=lambda one: abs(steady_past.SCORINGS[one] - rules.points_per_reception),
    )
    differs = (
        abs(steady_past.SCORINGS[nearest] - rules.points_per_reception) > 1e-9
        or rules.te_reception_bonus != 0
        or rules.raw.get("pass_td", rules.passing_td_points) != 4
    )
    return nearest, nearest if differs else None


async def _seasons(
    request: Request,
    calendar: steady_past.Calendar | None,
    position: Position,
    asked: int | None,
    scoring: Scoring,
    counted_in: Scoring | None = None,
) -> tuple[_Seasons, Mapping[str, object]]:
    """Last season's list as held, and Sleeper's player list to name its players by."""
    store: steady_past.SteadyPast | None = getattr(request.app.state, "steady_past", None)
    past = None if store is None else store.get(scoring, position)
    listed: Mapping[str, object] = listed_players(request.app)
    if past is not None and not listed:
        try:
            listed = await read_players(request.app)
        except (AdapterError, ValueError) as exc:
            _log.warning("the player list could not be read (%s)", type(exc).__name__)
    return _Seasons(calendar, past, asked, counted_in), listed


@router.get("/steady", response_model=SteadyListOut)
@counts_as(Feature.WAIVERS)
async def steady(
    request: Request,
    service: Annotated[WaiverService, Depends(get_waivers)],
    position: Annotated[Position, Query()] = "RB",
    scoring: Annotated[Scoring, Query()] = "ppr",
    season: SeasonAsked = None,
) -> SteadyListOut:
    """Everyone at a position with six games or more."""
    calendar = await _calendar(service)
    stats = await _season(service, calendar, scoring)
    seasons, listed = await _seasons(request, calendar, position, season, scoring)
    return await turns_of(request.app).run(
        _caller_key(request), _answer, stats, position, listed, seasons
    )


async def _sleeper_rules(service: WaiverService, league_id: str) -> ScoringSettings:
    with _sleeper_errors():
        return sleeper_scoring(obj(await service.client.get_raw(f"/league/{league_id}")))


@router.get(
    "/sleeper/leagues/{league_id}/steady",
    response_model=SteadyListOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_steady(
    request: Request,
    league_id: SleeperLeagueId,
    user: SleeperUser,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    reads: Annotated[SwapReads, Depends(get_swap_reads)],
    position: Annotated[Position, Query()] = "RB",
    season: SeasonAsked = None,
) -> SteadyListOut:
    """As :func:`steady`, in a Sleeper league's scoring."""
    calendar = await _calendar(service)
    stats = None
    teams = _Teams()
    if calendar is None or calendar.under_way:
        context, (_, stats, _) = await asyncio.gather(
            _sleeper(request, league_id, user, service, lines, reads),
            _sleeper_stats(service, league_id),
        )
        owned: dict[str, set[str]] = {}
        for player_id, team in context.owners.items():
            owned.setdefault(team, set()).add(player_id)
        teams = _Teams(context.mine, tuple(frozenset(team) for team in owned.values()))
    scoring, counted_in = _nearest(await _sleeper_rules(service, league_id))
    seasons, listed = await _seasons(request, calendar, position, season, scoring, counted_in)
    return await turns_of(request.app).run(
        _caller_key(request), _answer, stats, position, listed, seasons, teams
    )


@router.get(
    "/espn/leagues/{league_id}/steady",
    response_model=SteadyListOut,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.WAIVERS)
async def espn_steady(
    request: Request,
    league_id: EspnLeagueId,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    position: Annotated[Position, Query()] = "RB",
    season: SeasonAsked = None,
) -> SteadyListOut:
    """As :func:`steady`, for a league the extension read on ESPN."""
    calendar = await _calendar(service)
    under_way = calendar is None or calendar.under_way
    finished = False
    # Out of season the league is read for its scoring alone, so an old read will do.
    try:
        kept, snapshot = await _espn_kept(request, league_id, finished_ok=not under_way)
    except HTTPException as error:
        if error.status_code != 409:
            raise
        # The league's season is over with the NFL's still on: its scoring, and no owners.
        # Any other 409 (last week's read) stands: last_read_of raises it or it is raised here.
        kept, snapshot = await _espn_kept(request, league_id, finished_ok=True)
        final = snapshot.final_scoring_period
        if final is None or error.detail != season_over_text(final):
            raise
        finished = True
        stats = await _season(service, calendar, _nearest(league_scoring_of(snapshot))[0])
    else:
        stats = None
    scoring, counted_in = _nearest(league_scoring_of(snapshot))
    seasons, listed = await _seasons(request, calendar, position, season, scoring, counted_in)
    turns = turns_of(request.app)
    caller = _caller_key(request)
    if not under_way or finished:
        return await turns.run(caller, _answer, stats, position, listed, seasons)
    games = await lines.week(kept.season, kept.period)
    byes = await lines.byes(kept.season)
    read = await _espn_read(request, service, kept)
    settled = await _settled(snapshot, lines)
    context = await turns.run(caller, kept_context, kept, games, lines.now(), byes, settled)
    # ESPN's players under the ids the season's games are kept by.
    keys = read.keys or {}
    owned: dict[str, set[str]] = {}
    for player_id, team in context.owners.items():
        if (key := keys.get(player_id)) is not None:
            owned.setdefault(team, set()).add(key)
    teams = _Teams(
        frozenset(key for player_id in context.mine if (key := keys.get(player_id)) is not None),
        tuple(frozenset(team) for team in owned.values()),
    )
    return await turns.run(caller, _answer, read.stats, position, listed, seasons, teams)
