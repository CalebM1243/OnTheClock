"""One player as the page's player view shows him: everything the server already knows
about him in one league. Read-only, and no new advice: the numbers ahead are the Waivers
page's (:mod:`ontheclock.waivers.swap`), the numbers behind are games that were played
(:mod:`ontheclock.waivers.player_games`).

* ``GET /api/v1/sleeper/leagues/{league_id}/players/{player_id}?user=``
* ``GET /api/v1/espn/leagues/{league_id}/players/{player_id}``

The parts stand alone: out of season there are no numbers ahead (``closed`` says why) but
the games are still there, and a season that can't be read leaves the rest as it is."""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import Field

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.espn.mapping import defense_team
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.espn_numbers import number_of, player_of
from ontheclock.api.lineup import (
    OMITTED,
    PlayerGameOut,
    espn_counted_points,
    game_out,
    shown_clocks,
)
from ontheclock.api.listed import (
    list_missing,
    listed_depth,
    not_read,
    read_players,
)
from ontheclock.api.ownership import owned_now
from ontheclock.api.practice_line import PracticeLine, has_days, practice_line
from ontheclock.api.preseason import PreseasonBrief, preseason_brief
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.standsout import StandOut, stands_out
from ontheclock.api.swap import (
    PlayerAnswer,
    SleeperLeagueId,
    SleeperUser,
    _espn,
    _sleeper,
    get_swap_reads,
    sleeper_key,
)
from ontheclock.api.waivers import (
    EspnLeagueId,
    Lines,
    LookBack,
    current_league,
    get_waivers,
    last_read_of,
    league_place,
    look_back,
    season_to_date,
    shown_of,
)
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.enums import Position
from ontheclock.domain.models import DomainModel, ScoringSettings
from ontheclock.features import STAND_IN, feature_on
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.league_copies import Kind, restored
from ontheclock.lineups.live import share_left
from ontheclock.time_out.parts import part_of
from ontheclock.usage.features import ON_THE_WAY, not_counted
from ontheclock.waivers.espn_form import league_scoring_of
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.live_form import week_to_read
from ontheclock.waivers.matchup import WeekLines
from ontheclock.waivers.player_games import (
    PlayedWeek,
    SeasonLine,
    club_in,
    depth_words,
    opponent_of,
    opponents_in,
    played_weeks,
    season_line,
)
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.swap import Context, look
from ontheclock.waivers.swap_sleeper import SwapReads
from ontheclock.waivers.usage_line import WeekUsage, usage_weeks

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

PlayerId = Annotated[str, Path(pattern=r"^-?[A-Za-z0-9]{1,20}$")]


class PlayerGame(DomainModel):
    week: int
    points: float | None
    """``None``: no points that week (a bye, or he didn't play)."""
    bye: bool
    line: str | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """What he did in that game: "6 rec (8 tgt), 94 yds, 1 TD"."""


class PlayerUsage(DomainModel):
    """How he was used in one game he got into. A number the stats don't have is left out."""

    week: int
    snaps: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """His share of his team's offensive snaps that week, 0 to 100."""
    targets: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    carries: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    near_goal: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Targets and carries inside the 20."""
    passes: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Passes he threw: quarterbacks, who get this and carries only."""


class PlayerSeason(DomainModel):
    games: int
    points: float
    per_game: float
    rank: int
    """His place among his position's players by points so far."""
    ranked: int


class PlayerUnrated(DomainModel):
    """A player on a roster whom our numbers leave out, as Sleeper's player list has him."""

    position: str | None
    team: str | None


class PlayerMatchup(DomainModel):
    """His team's game this week."""

    opponent: str | None
    home: bool
    kickoff: datetime
    started: bool
    over: bool = False
    """The game is over by the clock."""
    scored: float | None = None
    """What he has scored in it, in the league's scoring; ``None``: not started, or not
    known (nobody in the league has him, or the scores were read before kickoff)."""
    scored_at: datetime | None = None
    """When ``scored`` was read, if his game was still on then (ESPN: the last visit);
    ``None``: just now, or his final score."""
    game: PlayerGameOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Once it has started, and only while the score could be read just now."""


class PlayerLatest(DomainModel):
    """What is new about him, as far as Sleeper says. No headline: Sleeper gives none."""

    news_at: datetime | None = None
    """When Sleeper's news about him last changed."""
    adds: int | None = None
    """How many times he was added across Sleeper in the last day, when he is among the
    most added."""
    depth: str | None = None
    """His place on his club's depth chart: "2nd RB", "1st slot WR"."""


