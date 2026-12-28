"""The keeper calculator (docs/KEEPERS.md). Read-only; it keeps nothing.

* ``POST /api/v1/keepers``: a league's format and the players it may keep, with what
  each costs; answers each one's surplus against the pick or price it costs and the
  best set to keep together.
* ``GET /api/v1/keepers/players?q=``: finds players by name for the page's list.
* ``GET /api/v1/keepers/sleeper/{league_id}?user=&roundsEarlier=``: reads a Sleeper
  keeper league: its format, the user's players and what each costs by the league's
  draft last season (``recommend/keeper_league.py``).

The league is described by its format alone (teams, lineup, scoring, bench): the
numbers come from the same projections and ADP lists as the draft advice.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import Field, model_validator

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.projections import listed_places
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.turns import TooManyWaiting, Turns
from ontheclock.api.waivers import _caller_key, league_place
from ontheclock.domain.enums import DraftType, RosterSlot
from ontheclock.domain.models import DomainModel
from ontheclock.recommend.keeper_league import (
    LeagueFormat,
    NotYourLeagueError,
    ReadCandidate,
    read_league,
)
from ontheclock.recommend.keepers import (
    MAX_BUDGET,
    MAX_CANDIDATES,
    MAX_KEEPERS,
    MAX_ROUNDS,
    MAX_TEAMS,
    KeeperCandidate,
    KeeperError,
    KeeperOption,
    KeeperPlan,
    KeeperSettings,
    KeepSet,
    plan_auction,
    plan_snake,
)
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sanity.leagues import MAX_BENCH, League
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceNotSetUpError,
    AdviceService,
    Inputs,
    ProjectionsUnavailableError,
)
from ontheclock.sessions.sheet import SHEET_SLOTS, check_slots, quarterbacks_of
from ontheclock.usage.features import Feature, counts_as
from ontheclock.valuation.findings import Finding
from ontheclock.valuation.value import Baseline

router = APIRouter(
    prefix="/api/v1",
    tags=["keepers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)
MAX_FOUND = 12
MIN_SEARCH = 2
MAX_READ = MAX_CANDIDATES * 2
"""The most of a league roster's players the league read sends back."""
SleeperIdPath = Annotated[str, Path(pattern=r"^[0-9]{1,24}$")]


class KeeperLeague(DomainModel):
    """The league's format: enough to read its lineup, scoring and ADP list."""

    teams: int = Field(default=12, ge=2, le=MAX_TEAMS)
    lineup: Literal["1qb", "sf", "2qb"] = "1qb"
    scoring: Literal["ppr", "half", "std"] = "ppr"
    bench: int = Field(default=6, ge=0, le=30)
    flex: int = Field(default=1, ge=0, le=3)
    te_premium: float = Field(default=0.0, ge=0, le=2)
    kicker: bool = True
    draft_type: Literal["snake", "linear", "auction"] = "snake"
    reversal_round: int = Field(default=0, ge=0, le=MAX_ROUNDS)
    """A snake draft's third-round reversal round (0: none), as Sleeper sets it."""
    slot: int | None = Field(default=None, ge=1, le=MAX_TEAMS)
    """Your place in the first round of a snake draft (unknown: the middle)."""
    budget: int = Field(default=200, ge=1, le=MAX_BUDGET)
    """Each team's money in an auction."""
    max_keepers: int = Field(default=3, ge=1, le=MAX_KEEPERS)
    slots: dict[RosterSlot, Annotated[int, Field(ge=0, le=MAX_BENCH)]] | None = Field(
        default=None, max_length=len(SHEET_SLOTS)
    )
    """The league's own lineup and bench; ``lineup``, ``flex``, ``kicker`` and ``bench``
    are then ignored (``None``: the usual lineup built from them)."""
    pass_td: Literal[4, 6] = 4
    """Points for a passing touchdown."""

    @model_validator(mode="after")
    def _check_slots(self) -> Self:
        if self.slots is not None:
            check_slots(self.slots)
        return self


class KeeperRequest(DomainModel):
    league: KeeperLeague = Field(default_factory=KeeperLeague)
    candidates: list[KeeperCandidate] = Field(min_length=1, max_length=MAX_CANDIDATES * 2)


class KeeperPlanOut(DomainModel):
    unit: str
    options: list[KeeperOption]
    best: KeepSet
    others: list[KeepSet]
    left_out: list[str]
    season: str
    source: str | None = None
    """Whose projections the numbers come from."""
    stands_in_for: str | None = None
    unread: bool = False
    """With ``stands_in_for``: the newer season could not be read."""
    research: bool = False
    """Whether researched findings were applied on top of the projections."""
    rounds: int | None = None


