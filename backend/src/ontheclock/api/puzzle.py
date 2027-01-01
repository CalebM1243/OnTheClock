"""Who is it? (issue #2880): the day's player and everyone who can be guessed
(:mod:`ontheclock.seasons_past.puzzle`). The answer is sent with the question: the page
checks the guesses, and peeking harms nobody."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from ontheclock.api.security import limit_client, require_token
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import _caller_key
from ontheclock.domain.models import DomainModel
from ontheclock.seasons_past import puzzle
from ontheclock.usage.features import LOOKUP_PAGE, not_counted

router = APIRouter(
    prefix="/api/v1",
    tags=["puzzle"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class PuzzlePlayer(DomainModel):
    player_id: str
    name: str
    position: str
    clubs: list[str]
    """Under their names today."""
    years: list[int]
    best: float
    """Half PPR points of his best season."""


class PuzzleSeason(DomainModel):
    year: int
    points: float


class PuzzleAnswer(PuzzlePlayer):
    line: str
    """His best season's stats, without name or year."""
    best_year: int
    best_club: str | None
    """His club that season, under its name then."""
    seasons: list[PuzzleSeason]
    top: int
    """His seasons among the best 24 at his position."""


class Puzzle(DomainModel):
    day: int
    """The number of the day asked for: day 1 was 1 January 2026."""
    today: int
    date: date
    answer: PuzzleAnswer
    players: list[PuzzlePlayer]


def _player(one: puzzle.Candidate) -> dict[str, object]:
    return {
        "playerId": one.player_id,
        "name": one.name,
        "position": one.position,
        "clubs": list(one.clubs),
        "years": list(one.years),
        "best": one.best,
    }


def build(day: int | None, now: datetime) -> Puzzle:
    today = puzzle.day_number(now)
    asked = today if day is None else min(day, today)
    one = puzzle.answer_of(asked)
    answer = {
        **_player(one),
        "line": one.line,
        "bestYear": one.best_year,
        "bestClub": one.best_club,
        "seasons": [{"year": year, "points": points} for year, points in one.seasons],
        "top": one.top,
    }
    return Puzzle.model_validate(
        {
            "day": asked,
            "today": today,
            "date": puzzle.DAY_ONE + timedelta(days=asked - 1),
            "answer": answer,
            "players": [_player(p) for p in puzzle.candidates().values()],
        }
    )


def _clock() -> datetime:
    return datetime.now(UTC)


@router.get("/puzzle", response_model=Puzzle)
@not_counted(LOOKUP_PAGE)
async def who_is_it(
    request: Request,
    day: Annotated[int | None, Query(ge=1, le=100_000)] = None,
) -> Puzzle:
    """Today's player, or an earlier day's to practice on."""
    return await turns_of(request.app).run(_caller_key(request), build, day, _clock())
