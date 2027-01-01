"""``GET /api/v1/{sleeper|espn}/leagues/{id}/preview`` (issue #2201): my matchup of the week
in words. Every number is one the Lineup, Rivalries or Playoff odds page shows, from the
same reads, with no scores in it: the week is taken as it stood before the games.

The one made before the week's first kickoff is kept, so it reads the same afterwards. Kept
in memory: after a restart a week already going is told from the lineups as they are, and
says so."""

from __future__ import annotations

import logging
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request

from ontheclock.api import playoff_odds, rivalries
from ontheclock.api.lineup import (
    LineupOut,
    MatchupOut,
    _espn_week,
    _sleeper_week,
    _worked_out,
    around_out,
    get_lineups,
    lineup_out,
    matchup_out,
)
from ontheclock.api.listed import listed_players, with_names
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.trades import EspnId, SleeperId, SleeperUser
from ontheclock.api.waivers import _caller_key, get_game_lines, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.live import share_left
from ontheclock.lineups.sleeper import LineupService
from ontheclock.rivalry.compute import Game
from ontheclock.story import preview as words
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.matchup import WeekLines
from ontheclock.waivers.player_games import opponent_of

_LOG = logging.getLogger(__name__)

KEPT = 2000
"""The most previews remembered (one for each team's week)."""

