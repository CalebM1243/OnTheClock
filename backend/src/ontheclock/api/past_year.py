"""Draft a past year (#3108): the board of a finished year since 2015, the season once it is
drafted, and what the account has drafted before.

* ``GET /api/v1/past-year``: who can be drafted and the order the room wants them in. No
  points, and for "surprise me" not the year.
* ``POST /api/v1/past-year/season``: the season of a finished draft, worked out from the
  seed and the person's own picks (:mod:`ontheclock.past_year.play`).
* ``GET /api/v1/past-year/drafts``: the last twenty.

A game: no advice reads it, and it says nothing about our advice."""

from __future__ import annotations

import asyncio
import json
import secrets
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from pydantic import Field

from ontheclock.account_data import forget_if_deleted
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import _caller_account, _caller_key
from ontheclock.domain.models import DomainModel
from ontheclock.past_year import play
from ontheclock.past_year.data import FIRST, LAST, NO_HALF_BEFORE, Year, Years, YearUnavailableError
from ontheclock.past_year.kept import PastDrafts
from ontheclock.seasons_past.leaders import sleeper_ids
from ontheclock.usage.features import LOOKUP_PAGE, not_counted

router = APIRouter(
    prefix="/api/v1/past-year",
    tags=["past year"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

Scoring = Literal["ppr", "half", "std"]
SEED = r"^[a-z0-9]{8,32}$"
NO_HALF = f"Half a point a catch starts in {NO_HALF_BEFORE}. Choose another scoring or year."


class PastYearPlayer(DomainModel):
    id: str
    name: str
    position: str
    club: str | None
    """His club when that season began, under its name then."""
    bye: int | None
    pick: float
    """His usual pick in drafts of twelve teams."""
    face: str | None
    """Sleeper's number for him, only for his picture."""


class PastYearBoard(DomainModel):
    seed: str
    year: int | None
    """``None``: a surprise, told with the season."""
    scoring: Scoring
    teams: int
    seat: int
    rounds: int = play.ROUNDS
    players: list[PastYearPlayer]
    """By usual pick."""
    room: list[int]
    """The order the computer teams want them in: places in ``players``."""


class PastYearDraft(DomainModel):
    """A finished draft: what :func:`board` was asked for, and the person's picks."""

    seed: str = Field(pattern=SEED)
    year: int | None = Field(default=None, ge=FIRST, le=LAST)
    through: int | None = Field(default=None, ge=FIRST, le=2100)
    """For a surprise: the last year there was when the draft began."""
    scoring: Scoring = "ppr"
    teams: int = Field(ge=min(play.SIZES), le=max(play.SIZES))
    seat: int = Field(ge=1, le=max(play.SIZES))
    picks: list[Annotated[str, Field(max_length=40)]] = Field(
        min_length=play.ROUNDS, max_length=play.ROUNDS
    )


class PastYearStarter(DomainModel):
    slot: str
    player: str | None
    """``None``: nobody could play there."""
    points: float


class PastYearGame(DomainModel):
    home: int
    away: int
    home_points: float
    away_points: float
    winner: int | None
    """``None``: a tie."""


class PastYearStanding(DomainModel):
    seat: int
    wins: int
    losses: int
    ties: int
    points: float


class PastYearWeek(DomainModel):
    week: int
    playoffs: bool
    games: list[PastYearGame]
    lineup: list[PastYearStarter]
    table: list[PastYearStanding]
    """After the week, best first."""


class PastYearPick(DomainModel):
    no: int
    round: int
    seat: int
    player: str
    name: str
    position: str
    points: float
    games: int
    drafted_as: int
    """The how-manieth at his position to be drafted."""
    finished: int | None
    """At his position, over the whole season. ``None``: he never played."""


class PastYearPassedOn(DomainModel):
    mine: PastYearPick
    man: PastYearPick


class PastYearSeason(DomainModel):
    year: int
    weeks: list[PastYearWeek]
    champion: int
    place: int
    order: list[int]
    """Every seat, best first."""
    team: list[PastYearPick]
    best: PastYearPick
    worst: PastYearPick
    passed_on: PastYearPassedOn | None


class PastYearResult(DomainModel):
    year: int
    scoring: Scoring
    teams: int
    place: int
    wins: int
    losses: int
    ties: int
    at: datetime


class PastYearResults(DomainModel):
    drafts: list[PastYearResult]
    """Newest first, at most twenty."""


# -------------------------------------------------------------------------- what is held


def _closed(what: str) -> HTTPException:
    return HTTPException(status_code=503, detail=f"{what} can't be opened just now.")


class PastYears:
    """The years and the finished drafts of one server. A year is read off the request pool,
    one at a time for the server's memory: who asks for it first waits some ten seconds."""

    def __init__(self, years: Years, drafts: PastDrafts) -> None:
        self.years = years
        self.drafts = drafts
        self._readers = ThreadPoolExecutor(max_workers=1, thread_name_prefix="past-year")

    async def year(self, year: int) -> Year:
        if (held := self.years.held(year)) is not None:
            return held  # not behind somebody else's first read of another year
        try:
            return await asyncio.get_running_loop().run_in_executor(
                self._readers, self.years.get, year
            )
        except YearUnavailableError:
            raise _closed(str(year)) from None

    def close(self) -> None:
        self._readers.shutdown(wait=False, cancel_futures=True)
        self.drafts.close()


@contextmanager
def held(app: FastAPI, folder: Path | None, drafts: PastDrafts) -> Iterator[None]:
    """Open while the server runs."""
    found = app.state.past_years = PastYears(Years(folder), drafts)
    try:
        yield
    finally:
        app.state.past_years = None
        found.close()


def get_past_years_of(app: FastAPI) -> PastYears:
    found: PastYears | None = getattr(app.state, "past_years", None)
    if found is None:
        found = app.state.past_years = PastYears(Years(None), PastDrafts(None))
    return found


# -------------------------------------------------------------------------------- answers


async def _asked(
    request: Request, year: int | None, scoring: str, seed: str, through: int | None
) -> Year:
    if year is not None and year < NO_HALF_BEFORE and scoring == "half":
        raise HTTPException(status_code=422, detail=NO_HALF)
    held_ = get_past_years_of(request.app)
    if year is not None:
        return await held_.year(year)
    try:
        return await held_.year(play.surprise(seed, scoring, through))
    except HTTPException:
        raise _closed("That year") from None  # the words must not give it away


def _size(teams: int, seat: int) -> None:
    if teams not in play.SIZES or seat > teams:
        raise HTTPException(status_code=422, detail="Choose 8, 10 or 12 teams and a spot in it.")


@router.get("", response_model=PastYearBoard)
@not_counted(LOOKUP_PAGE)
async def board(
    request: Request,
    year: Annotated[int | None, Query(ge=FIRST, le=LAST)] = None,
    scoring: Scoring = "ppr",
    teams: Annotated[int, Query(ge=min(play.SIZES), le=max(play.SIZES))] = 12,
    seat: Annotated[int, Query(ge=0, le=max(play.SIZES))] = 0,
    seed: Annotated[str | None, Query(pattern=SEED)] = None,
    through: Annotated[int | None, Query(ge=FIRST, le=2100)] = None,
) -> PastYearBoard:
    """The board of ``year`` (none: a surprise) for ``seat`` (0: drawn). The same ``seed``
    gives the same draft again."""
    _size(teams, seat)
    seed = seed or secrets.token_hex(8)
    found = await _asked(request, year, scoring, seed, through)
    setup = play.Setup(seed, found.year, scoring, teams, seat or play.random_seat(seed, teams))
    listed, room = await turns_of(request.app).run(_caller_key(request), _lists, found, setup)
    return PastYearBoard(
        seed=seed,
        year=year,
        scoring=scoring,
        teams=teams,
        seat=setup.seat,
        players=listed,
        room=room,
    )


def _lists(year: Year, setup: play.Setup) -> tuple[list[PastYearPlayer], list[int]]:
    usual = play.by_usual_pick(year, setup.scoring)
    at = {man.id: place for place, man in enumerate(usual)}
    faces = sleeper_ids()
    listed = [
        PastYearPlayer(
            id=m.id,
            name=m.name,
            position=m.position,
            club=m.club,
            bye=m.bye,
            pick=m.picks[setup.scoring][0],
            face=faces.get(m.id),
        )
        for m in usual
    ]
    return listed, [at[man.id] for man in play.room_list(year, setup)]


@router.post("/season", response_model=PastYearSeason)
@not_counted(LOOKUP_PAGE)
async def season(request: Request, body: PastYearDraft) -> PastYearSeason:
    """How the drafted team did, week by week. Kept for the account."""
    _size(body.teams, body.seat)
    found = await _asked(request, body.year, body.scoring, body.seed, body.through)
    setup = play.Setup(body.seed, found.year, body.scoring, body.teams, body.seat)
    key = _caller_key(request)
    try:
        played = await turns_of(request.app).run(key, play.play, found, setup, body.picks)
    except play.BadDraftError as error:
        raise HTTPException(
            status_code=422, detail=f"That draft can't be played: {error}."
        ) from None
    place = played.order.index(setup.seat) + 1
    mine = next(s for s in played.weeks[-1].table if s.seat == setup.seat)
    result = PastYearResult(
        year=found.year,
        scoring=body.scoring,
        teams=body.teams,
        place=place,
        wins=mine.wins,
        losses=mine.losses,
        ties=mine.ties,
        at=datetime.now(UTC),
    )
    drafts = get_past_years_of(request.app).drafts
    await asyncio.to_thread(drafts.put, key, body.seed, result.model_dump_json(by_alias=True))
    await forget_if_deleted(request.app, _caller_account(request))
    return PastYearSeason(
        year=found.year,
        weeks=[_week(w) for w in played.weeks],
        champion=played.champion,
        place=place,
        order=list(played.order),
        team=_picks(played.team),
        best=_pick(played.best),
        worst=_pick(played.worst),
        passed_on=None
        if played.passed_on is None
        else PastYearPassedOn(mine=_pick(played.passed_on.mine), man=_pick(played.passed_on.man)),
    )


def _week(week: play.Week) -> PastYearWeek:
    return PastYearWeek(
        week=week.week,
        playoffs=week.playoffs,
        games=[
            PastYearGame(
                home=g.home,
                away=g.away,
                home_points=g.home_points,
                away_points=g.away_points,
                winner=g.winner,
            )
            for g in week.games
        ],
        lineup=[
            PastYearStarter(
                slot=s.slot, player=None if s.man is None else s.man.id, points=s.points
            )
            for s in week.lineup
        ],
        table=[
            PastYearStanding(
                seat=s.seat, wins=s.wins, losses=s.losses, ties=s.ties, points=s.points
            )
            for s in week.table
        ],
    )


def _pick(pick: play.PickResult) -> PastYearPick:
    return PastYearPick(
        no=pick.taken.no,
        round=pick.taken.round,
        seat=pick.taken.seat,
        player=pick.taken.man.id,
        name=pick.taken.man.name,
        position=pick.taken.man.position,
        points=pick.points,
        games=pick.games,
        drafted_as=pick.drafted_as,
        finished=pick.finished,
    )


def _picks(picks: Sequence[play.PickResult]) -> list[PastYearPick]:
    return [_pick(p) for p in picks]


@router.get("/drafts", response_model=PastYearResults)
@not_counted(LOOKUP_PAGE)
async def drafts(request: Request) -> PastYearResults:
    """The past years this account has drafted."""
    store = get_past_years_of(request.app).drafts
    found = await asyncio.to_thread(store.everything, _caller_key(request))
    return PastYearResults(
        drafts=[PastYearResult.model_validate(json.loads(text)) for text in found]
    )