class PlayerWho(DomainModel):
    """Who he is, for a page that has only his id (a link followed to him)."""

    name: str
    position: Position | None
    team: str | None


class PlayerView(DomainModel):
    player_id: str
    status: Literal["yours", "free", "taken"] | None
    """``None``: not known, because the league has no week to advise now."""
    owner: str | None
    """The team that has him, by the name its manager gave it."""
    ahead: PlayerAnswer | None
    """What he is expected to score, as the Waivers page counts it; ``None`` out of season
    or when this week's numbers leave him out."""
    rest_points: float | None
    """Expected points over every week after this one that the league still plays."""
    rest_weeks: int
    """How many weeks that is."""
    closed: str | None
    """Why there are no numbers ahead, in the words the other pages use."""
    body_part: str | None
    """What he hurt, when the injury report says."""
    bye_week: int | None
    matchup: PlayerMatchup | None
    """``None`` on a bye, or when the schedule can't be read."""
    games: list[PlayerGame]
    """This season's weeks so far, week 1 first; empty when they can't be read."""
    games_unread: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """``games`` is empty because they couldn't be read, not because he has none."""
    season: PlayerSeason | None
    who: PlayerWho | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Left out where the league's numbers don't know him."""
    unrated: PlayerUnrated | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Set for a rostered player we have no numbers for at all (a defender, say)."""
    owned: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The percent of Sleeper leagues where somebody has him; left out when not listed."""
    started: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    owned_change: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """``owned`` against the week before, in percent points."""
    latest: PlayerLatest | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Left out when Sleeper says nothing new about him."""
    usage: list[PlayerUsage] | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """By game played, week 1 first; left out for kickers and defenses, and when not known."""
    opponents: dict[int, str] = Field(default_factory=dict)
    """By week, played or ahead, who his team of that week plays: "vs KC" at home, "@ BUF"
    away. A week is left out on a bye, when the schedule can't be read, or when he changed
    clubs around it and nothing says which one he was with."""
    injury_part: str | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """:attr:`body_part` as the "How long is he out" page knows it (#2535); ``None`` when
    it isn't a part of the body."""
    stands_out: list[StandOut] | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """What stands out about him (#2539); left out when nothing does."""
    practice: PracticeLine | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """His days of practice before this week's game; left out when there are none."""
    preseason: PreseasonBrief | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """His summer's games (#2710), from the first one until week 1."""


AVERAGED_SOURCE = "average of Sleeper's and ESPN's projections"

Scored = Callable[[int], Awaitable[tuple[float | None, datetime | None]]]
"""A player's points in a week, and when they were read (``None``: just now)."""


@dataclass(frozen=True)
class _Past:
    games: tuple[PlayedWeek, ...] = ()
    line: SeasonLine | None = None
    team: str | None = None
    clubs: Mapping[int, str | None] = field(default_factory=dict)
    """By week behind us, the team he belonged to then."""
    usage: tuple[WeekUsage, ...] = ()
    unread: bool = False
    """His games should be there and couldn't be read, which is not the same as none."""


@dataclass(frozen=True)
class _Matched:
    """An ESPN player found in Sleeper's numbers, in his league's scoring."""

    key: str | None = None
    stats: SeasonStats | None = None


def _past(
    stats: SeasonStats | None,
    key: str | None,
    club_now: str | None = None,
    lines: Mapping[int, Mapping[str, float]] | None = None,
) -> _Past:
    if stats is None or key is None:
        return _Past()
    games = played_weeks(stats, key, lines)
    team = stats.team_before(key, stats.weeks + 1)
    if all(g.points is None for g in games):
        return _Past(team=team)  # nothing to draw: seventeen empty weeks say nothing
    clubs = {g.week: club_in(stats, key, g.week, club_now) for g in games if not g.bye}
    usage = usage_weeks(lines or {}, stats.positions.get(key))
    return _Past(games, season_line(stats, key), team, clubs, usage)


