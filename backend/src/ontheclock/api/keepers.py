"""The keeper calculator (docs/KEEPERS.md). Read-only; it keeps nothing.

* ``POST /api/v1/keepers``: a league's format and the players it may keep, with what
  each costs; answers each one's surplus against the pick or price it costs and the
  best set to keep together.
* ``GET /api/v1/keepers/players?q=``: finds players by name for the page's list.

The league is described by its format alone (teams, lineup, scoring, bench): the
numbers come from the same projections and ADP lists as the draft advice.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from ontheclock.adapters.sleeper.projections import listed_places
from ontheclock.api.security import limit_client, require_token
from ontheclock.domain.models import DomainModel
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
from ontheclock.sanity.leagues import League
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceNotSetUpError,
    AdviceService,
    Inputs,
    ProjectionsUnavailableError,
)
from ontheclock.valuation.findings import Finding
from ontheclock.valuation.value import Baseline

router = APIRouter(
    prefix="/api/v1",
    tags=["keepers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)
MAX_FOUND = 12
MIN_SEARCH = 2


class KeeperLeague(DomainModel):
    """The league's format: enough to read its lineup, scoring and ADP list."""

    teams: int = Field(default=12, ge=2, le=MAX_TEAMS)
    lineup: Literal["1qb", "sf", "2qb"] = "1qb"
    scoring: Literal["ppr", "half", "std"] = "ppr"
    bench: int = Field(default=6, ge=0, le=30)
    flex: int = Field(default=1, ge=0, le=3)
    te_premium: float = Field(default=0.0, ge=0, le=2)
    kicker: bool = True
    draft_type: Literal["snake", "auction"] = "snake"
    slot: int | None = Field(default=None, ge=1, le=MAX_TEAMS)
    """Your place in the first round of a snake draft (unknown: the middle)."""
    budget: int = Field(default=200, ge=1, le=MAX_BUDGET)
    """Each team's money in an auction."""
    max_keepers: int = Field(default=3, ge=1, le=MAX_KEEPERS)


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
            lineup=league.lineup,
            scoring=league.scoring,
            bench=league.bench,
            te_premium=league.te_premium,
            kicker=league.kicker,
            flex=league.flex,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def get_advice(request: Request) -> AdviceService:
    service: AdviceService = request.app.state.advice
    return service


def _slot(request: Request) -> asyncio.Semaphore:
    slot: asyncio.Semaphore | None = getattr(request.app.state, "keeper_slot", None)
    if slot is None:
        slot = asyncio.Semaphore(2)
        request.app.state.keeper_slot = slot
    return slot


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
        async with _slot(request):
            plan = await asyncio.to_thread(
                _run, format_, league, candidates, board.baselines, places, findings, settings
            )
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
        research=inputs.researched is not None and bool(inputs.researched.findings),
        rounds=league.rounds if format_.draft_type == "snake" else None,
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
    )


@router.get("/keepers/players", response_model=list[FoundPlayer])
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
