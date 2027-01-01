"""A league's prizes (issue #2207): what the person who collects typed, and who has won
what so far. No money is held or moved.

``GET`` and ``PUT /api/v1/{sleeper|espn}/leagues/{league_id}/prizes``. Kept for the account
that wrote it and seen by nobody else. Teams are this season's team numbers; the only
team names are the ones their managers gave them.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Request
from pydantic import Field, ValidationError, field_validator

from ontheclock import league_prizes
from ontheclock.account_data import forget_if_deleted
from ontheclock.adapters.errors import (
    AdapterError,
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.team_names import read_team_names
from ontheclock.api.league_names import team_names_of_league
from ontheclock.api.look_back import history_is_current
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.transactions import EspnLeagueId, get_card_store, get_service
from ontheclock.api.waivers import _caller_account, _caller_key, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.prize_store import PrizeLimitError, PrizeStore
from ontheclock.story.facts import StoryBook, WeekFacts
from ontheclock.transactions.service import TransactionService, TransactionsNotReadyError
from ontheclock.transactions.store import CardStore
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1",
    tags=["prizes"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

MAX_PRIZES = 20
MAX_TEAMS = 40
MAX_AMOUNT = 1_000_000

Team = Annotated[int, Field(ge=0, le=1000)]
Amount = Annotated[int, Field(ge=0, le=MAX_AMOUNT)]
PrizeKind = Literal[
    "champion", "second", "third", "most_points", "best_record", "weekly", "last_place"
]


class PrizeIn(DomainModel):
    kind: PrizeKind
    amount: Amount


class FinishIn(DomainModel):
    """Who finished where, typed when the platform doesn't say."""

    champion: Team | None = None
    second: Team | None = None
    third: Team | None = None


class PrizeSetup(DomainModel):
    fee: Amount = 0
    currency: Literal["$", "£", "€"] = "$"
    paid: list[Team] = Field(default_factory=list, max_length=MAX_TEAMS)
    prizes: list[PrizeIn] = Field(default_factory=list, max_length=MAX_PRIZES)
    playoff_weeks: bool = False
    """The weekly prize is also paid in playoff weeks."""
    finish: FinishIn = Field(default_factory=FinishIn)

    @field_validator("paid")
    @classmethod
    def _once(cls, paid: list[int]) -> list[int]:
        return sorted(set(paid))

    @field_validator("prizes")
    @classmethod
    def _one_of_each(cls, prizes: list[PrizeIn]) -> list[PrizeIn]:
        if len({p.kind for p in prizes}) != len(prizes):
            raise ValueError("each prize may be listed once")
        return prizes


class PrizeRowOut(DomainModel):
    kind: PrizeKind
    amount: int
    winners: list[int]
    """Who won it, or while ``open`` who leads now."""
    week: int | None = None
    open: bool = False
    value: float | None = None
    margin: float | None = None
    record: str | None = None
    provisional: bool = False


class PrizeTeamOut(DomainModel):
    team: int
    won: float


class PrizesOut(DomainModel):
    setup: PrizeSetup | None
    """``None`` until the person has saved one."""
    teams: list[int]
    team_names: dict[str, str] = Field(default_factory=dict)
    rows: list[PrizeRowOut] = Field(default_factory=list)
    totals: list[PrizeTeamOut] = Field(default_factory=list)
    """Teams that have won something, most first."""
    offered: int = 0
    """What the prizes add up to over the season."""
    paid_in: int = 0
    expected_in: int = 0
    """The fee times the teams."""
    finish_known: bool = False
    """The platform says who finished where, so none is typed."""


def get_prizes_of(app: FastAPI) -> PrizeStore:
    store: PrizeStore | None = getattr(app.state, "prizes", None)
    if store is None:
        store = app.state.prizes = PrizeStore(None)
    return store


def get_prizes(request: Request) -> PrizeStore:
    return get_prizes_of(request.app)


Store = Annotated[PrizeStore, Depends(get_prizes)]


class _League:
    """What a platform says of one league."""

    def __init__(
        self,
        teams: list[int],
        names: dict[int, str],
        story: StoryBook | None = None,
        finish: dict[str, int] | None = None,
        *,
        over: bool = False,
    ) -> None:
        self.teams = teams
        self.names = names
        self.story = story
        self.finish = finish or {}
        self.over = over


def _week(facts: WeekFacts) -> league_prizes.Week:
    scores = {t.team: t.points for t in facts.table if t.points is not None}
    return league_prizes.Week(facts.week, facts.playoff, scores)