def _club(context: Context | None, player_id: str) -> str | None:
    known = None if context is None else context.players.get(player_id)
    return None if known is None else known.team


async def _or_closed(reading: Any) -> tuple[Context | None, str | None]:
    """The league's context, or why it has none now (a 409's words). Other failures are
    the page's to show."""
    try:
        return await reading, None
    except HTTPException as exc:
        if exc.status_code != 409:
            raise
        return None, str(exc.detail)


async def _matchup(
    games: WeekLines, team: str, now: datetime, scored: Scored, week: int
) -> PlayerMatchup | None:
    """His team's game, and once it has started what he has scored in it."""
    game = games.games.get(team)
    if game is None:
        return None
    found = PlayerMatchup(
        opponent=opponent_of(games.games, team),
        home=game.home,
        kickoff=game.kickoff,
        started=games.started(team, now),
        over=share_left(game.kickoff, now) <= 0.0,
    )
    if not found.started:
        return found
    points, read_at = await scored(week)
    if points is None or (read_at is not None and read_at <= game.kickoff):
        return found
    stopped = read_at is not None and share_left(game.kickoff, read_at) > 0.0
    return found.model_copy(
        update={"scored": round(points, 2), "scored_at": read_at if stopped else None}
    )


async def _view(
    player_id: str,
    context: Context | None,
    closed: str | None,
    past: _Past,
    season: int | None,
    lines: Any,
    scored: Scored,
    *,
    defender: bool = False,
) -> PlayerView:
    """``defender``: the site's player list knows him as one, so he has a view (who he is,
    no numbers) even when no team has him."""
    known = None if context is None else context.players.get(player_id)
    unrated = context is not None and known is None and not past.games and past.team is None
    rostered = context is not None and player_id in context.mine | context.owners.keys()
    if unrated and not rostered and not defender:
        raise HTTPException(status_code=404, detail="This league's numbers don't have him.")
    status: Literal["yours", "free", "taken"] | None = None
    owner = None
    if context is not None:
        owner = context.owners.get(player_id)
        status = "yours" if player_id in context.mine else "free" if owner is None else "taken"
    rest: list[float] = []
    if context is not None and known is not None:
        view = context.view
        rest = [view.knowledge.outlook(player_id, w, view.week) for w in view.remaining[1:]]
    team = past.team if known is None else known.team
    matchup = None
    bye_week = None if known is None else known.bye_week
    if context is not None and season is not None and team is not None:
        week = await lines.week(season, context.view.week)
        if week is not None:
            matchup = await _matchup(week, team, lines.now(), scored, context.view.week)
            # The week's projections leave a defense out on its bye (its id is its club):
            # without this nothing says why no week is ahead of it.
            if known is None and player_id == team and week.games and team not in week.games:
                bye_week = context.view.week
    line = past.line
    ahead = None if context is None or known is None else look(context, known)
    # This week and later he is with the team he has now; before, with the one he played for.
    clubs = {**past.clubs, **{w: team for w, _ in (() if ahead is None else ahead.weeks)}}
    hurt = None if known is None or known.injury is None else known.body_part
    who = None
    if known is not None:
        who = PlayerWho(name=known.name, position=known.position, team=known.team)
    return PlayerView(
        player_id=player_id,
        who=who,
        status=status,
        owner=owner,
        ahead=None if context is None or ahead is None else PlayerAnswer.of(ahead, context.read_at),
        rest_points=round(sum(rest), 1) if rest else None,
        rest_weeks=len(rest),
        closed=closed,
        body_part=hurt,
        injury_part=part_of(hurt),
        bye_week=bye_week,
        matchup=matchup,
        games=[
            PlayerGame(
                week=g.week,
                points=None if g.points is None else round(g.points, 1),
                bye=g.bye,
                line=g.line,
            )
            for g in past.games
        ],
        games_unread=past.unread and not past.games,
        season=None
        if line is None
        else PlayerSeason(
            games=line.games,
            points=round(line.points, 1),
            per_game=round(line.points / line.games, 1),
            rank=line.rank,
            ranked=line.ranked,
        ),
        usage=[PlayerUsage(**asdict(week)) for week in past.usage] or None,
        opponents={} if season is None else await opponents_in(lines, season, clubs),
    )