class FoundPlayer(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None


def _league_of(league: KeeperLeague) -> League:
    try:
        return League(
            teams=league.teams,
            lineup=league.lineup if league.slots is None else quarterbacks_of(league.slots),
            scoring=league.scoring,
            bench=league.bench,
            te_premium=league.te_premium,
            kicker=league.kicker,
            flex=league.flex,
            slots=None
            if league.slots is None
            else tuple(sorted((s, n) for s, n in league.slots.items() if n)),
            pass_td=league.pass_td,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def get_advice(request: Request) -> AdviceService:
    service: AdviceService = request.app.state.advice
    return service


KEEPER_WAITING = 3
"""Calculations one account may have running or waiting."""


def _turns(request: Request) -> Turns:
    turns: Turns | None = getattr(request.app.state, "keeper_turns", None)
    if turns is None:
        turns = request.app.state.keeper_turns = Turns(at_once=2, per_account=KEEPER_WAITING)
    return turns


async def _inputs(advice: AdviceService) -> Inputs:
    try:
        return await advice.season_inputs()
    except AdviceNotSetUpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AdviceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ProjectionsUnavailableError as exc:
        raise HTTPException(
            status_code=503, detail=str(exc), headers={"Retry-After": "60"}
        ) from exc
    except AdviceBusyError as exc:
        raise HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "2"}) from exc


@router.post("/keepers", response_model=KeeperPlanOut)
@counts_as(Feature.KEEPERS)
async def keeper_plan(
    request: Request, body: KeeperRequest, advice: Annotated[AdviceService, Depends(get_advice)]
) -> KeeperPlanOut:
    """Which of these players to keep: each one's surplus (what he brings over the pick
    or the money he costs) and the best set together. Snake players cost a round,
    auction players a price."""
    inputs = await _inputs(advice)
    format_ = body.league
    league = _league_of(format_)
    board = inputs.store.board(inputs.payload, league.scoring_settings)
    if not board.baselines:
        raise HTTPException(status_code=409, detail="there are no projections to compare on yet")
    places = {
        f"sleeper:{pid}": place
        for pid, place in listed_places(inputs.payload.rows, league.adp_key).items()
    }
    findings = inputs.researched.findings if inputs.researched is not None else ()
    settings = KeeperSettings(max_keepers=format_.max_keepers)
    # Candidates arrive as Sleeper ids; baselines are keyed by player key.
    candidates = [c.model_copy(update={"player_id": _key(c.player_id)}) for c in body.candidates]
    try:
        plan = await _turns(request).run(
            _caller_key(request),
            _run,
            format_,
            league,
            candidates,
            board.baselines,
            places,
            findings,
            settings,
        )
    except TooManyWaiting:
        raise HTTPException(
            status_code=429,
            detail="You have several keeper calculations going already. Try again in a moment.",
            headers={"Retry-After": "5"},
        ) from None
    except KeeperError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return KeeperPlanOut(
        unit=plan.unit,
        options=[_plain(o) for o in plan.options],
        best=_plain_set(plan.best),
        others=[_plain_set(s) for s in plan.others],
        left_out=[_plain_text(t) for t in plan.left_out],
        season=inputs.payload.season,
        source=board.source,
        stands_in_for=(
            inputs.payload.season if inputs.payload.season != advice.upcoming_season() else None
        ),
        unread=inputs.payload.unread,
        research=inputs.researched is not None and bool(inputs.researched.findings),
        rounds=league.rounds if format_.draft_type != "auction" else None,
    )


def _key(player_id: str) -> str:
    return player_id if player_id.startswith("sleeper:") else f"sleeper:{player_id}"


def _plain(option: KeeperOption) -> KeeperOption:
    return option.model_copy(update={"player_id": option.player_id.removeprefix("sleeper:")})


def _plain_set(keep: KeepSet) -> KeepSet:
    return KeepSet(players=tuple(p.removeprefix("sleeper:") for p in keep.players), gain=keep.gain)


def _plain_text(text: str) -> str:
    return text.removeprefix("sleeper:")


def _run(
    format_: KeeperLeague,
    league: League,
    candidates: list[KeeperCandidate],
    baselines: Sequence[Baseline],
    places: dict[str, float],
    findings: Sequence[Finding],
    settings: KeeperSettings,
) -> KeeperPlan:
    if format_.draft_type == "auction":
        return plan_auction(
            candidates,
            baselines,
            league.roster,
            teams=format_.teams,
            budget=format_.budget,
            places=places,
            findings=findings,
            settings=settings,
        )
    return plan_snake(
        candidates,
        baselines,
        league.roster,
        teams=format_.teams,
        rounds=min(league.rounds, MAX_ROUNDS),
        slot=format_.slot,
        places=places,
        findings=findings,
        settings=settings,
        draft_type=DraftType.LINEAR if format_.draft_type == "linear" else DraftType.SNAKE,
        reversal_round=format_.reversal_round,
    )