def _standings(weeks: list[WeekFacts]) -> list[league_prizes.Standing]:
    """After the last regular-season week: the records and points the story holds; points
    added up from the scores where it holds none (a guillotine league)."""
    regular = [w for w in weeks if not w.playoff]
    if not regular:
        return []
    added: dict[int, float] = {}
    for week in regular:
        for line in week.table:
            added[line.team] = added.get(line.team, 0.0) + (line.points or 0.0)
    found = []
    for line in regular[-1].table:
        r = line.record
        total = added.get(line.team, 0.0) if line.points_for is None else line.points_for
        record = (0, 0, 0) if r is None else (r.wins, r.losses, r.ties)
        found.append(league_prizes.Standing(line.team, *record, round(total, 2)))
    return found


def _provisional(weeks: list[WeekFacts], over: bool, now: datetime) -> int | None:
    """The newest week while its scores may still be corrected: platforms correct them
    until Thursday."""
    if over or not weeks or now.weekday() > 2:  # Monday to Wednesday
        return None
    return weeks[-1].week


def _season(league: _League, setup: PrizeSetup, now: datetime) -> league_prizes.Season:
    story = league.story
    weeks = [] if story is None else [story.weeks[w] for w in story.finished]
    typed = {k: v for k, v in setup.finish.model_dump().items() if v is not None}
    champion = next((w.champion for w in reversed(weeks) if w.champion is not None), None)
    finish = {**typed, **league.finish}
    if champion is not None:
        finish["champion"] = champion.team
    return league_prizes.Season(
        weeks=[_week(w) for w in weeks],
        standings=_standings(weeks),
        regular_weeks=weeks[-1].regular_weeks if weeks else league_prizes.DEFAULT_REGULAR_WEEKS,
        finish=finish,
        provisional_week=_provisional(weeks, league.over, now),
    )


def _answer(league: _League, setup: PrizeSetup | None) -> PrizesOut:
    names = {str(t): n for t, n in league.names.items()}
    known = bool(league.finish)
    if setup is None:
        return PrizesOut(setup=None, teams=league.teams, team_names=names, finish_known=known)
    season = _season(league, setup, datetime.now(UTC))
    prizes = [league_prizes.Prize(p.kind, p.amount) for p in setup.prizes]
    rows = league_prizes.rows_of(prizes, season, playoff_weeks=setup.playoff_weeks)
    totals = league_prizes.totals_of(rows)
    playoffs = sum(1 for w in season.weeks if w.playoff) or 3
    last_place = sum(p.amount for p in setup.prizes if p.kind == league_prizes.LAST_PLACE)
    paid = [t for t in setup.paid if t in league.teams]
    return PrizesOut(
        setup=setup,
        teams=league.teams,
        team_names=names,
        rows=[
            PrizeRowOut(
                kind=r.kind,  # type: ignore[arg-type]
                amount=r.amount,
                winners=list(r.winners),
                week=r.week,
                open=r.open,
                value=r.value,
                margin=r.margin,
                record=None if r.record is None else _record(r.record),
                provisional=r.provisional,
            )
            for r in rows
        ],
        totals=[
            PrizeTeamOut(team=t, won=won)
            for t, won in sorted(totals.items(), key=lambda x: (-x[1], x[0]))
        ],
        offered=league_prizes.offered(
            prizes, season, playoff_weeks=setup.playoff_weeks, playoffs=playoffs
        ),
        paid_in=setup.fee * len(paid),
        expected_in=setup.fee * len(league.teams) + last_place,
        finish_known=known,
    )


def _record(record: tuple[int, int, int]) -> str:
    wins, losses, ties = record
    return f"{wins}-{losses}" + (f"-{ties}" if ties else "")


def places_of_bracket(bracket: Any) -> dict[str, int]:
    """Champion, second and third from Sleeper's ``winners_bracket``, as far as decided:
    the game for place 1 and the game for place 3."""
    found: dict[str, int] = {}
    for game in bracket if isinstance(bracket, list) else []:
        if not isinstance(game, dict):
            continue
        place, winner, loser = game.get("p"), game.get("w"), game.get("l")
        if place == 1 and type(winner) is int and type(loser) is int:
            found |= {"champion": winner, "second": loser}
        elif place == 3 and type(winner) is int:
            found["third"] = winner
    return found