async def _with_game(
    request: Request,
    view: PlayerView,
    context: Context | None,
    season: int | None,
    lines: Any,
    read_at: datetime | None,
) -> PlayerView:
    """``view`` with the real score of his club's game, once it has started."""
    matchup = view.matchup
    if context is None or season is None or matchup is None or not matchup.started:
        return view
    clocks = await shown_clocks(request, season, context.view.week, read_at, lines.now())
    # A club has one game a week, so the one playing his opponent is his.
    clock = next((c for c in clocks.values() if c.opponent == matchup.opponent), None)
    shown: dict[str, object] = {"game": game_out(clock, started=True)}
    if clock is not None:  # the feed knows; the kickoff alone only guesses
        shown["over"] = clock.state == "over"
    found = matchup.model_copy(update=shown)
    return view.model_copy(update={"matchup": found})


async def _latest(
    request: Request, service: WaiverService, key: str | None, view: PlayerView
) -> PlayerView:
    """``view`` with what is new about the player Sleeper knows as ``key``. An extra: a
    read that fails leaves it out."""
    if key is None:
        return view
    owned = (await owned_now(request.app, service, [key], change=True)).get(key)
    if owned is not None:
        view = view.model_copy(
            update={
                "owned": owned.owned,
                "started": owned.started,
                "owned_change": owned.change,
            }
        )
    place = listed_depth(request.app, key)
    try:
        adds = await service.added_today(key)
    except (AdapterError, ValueError) as exc:
        _log.warning("a player's adds could not be read (%s)", type(exc).__name__)
        adds = None
    found = PlayerLatest(
        news_at=service.news_at(key),
        adds=adds,
        depth=None if place is None else depth_words(*place),
    )
    if found == PlayerLatest():
        return view
    return view.model_copy(update={"latest": found})


async def _with_practice(
    request: Request,
    view: PlayerView,
    context: Context | None,
    season: int | None,
    lines: Any,
    key: str | None,
) -> PlayerView:
    """``view`` with the practice days of the player Sleeper knows as ``key``. An extra:
    any read that fails leaves them out."""
    if not key or context is None or season is None:
        return view
    if not has_days(request.app, season, context.view.week):
        return view
    try:
        player = (await read_players(request.app)).get(key)
    except (AdapterError, ValueError) as exc:
        _log.warning("Sleeper's player list could not be read (%s)", type(exc).__name__)
        return view
    week = None if player is None or player.team is None else context.view.week
    games = None if week is None else await lines.week(season, week)
    if player is None or player.team is None or games is None:
        return view
    game = games.games.get(player.team)
    known = context.players.get(view.player_id)
    line = practice_line(
        request.app,
        player,
        season,
        context.view.week,
        None if game is None else game.kickoff,
        None if known is None else known.injury,
        lines.now(),
    )
    return view.model_copy(update={"practice": line})


async def _with_preseason(request: Request, view: PlayerView, key: str | None) -> PlayerView:
    brief = await preseason_brief(request.app, key) if key else None
    return view if brief is None else view.model_copy(update={"preseason": brief})


# -------------------------------------------------------------------------- Sleeper

DEFENDERS = frozenset({Position.DL, Position.LB, Position.DB})


def sleeper_scoring(league: Mapping[str, Any]) -> ScoringSettings:
    """A Sleeper league's scoring, as this view counts its past weeks."""
    scoring = finite_numbers(league.get("scoring_settings"))
    return league_scoring(scoring.get("rec", 0.0), scoring.get("bonus_rec_te", 0.0), table=scoring)


async def _sleeper_stats(
    service: WaiverService, league_id: str
) -> tuple[int | None, SeasonStats | None, bool]:
    """The league's season, its games so far in the league's scoring, and whether there
    were games to read that couldn't be. An extra: any failure leaves the games out. Only
    the season Sleeper's calendar is on: the store holds one season, and asking for another
    would empty it for every other page."""
    try:
        league, state = (
            obj(raw)
            for raw in await asyncio.gather(
                service.client.get_raw(f"/league/{league_id}"), service.client.get_raw_nfl_state()
            )
        )
        season = str(league.get("season") or "")
        if not season.isdecimal():
            return None, None, False
        week = week_to_read(state)
        if str(state.get("season")) != season or week is None:
            return int(season), None, False
        stats = await service.season_stats(season, week, sleeper_scoring(league))
        return int(season), stats, stats is None
    except (AdapterError, ValueError) as exc:
        _log.warning("a player's games could not be read (%s)", type(exc).__name__)
        return None, None, True