router = APIRouter(
    prefix="/api/v1",
    tags=["lineup"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class PreviewPositionOut(DomainModel):
    position: str
    mine: float
    theirs: float


class PreviewGameOut(DomainModel):
    away: str
    home: str
    kickoff: datetime


class PreviewOut(DomainModel):
    week: int
    state: Literal["preview", "over", "none"]
    """``none``: no opponent this week; ``over``: the last game of the matchup is done."""
    me: str
    them: str | None
    headline: str
    sentences: list[str]
    chance: float | None
    """The share of times ``me`` wins, which the first sentence says; None without odds."""
    positions: list[PreviewPositionOut]
    others: list[str]
    """One sentence for each of the league's other games."""
    first: PreviewGameOut | None
    """The NFL game that starts the matchup, and the one that ends it."""
    last: PreviewGameOut | None
    made_at: datetime
    started: bool
    """A game of the matchup has kicked off."""
    late: bool
    """Made after that kickoff: the lineups may have moved since."""
    swap_open: bool
    """The Lineup page has a change to make. Never part of the copied text."""


class Previews:
    def __init__(self) -> None:
        self._kept: OrderedDict[tuple[str, ...], PreviewOut] = OrderedDict()

    def get(self, key: tuple[str, ...]) -> PreviewOut | None:
        return self._kept.get(key)

    def put(self, key: tuple[str, ...], made: PreviewOut) -> None:
        self._kept[key] = made
        self._kept.move_to_end(key)
        while len(self._kept) > KEPT:
            self._kept.popitem(last=False)


def _previews(request: Request) -> Previews:
    held: Previews | None = getattr(request.app.state, "previews", None)
    if held is None:
        held = request.app.state.previews = Previews()
    return held


def _number(team_id: str) -> int | None:
    return int(team_id) if team_id.isdecimal() else None


def series_of(games: Sequence[Game], mine: int, theirs: int) -> words.Series:
    wins = losses = ties = 0
    last: tuple[int, float, float] | None = None
    for game in sorted(games, key=lambda g: (g.season, g.week)):
        if {game.team_a, game.team_b} != {mine, theirs}:
            continue
        a = game.team_a == mine
        my_points, their_points = (
            (game.points_a, game.points_b) if a else (game.points_b, game.points_a)
        )
        wins += game.winner == mine
        losses += game.winner == theirs
        ties += game.winner is None
        last = (game.season, my_points, their_points)
    return words.Series(wins, losses, ties, last)


async def _extra[T](what: str, read: Callable[[], Awaitable[T]]) -> T | None:
    """A fact from another page: without it the preview has one sentence fewer."""
    try:
        return await read()
    except Exception as error:  # an extra: nothing here may cost the answer
        _LOG.info("preview: no %s (%s)", what, type(error).__name__)
        return None


def _kickoffs(games: WeekLines | None, matchup: MatchupOut) -> list[datetime]:
    """When the starters' games begin, earliest first: known even where the two sides of a
    game can't be told apart."""
    if games is None:
        return []
    return sorted(
        games.games[p.team].kickoff
        for seat in matchup.seats
        for p in (seat.mine, seat.theirs)
        if p is not None and p.team is not None and p.team in games.games
    )


def _edges(games: WeekLines | None, matchup: MatchupOut) -> list[PreviewGameOut]:
    """The NFL games the starters play in, by kickoff."""
    if games is None:
        return []
    teams = {
        p.team
        for seat in matchup.seats
        for p in (seat.mine, seat.theirs)
        if p is not None and p.team in games.games
    }
    found: dict[str, PreviewGameOut] = {}
    for team in sorted(t for t in teams if t is not None):
        game = games.games[team]
        other = opponent_of(games.games, team)
        if other is None:
            continue
        away, home = (other, team) if game.home else (team, other)
        found[home] = PreviewGameOut(away=away, home=home, kickoff=game.kickoff)
    return sorted(found.values(), key=lambda g: (g.kickoff, g.home))


def _starters(matchup: MatchupOut, mine: bool) -> list[words.Starter]:
    """A doubtful starter stands for what the win chance counts him for, as on the Lineup
    page, so both pages expect the same score."""
    players = [seat.mine if mine else seat.theirs for seat in matchup.seats]
    return [
        words.Starter(p.name, p.position, p.projected if p.counted is None else p.counted, p.injury)
        for p in players
        if p is not None
    ]


def _none(week: LineupWeek, now: datetime) -> PreviewOut:
    return PreviewOut(
        week=week.week,
        state="none",
        me=week.mine.label,
        them=None,
        headline="No game this week",
        sentences=[],
        chance=None,
        positions=[],
        others=[],
        first=None,
        last=None,
        made_at=now,
        started=False,
        late=False,
        swap_open=False,
    )


async def _made(
    request: Request,
    week: LineupWeek,
    series: Callable[[int, int], Awaitable[words.Series | None]],
    playoffs: Callable[[int], Awaitable[float | None]],
    key: tuple[str, ...],
) -> PreviewOut:
    lines = get_game_lines(request)
    games, now = await lines.week(week.season, week.week), lines.now()
    listed = listed_players(request.app) if key[0] == "sleeper" else {}
    kickoffs = {} if games is None else {t: g.kickoff for t, g in games.games.items()}
    matchup: MatchupOut | None = await _worked_out(request.app, lambda: matchup_out(week, kickoffs))
    if matchup is None or week.opponent is None:
        return _none(week, now)
    matchup = with_names(matchup, listed)
    ordered, times = _edges(games, matchup), _kickoffs(games, matchup)
    started = bool(times) and times[0] <= now
    over = bool(times) and share_left(times[-1], now) <= 0.0
    key = (*key, str(week.season), str(week.week), week.mine.team_id)
    kept = _previews(request).get(key)
    if started and kept is not None:
        return kept.model_copy(update={"started": True, "state": "over" if over else "preview"})

    def work() -> LineupOut:
        out = lineup_out(week, kickoffs)
        return out.model_copy(update={"around": around_out(week, games, now, out)})

    out = await _worked_out(request.app, work)
    mine, theirs = _number(week.mine.team_id), _number(week.opponent.team_id)
    chance = None if out.opponent_points is None else out.odds_set
    told = words.preview(
        words.Matchup(
            season=week.season,
            week=week.week,
            me=week.mine.label,
            them=week.opponent.label,
            mine=_starters(matchup, mine=True),
            theirs=_starters(matchup, mine=False),
            chance=chance,
            series=None if mine is None or theirs is None else await series(mine, theirs),
            playoffs=None if mine is None else await playoffs(mine),
        )
    )
    ours = {week.mine.team_id, week.opponent.team_id}
    others = [
        words.other_game(g.first.name, g.second.name, g.first.chance)
        for g in (out.around.games if out.around is not None else [])
        if g.first.team_id not in ours
    ]
    made = PreviewOut(
        week=week.week,
        state="over" if over else "preview",
        me=week.mine.label,
        them=week.opponent.label,
        headline=told.headline,
        sentences=list(told.sentences),
        chance=chance,
        positions=[PreviewPositionOut(**asdict(p)) for p in told.positions],
        others=others,
        first=ordered[0] if ordered else None,
        last=ordered[-1] if ordered else None,
        made_at=now,
        started=started,
        late=started,
        swap_open=bool(out.changes) or bool(out.holes),
    )
    if not started:
        _previews(request).put(key, made)
    return made


@router.get(
    "/sleeper/leagues/{league_id}/preview",
    response_model=PreviewOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.LINEUP)
async def sleeper_preview(
    request: Request,
    league_id: SleeperId,
    user: SleeperUser,
    service: Annotated[LineupService, Depends(get_lineups)],
) -> PreviewOut:
    week = await _sleeper_week(request, league_id, user, service)

    async def series(mine: int, theirs: int) -> words.Series | None:
        report = await _extra("series", lambda: rivalries.get_service(request).report(league_id))
        return None if report is None else series_of(report.games, mine, theirs)

    async def playoffs(mine: int) -> float | None:
        odds = await _extra(
            "playoff odds", lambda: playoff_odds.get_service(request).report(league_id, user)
        )
        if odds is None or week.week > odds[0].regular_weeks:  # the places are settled
            return None
        found = next((t for t in odds[0].teams if t.team == mine), None)
        return found.playoffs[-1] if found is not None and found.playoffs else None

    return await _made(request, week, series, playoffs, ("sleeper", league_id))


@router.get(
    "/espn/leagues/{league_id}/preview",
    response_model=PreviewOut,
    dependencies=[restored(Kind.WAIVERS, Kind.HISTORY, Kind.RIVALRIES)],
)
@counts_as(Feature.LINEUP)
async def espn_preview(request: Request, league_id: EspnId) -> PreviewOut:
    week = await _espn_week(request, league_id)
    caller = _caller_key(request)

    async def series(mine: int, theirs: int) -> words.Series | None:
        kept = rivalries.get_rivalry_store(request).get(caller, league_id)
        if kept is None or not kept.value.games:
            return None
        return series_of(kept.value.games, mine, theirs)

    async def playoffs(mine: int) -> float | None:
        kept = playoff_odds.get_odds_store(request).get(caller, league_id)
        if kept is None or kept.season != week.season or week.week > kept.report.regular_weeks:
            return None
        found = next((t for t in kept.report.teams if t.team == mine), None)
        return found.playoffs[-1] if found is not None and found.playoffs else None

    return await _made(request, week, series, playoffs, ("espn", league_id, caller))