async def _sleeper(request: Request, service: TransactionService, league_id: str) -> _League:
    client: SleeperClient = request.app.state.sleeper_client
    try:
        league = await client.get_raw(f"/league/{league_id}")
        rosters = await client.get_raw(f"/league/{league_id}/rosters")
        if not isinstance(league, dict) or not isinstance(rosters, list):
            raise NotFoundError("league not found")
        teams = sorted(
            r["roster_id"]
            for r in rosters
            if isinstance(r, dict) and type(r.get("roster_id")) is int
        )
        names = dict(await read_team_names(client, league_id, rosters))
        try:
            card = await service.report(league_id)
        except TransactionsNotReadyError:
            return _League(teams, names)
        try:
            bracket = await client.get_raw(f"/league/{league_id}/winners_bracket")
        except AdapterError:
            bracket = None
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
    over = league.get("status") == "complete"
    return _League(teams, names, card.story, places_of_bracket(bracket), over=over)


def _this_season(request: Request, league_id: str, season: int) -> bool:
    """Before week 1 the other pages say when they start; prizes are set up then, so last
    season's history is only left aside."""
    try:
        return history_is_current(request, league_id, season)
    except HTTPException:
        return False


def _espn(request: Request, store: CardStore, league_id: str) -> _League:
    kept = store.get(_caller_key(request), league_id)
    if kept is not None and _this_season(request, league_id, kept.season):
        names = dict(kept.card.team_names)
        story = kept.card.story
        table = [] if story is None else [t for w in story.weeks.values() for t in w.table]
        teams = sorted({t.team for t in table} | set(names))
        return _League(teams, names, story)
    names = team_names_of_league(request.app, _caller_key(request), league_id)
    if not names:
        raise HTTPException(
            status_code=404,
            detail="No ESPN read of this league yet: open it on ESPN with the extension.",
        )
    return _League(sorted(names), names)


def _kept(request: Request, store: PrizeStore, platform: str, league_id: str) -> PrizeSetup | None:
    text = store.get(_caller_key(request), platform, league_id)
    if text is None:
        return None
    try:
        return PrizeSetup.model_validate_json(text)
    except ValidationError:
        return None


async def _save(
    request: Request, store: PrizeStore, platform: str, league_id: str, setup: PrizeSetup
) -> None:
    try:
        await asyncio.to_thread(
            store.put, _caller_key(request), platform, league_id, setup.model_dump_json()
        )
    except PrizeLimitError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    # A request let in just before the account was deleted must not leave a row.
    await forget_if_deleted(request.app, _caller_account(request))


SleeperLeagueId = Annotated[str, Path(pattern=r"^\d{1,25}$")]
Service = Annotated[TransactionService, Depends(get_service)]
Cards = Annotated[CardStore, Depends(get_card_store)]


@router.get(
    "/sleeper/leagues/{league_id}/prizes",
    response_model=PrizesOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.REPORT_CARDS)
async def sleeper_prizes(
    request: Request, league_id: SleeperLeagueId, service: Service, store: Store
) -> PrizesOut:
    league = await _sleeper(request, service, league_id)
    return _answer(league, _kept(request, store, "sleeper", league_id))


@router.put(
    "/sleeper/leagues/{league_id}/prizes",
    response_model=PrizesOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.REPORT_CARDS)
async def sleeper_prizes_save(
    request: Request,
    league_id: SleeperLeagueId,
    setup: PrizeSetup,
    service: Service,
    store: Store,
) -> PrizesOut:
    league = await _sleeper(request, service, league_id)
    await _save(request, store, "sleeper", league_id, setup)
    return _answer(league, setup)


@router.get(
    "/espn/leagues/{league_id}/prizes",
    response_model=PrizesOut,
    dependencies=[restored(Kind.HISTORY, Kind.WAIVERS)],
)
@counts_as(Feature.REPORT_CARDS)
async def espn_prizes(
    request: Request, league_id: EspnLeagueId, cards: Cards, store: Store
) -> PrizesOut:
    league = _espn(request, cards, league_id)
    return _answer(league, _kept(request, store, "espn", league_id))


@router.put(
    "/espn/leagues/{league_id}/prizes",
    response_model=PrizesOut,
    dependencies=[restored(Kind.HISTORY, Kind.WAIVERS)],
)
@counts_as(Feature.REPORT_CARDS)
async def espn_prizes_save(
    request: Request, league_id: EspnLeagueId, setup: PrizeSetup, cards: Cards, store: Store
) -> PrizesOut:
    league = _espn(request, cards, league_id)
    await _save(request, store, "espn", league_id, setup)
    return _answer(league, setup)