@router.get(
    "/sleeper/leagues/{league_id}/players/{player_id}",
    response_model=PlayerView,
    dependencies=[Depends(league_place)],
)
@not_counted(ON_THE_WAY)
async def sleeper_player_view(
    request: Request,
    league_id: SleeperLeagueId,
    player_id: PlayerId,
    user: SleeperUser,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    reads: Annotated[SwapReads, Depends(get_swap_reads)],
) -> PlayerView:
    """One player in this league: who has him, what he has scored and what he is expected
    to score."""
    context, closed = await _or_closed(_sleeper(request, league_id, user, service, lines, reads))
    season, stats, failed = await _sleeper_stats(service, league_id)
    done = (
        {}
        if season is None or stats is None
        else service.week_stats(str(season), stats.weeks + 1, player_id)
    )
    past = await asyncio.to_thread(_past, stats, player_id, _club(context, player_id), done)
    past = replace(past, unread=failed)

    async def scored(week: int) -> tuple[float | None, datetime | None]:
        # Sleeper scores the players somebody has: for a free one there is nothing to read.
        if context is None or player_id not in context.mine | context.owners.keys():
            return None, None
        return await _sleeper_scored(service, league_id, week, player_id), None

    listed = (await read_players(request.app)).get(player_id)
    defender = listed is not None and listed.position in DEFENDERS
    try:
        view = await _view(
            player_id, context, closed, past, season, lines, scored, defender=defender
        )
    except HTTPException as exc:
        # Only the list says who a defender nobody has is.
        if exc.status_code == 404 and list_missing(request.app):
            raise not_read() from None
        raise
    if (
        context is not None
        and player_id not in context.players
        and view.season is None
        and not view.games
        and listed is not None
    ):
        where = None if listed.position is None else listed.position.value
        who = PlayerWho(name=listed.name, position=listed.position, team=listed.team)
        view = view.model_copy(
            update={"unrated": PlayerUnrated(position=where, team=listed.team), "who": who}
        )
    view = _named(view, listed)
    view = await _with_game(request, view, context, season, lines, None)
    view = await _latest(request, service, player_id, view)
    view = await _with_practice(request, view, context, season, lines, player_id)
    view = await _with_preseason(request, view, player_id)
    facts = await stands_out(request, player_id, lines=lines, season=season, stats=stats)
    view = view.model_copy(update={"stands_out": facts})
    if view.ahead is None or context is None:
        return view
    shown = await service.shown_numbers(
        league_id, season, context.view.week, lines=lines, owner=feature_on(request, STAND_IN)
    )
    return view.model_copy(update={"ahead": _averaged(view.ahead, shown.get(player_id))})


def _named(view: PlayerView, listed: SleeperPlayer | None) -> PlayerView:
    """``view`` saying who he is. Out of season the league has no numbers to name him from;
    Sleeper's player list does."""
    if view.who is not None or listed is None:
        return view
    who = PlayerWho(name=listed.name, position=listed.position, team=listed.team)
    return view.model_copy(update={"who": who})


def _averaged(ahead: PlayerAnswer, known: LivePlayer | None) -> PlayerAnswer:
    """``ahead`` with this week's number as the Lineup tab shows it, where that is the
    average of two sites' (issue #1470). Later weeks are as they were."""
    if known is None:
        return ahead
    shown = shown_of(known)
    points = shown.projected if shown.counted is None else shown.counted
    weeks = [
        w.model_copy(update={"points": points}) if w.week == ahead.week else w for w in ahead.weeks
    ]
    return ahead.model_copy(update={"weeks": weeks, "this_week_source": AVERAGED_SOURCE})