@router.get("/keepers/players", response_model=list[FoundPlayer])
@counts_as(Feature.KEEPERS)
async def find_players(
    q: Annotated[str, Query(min_length=MIN_SEARCH, max_length=40)],
    advice: Annotated[AdviceService, Depends(get_advice)],
) -> list[FoundPlayer]:
    """Players whose name has ``q`` in it, the most projected first."""
    inputs = await _inputs(advice)
    board = inputs.store.board(inputs.payload, League().scoring_settings)
    needle = q.strip().lower()
    found = [b for b in board.baselines if needle in b.name.lower()]
    found.sort(key=lambda b: (-b.points, b.name))
    return [
        FoundPlayer(
            player_id=b.player_id.removeprefix("sleeper:"),
            name=b.name,
            position=b.position.value if b.position else None,
            team=b.nfl_team,
        )
        for b in found[:MAX_FOUND]
    ]


class ReadPlayer(DomainModel):
    """One of your players as read from the league, with what he would cost."""

    player_id: str
    name: str | None
    position: str | None
    team: str | None
    points: float | None
    """This season's projected points in the league's scoring (``None``: not projected)."""
    round: int | None = None
    price: int | None = None
    drafted: bool
    """Whether he was drafted last season; a player who wasn't has no cost filled in."""


class LeagueReadOut(DomainModel):
    league: LeagueFormat
    league_name: str | None = None
    """The league's name on Sleeper (``None``: it has none)."""
    players: list[ReadPlayer]
    """Your players, the most projected first (at most :data:`MAX_READ`)."""
    cost_season: str | None
    """The season of the draft the costs come from (``None``: no finished draft found)."""
    rounds_earlier: int


def get_sleeper_client(request: Request) -> SleeperClient:
    client: SleeperClient = request.app.state.sleeper_client
    return client


@router.get(
    "/keepers/sleeper/{league_id}",
    response_model=LeagueReadOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.KEEPERS)
async def read_sleeper_league(
    league_id: SleeperIdPath,
    user: Annotated[str, Query(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_]+$")],
    advice: Annotated[AdviceService, Depends(get_advice)],
    client: Annotated[SleeperClient, Depends(get_sleeper_client)],
    rounds_earlier: Annotated[int, Query(alias="roundsEarlier", ge=0, le=5)] = 0,
) -> LeagueReadOut:
    """A Sleeper keeper league read for the calculator: its format, your players and
    each one's cost by the rule most leagues use (last season's round, less
    ``roundsEarlier``; last season's price in an auction). Nothing is kept."""
    try:
        read = await read_league(client, league_id, user, rounds_earlier)
    except NotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail="That Sleeper league or username wasn't found. Check the link and the name.",
        ) from exc
    except NotYourLeagueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail=f"Unexpected data from Sleeper: {exc}") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail=f"Sleeper is unavailable: {exc}") from exc
    return LeagueReadOut(
        league=read.format,
        league_name=read.name,
        players=await read_players(advice, read.format, read.candidates),
        cost_season=read.cost_season,
        rounds_earlier=read.rounds_earlier,
    )


async def read_players(
    advice: AdviceService, fmt: LeagueFormat, candidates: Sequence[ReadCandidate]
) -> list[ReadPlayer]:
    """A league's players with this season's numbers in its scoring, best first."""
    inputs = await _inputs(advice)
    league = _league_of(
        KeeperLeague(
            teams=fmt.teams,
            lineup=fmt.lineup,
            scoring=fmt.scoring,
            bench=fmt.bench,
            flex=fmt.flex,
            te_premium=fmt.te_premium,
            kicker=fmt.kicker,
        )
    )
    board = inputs.store.board(inputs.payload, league.scoring_settings)
    known = {b.player_id.removeprefix("sleeper:"): b for b in board.baselines}
    players = []
    for candidate in candidates:
        found = known.get(candidate.player_id)
        players.append(
            ReadPlayer(
                player_id=candidate.player_id,
                name=found.name if found else None,
                position=found.position.value if found and found.position else None,
                team=found.nfl_team if found else None,
                points=round(found.points, 1) if found else None,
                round=candidate.round,
                price=candidate.price,
                drafted=candidate.drafted,
            )
        )
    players.sort(key=lambda p: -(p.points if p.points is not None else -1.0))
    return players[:MAX_READ]
