"""``GET /api/v1/nfl/standings`` (issue #2210): the NFL's standings by division, from the
schedule file's scores, with the scores feed for the games the file has no score for yet.
No league in it. Signed in, as the other routes."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request

from ontheclock.api.lineup import game_clock_of
from ontheclock.api.nfl_games import current_week
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import Lines
from ontheclock.domain.models import DomainModel
from ontheclock.features import GAME_CLOCK, feature_on
from ontheclock.lineups.nfl_games import NflGame
from ontheclock.lineups.nfl_standings import (
    Game,
    behind,
    games_of,
    overlay,
    standings,
    weeks_to_ask,
)
from ontheclock.usage.features import not_counted
from ontheclock.waivers.matchup import GameLines

_SORRY = "Couldn't read the standings. Try again."

router = APIRouter(
    prefix="/api/v1/nfl",
    tags=["nfl"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class StandingRecordOut(DomainModel):
    wins: int
    losses: int
    ties: int
    percent: float


class NextGameOut(DomainModel):
    week: int
    opponent: str
    home: bool
    kickoff: datetime | None


class ClubStandingOut(DomainModel):
    team: str
    conference: Literal["AFC", "NFC"]
    division: Literal["East", "North", "South", "West"]
    record: StandingRecordOut
    home: StandingRecordOut
    away: StandingRecordOut
    in_division: StandingRecordOut
    in_conference: StandingRecordOut
    points_for: int
    points_against: int
    last: list[Literal["W", "L", "T"]]
    run: str | None
    playing: bool
    next: NextGameOut | None
    place: int
    level: bool
    conference_place: int
    conference_level: bool


class NflStandingsOut(DomainModel):
    season: int
    """The season of the table: last year's until the coming one has a game."""
    final: bool
    """Every game of that season has been played or called off."""
    behind: bool
    """A game that has started couldn't be asked about, so it may be missing."""
    clubs: list[ClubStandingOut]
    """By conference and division, each division in order."""


async def _games(lines: GameLines, season: int) -> list[Game]:
    rows = await lines.results(season)
    if rows is None:
        raise HTTPException(503, _SORRY)
    return games_of(rows, season)


async def _live(request: Request, season: int, games: list[Game], now: datetime) -> list[Game]:
    weeks = weeks_to_ask(games, now)
    if not weeks or not feature_on(request, GAME_CLOCK):
        return games
    feed: dict[int, list[NflGame]] = {}
    for week in weeks:
        read = await game_clock_of(request.app).games(season, week)
        if read is not None:
            feed[week] = read[1]
    return overlay(games, feed)


def _counts(games: list[Game]) -> bool:
    return any(g.state in ("on", "over") for g in games)


@router.get("/standings", response_model=NflStandingsOut)
@not_counted("the NFL's own standings: no league in it")
async def nfl_standings(request: Request, lines: Lines) -> NflStandingsOut:
    season, _ = await current_week(request)
    now = lines.now()
    games = await _live(request, season, await _games(lines, season), now)
    if not _counts(games):
        earlier = await _games(lines, season - 1)
        if _counts(earlier):
            season, games = season - 1, earlier
    clubs = standings(games, now)
    if not games:
        raise HTTPException(503, _SORRY)
    return NflStandingsOut(
        season=season,
        final=all(g.state in ("over", "canceled") for g in games),
        behind=behind(games, now),
        clubs=[ClubStandingOut.model_validate(c, from_attributes=True) for c in clubs],
    )