async def _sleeper_scored(
    service: WaiverService, league_id: str, week: int, player_id: str
) -> float | None:
    """His points in the week's matchups, which the Lineup page reads too. An extra: any
    failure leaves them out."""
    try:
        entries = await service.client.get_raw(f"/league/{league_id}/matchups/{week}")
    except AdapterError as exc:
        _log.warning("a player's points could not be read (%s)", type(exc).__name__)
        return None
    for entry in entries if isinstance(entries, list) else []:
        listed = entry.get("players_points") if isinstance(entry, dict) else None
        points = listed.get(player_id) if isinstance(listed, dict) else None
        if isinstance(points, int | float) and math.isfinite(points):
            return float(points)
    return None


# ----------------------------------------------------------------------------- ESPN


async def _espn_latest(
    request: Request, service: WaiverService, kept: Kept | None, view: PlayerView
) -> PlayerView:
    snapshot = None if kept is None else kept.snapshot
    players = () if snapshot is None else snapshot.players
    player = next((p for p in players if str(p.id) == view.player_id), None)
    if player is None:
        return view
    try:
        key = await sleeper_key(request, player)
    except (AdapterError, ValueError) as exc:
        _log.warning("an ESPN player's news could not be read (%s)", type(exc).__name__)
        return view
    return await _latest(request, service, key, view)


async def _espn_past(
    request: Request, service: WaiverService, kept: Kept, player_id: str, club_now: str | None
) -> tuple[_Past, _Matched]:
    """His games, from the same season stats as a Sleeper league's, scored by the ESPN
    league's own rules. An extra: no sure match, no rules or no stats, and there are none."""
    snapshot = kept.snapshot
    scoring = None if snapshot is None else league_scoring_of(snapshot)
    if snapshot is None or scoring is None:
        return _Past(unread=True), _Matched()
    player = next((p for p in snapshot.players if str(p.id) == player_id), None)
    if player is None:
        return _Past(), _Matched()
    try:
        # As in EspnForm: another season, or a week ahead of the NFL's, would empty the
        # store the Sleeper pages use.
        state = await service.nfl_week()
        if state is None or state[0] != str(snapshot.season) or snapshot.period > state[1]:
            return _Past(), _Matched()
        key = await sleeper_key(request, player)
        if key is None:
            return _Past(unread=True), _Matched()
        stats = await service.season_stats(state[0], state[1], scoring)
    except (AdapterError, ValueError) as exc:
        _log.warning("an ESPN player's games could not be read (%s)", type(exc).__name__)
        return _Past(unread=True), _Matched()
    if stats is None:
        return _Past(unread=True), _Matched()
    done = service.week_stats(state[0], stats.weeks + 1, key)
    past = await asyncio.to_thread(_past, stats, key, club_now, done)
    return past, _Matched(key, stats)


async def _espn_past_over(
    request: Request, service: WaiverService, back: LookBack, player_id: str
) -> _Past:
    """His games of a season with nothing left ahead of it (issue #2496). The last read
    names him while it is kept; after that, only Sleeper's own note of his ESPN number."""
    try:
        asked, stats = await season_to_date(service, back.season, back.scoring)
        if not asked:
            return _Past()
        players = () if back.snapshot is None else back.snapshot.players
        player = next((p for p in players if str(p.id) == player_id), None)
        key = (
            await sleeper_key(request, player)
            if player is not None
            else await _key_of_number(request, player_id)
        )
    except (AdapterError, ValueError) as exc:
        _log.warning("an ESPN player's games could not be read (%s)", type(exc).__name__)
        return _Past(unread=True)
    if stats is None or key is None:
        return _Past(unread=True)
    done = service.week_stats(str(back.season), stats.weeks + 1, key)
    return await asyncio.to_thread(_past, stats, key, None, done)


async def _key_of_number(request: Request, player_id: str) -> str | None:
    if not player_id.removeprefix("-").isdecimal():
        return None
    number = int(player_id)
    if (team := defense_team(number)) is not None:
        return team
    advice = getattr(request.app.state, "advice", None)
    index = None if advice is None else await advice.players.index()
    found = None if index is None else player_of(index, player_id)
    return None if found is None else found.player_id


@router.get(
    "/espn/leagues/{league_id}/players/{player_id}",
    response_model=PlayerView,
    dependencies=[restored(Kind.WAIVERS, Kind.RULES)],
)
@not_counted(ON_THE_WAY)
async def espn_player_view(
    request: Request,
    league_id: EspnLeagueId,
    player_id: PlayerId,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    ids: Annotated[Literal["espn", "sleeper"], Query(alias="from")] = "espn",
) -> PlayerView:
    """As :func:`sleeper_player_view`, for a league the extension read on ESPN.
    ``from=sleeper``: ``player_id`` is Sleeper's id, from a page that has no ESPN one."""
    if ids == "sleeper":
        player_id = await _espn_id(request, league_id, player_id)
    context, closed = await _or_closed(_espn(request, league_id, lines))
    try:
        kept = await current_league(request, league_id, this_week_only=False)
    except HTTPException as exc:
        if exc.status_code != 409:
            raise
        kept = None  # the season is over and the read is gone: ``closed`` says so
    club = _club(context, player_id)
    past, matched = _Past(), _Matched()
    if kept is not None:
        past, matched = await _espn_past(request, service, kept, player_id, club)

    async def scored(week: int) -> tuple[float | None, datetime | None]:
        if kept is None:
            return None, None
        ours = await espn_counted_points(request, league_id, player_id, week)
        if ours is not None:  # as the Lineup page says it: counted just now
            return ours, None
        return _espn_scored(kept, week, player_id), kept.read_at

    season = None if kept is None else kept.season
    if kept is None and closed is not None and (back := look_back(request, league_id)):
        season, past = back.season, await _espn_past_over(request, service, back, player_id)
    view = await _view(player_id, context, closed, past, season, lines, scored)
    read_at = None if kept is None else kept.read_at
    view = await _with_game(request, view, context, season, lines, read_at)
    view = await _espn_latest(request, service, kept, view)
    key = await _espn_key(request, kept, view.player_id)
    if view.who is None:
        view = await _espn_named(request, view, key)
    view = await _with_practice(request, view, context, season, lines, key)
    view = await _with_preseason(request, view, key)
    facts = await stands_out(request, matched.key, lines=lines, season=season, stats=matched.stats)
    return view.model_copy(update={"stands_out": facts})


async def _espn_key(request: Request, kept: Kept | None, player_id: str) -> str | None:
    """Sleeper's id for this ESPN player; ``None`` without a sure match."""
    snapshot = None if kept is None else kept.snapshot
    players = () if snapshot is None else snapshot.players
    player = next((p for p in players if str(p.id) == player_id), None)
    if player is None:
        return None
    try:
        return await sleeper_key(request, player)
    except (AdapterError, ValueError) as exc:
        _log.warning("an ESPN player could not be matched (%s)", type(exc).__name__)
        return None


async def _espn_named(request: Request, view: PlayerView, key: str | None) -> PlayerView:
    try:
        key = key or await _key_of_number(request, view.player_id)
        return view if key is None else _named(view, (await read_players(request.app)).get(key))
    except (AdapterError, ValueError) as exc:
        _log.warning("an ESPN player could not be named (%s)", type(exc).__name__)
        return view


async def _espn_id(request: Request, league_id: str, sleeper_id: str) -> str:
    """ESPN's id of the player Sleeper knows as ``sleeper_id``: by Sleeper's own note, or
    else matched among the league's players."""
    listed = (await read_players(request.app)).get(sleeper_id)
    if listed is None and list_missing(request.app):
        raise not_read()
    if listed is not None and listed.espn_id is not None:
        return str(listed.espn_id)
    kept = await last_read_of(request, league_id)
    advice = getattr(request.app.state, "advice", None)
    try:
        index = None if advice is None else await advice.players.index()
    except (AdapterError, ValueError) as exc:
        _log.warning("a player could not be matched on ESPN (%s)", type(exc).__name__)
        index = None
    number = number_of(None if kept is None else kept.snapshot, index, sleeper_id)
    if number is None:
        raise HTTPException(status_code=404, detail="This league's numbers don't have him.")
    return str(number)


def _espn_scored(kept: Kept, week: int, player_id: str) -> float | None:
    """His points as ESPN had them at the last visit, as the Lineup page counts them (none
    listed is 0); ``None`` when that visit read no scores, or was for another week."""
    snapshot = kept.snapshot
    if snapshot is None or not snapshot.actuals or snapshot.period != week:
        return None
    player = next((p for p in snapshot.players if str(p.id) == player_id), None)
    return None if player is None else player.actual or 0.0
