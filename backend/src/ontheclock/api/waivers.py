"""This week's lineup and waiver moves for one team (docs/WAIVERS.md). Read-only: it
never submits a claim, and every answer says how old its data is.

* ``GET /api/v1/sleeper/leagues/{league_id}/waivers?user=``: a live Sleeper league,
  read by the server.
* ``POST /api/v1/espn/leagues/{league_id}/waivers``: an ESPN league from the snapshot
  the extension read with the person's login; the answer is kept (in memory) so that
  ``GET /api/v1/espn/leagues`` and ``GET /api/v1/espn/leagues/{league_id}/waivers``
  show it on the League page."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request

from ontheclock.account_data import forget_if_deleted
from ontheclock.accounts import Account
from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.espn import _body, _parse
from ontheclock.api.security import Caller, limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.waivers.espn import EspnWaiverSnapshot, espn_advice
from ontheclock.waivers.espn_store import EspnWaiverStore
from ontheclock.waivers.live import LiveAdvice, LivePlayer
from ontheclock.waivers.service import LeagueNotReadyError, WaiverService
from ontheclock.waivers.startsit import StartSit

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class WaiverPlayer(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    injury: str | None
    projected: float
    """Projected points this week, in the league's scoring."""
    per_game: float
    updated_at: datetime | None = None
    """When Sleeper last updated his projection for this week (the age of the news
    behind a suggestion about him); ``None`` when not given (ESPN)."""


class WaiverMove(DomainModel):
    add: WaiverPlayer
    drop: WaiverPlayer | None
    gain: float
    """Expected points added over the next four weeks (this week counting most)."""
    bid: int | None


class WaiverTrend(DomainModel):
    """A player being added fast across Sleeper who is free in this league."""

    player: WaiverPlayer
    adds: int
    """Adds across Sleeper leagues in the last day (data from Sleeper)."""
    gain: float
    """What adding him, dropping ``drop``, is worth to this roster (may be below 0)."""
    drop: WaiverPlayer | None
    worth_claim: bool
    """Whether the gain clears the helper's floor for a move (the page says so)."""


class StartSitCall(DomainModel):
    """One advised starter and what sitting him would cost."""

    player_id: str
    margin: float
    """Points the lineup loses without him, projected."""
    instead: str | None
    """Who comes into the lineup if he sits (a roster player's id); ``None``: nobody can."""
    close: bool
    """Whether the margin is within what one week's projection error can flip."""


class WaiverStartSit(DomainModel):
    """This week's lineup advice (docs/WAIVERS.md); player ids are the roster's."""

    starters: list[str]
    """The advised lineup, best projected first."""
    total: float
    set_lineup: list[str] | None
    """Who is in the starting slots now; ``None`` when the platform didn't say."""
    set_total: float | None
    start: list[str]
    """Players to move into the lineup."""
    sit: list[str]
    """Players to take out of it."""
    gain: float
    """Projected points the changes add (0 when the lineup set is as good)."""
    confident: bool
    """Whether the gain is big enough to follow plainly; smaller changes did not beat
    managers' own lineups on past seasons (docs/WAIVERS.md)."""
    calls: list[StartSitCall]
    """Every advised starter, closest call first."""

    @classmethod
    def of(cls, plan: StartSit) -> WaiverStartSit:
        return cls(
            starters=list(plan.starters),
            total=round(plan.total, 1),
            set_lineup=None if plan.set_lineup is None else list(plan.set_lineup),
            set_total=None if plan.set_total is None else round(plan.set_total, 1),
            start=list(plan.start),
            sit=list(plan.sit),
            gain=round(plan.gain, 1),
            confident=plan.confident,
            calls=[
                StartSitCall(
                    player_id=c.player, margin=round(c.margin, 1), instead=c.instead, close=c.close
                )
                for c in plan.calls
            ],
        )


class WaiverAdvice(DomainModel):
    week: int
    starters: list[str]
    roster: list[WaiverPlayer]
    moves: list[WaiverMove]
    """In order: each move assumes the ones before it were made."""
    budget_left: int | None
    projections_at: datetime | None
    """When this week's projections (and the injury news in them) were read."""
    trending: list[WaiverTrend]
    """Most added first; empty when Sleeper's trending list couldn't be read."""
    trending_at: datetime | None
    news_window: str | None = None
    """``waiver run`` or ``game day`` when news moves fast and the server reads it
    more often; ``None`` otherwise."""
    refresh_seconds: int | None = None
    """How old this week's projections may get before the server reads them again:
    the page can ask again after this long. ``None`` for ESPN (the extension sends)."""
    start_sit: WaiverStartSit | None = None

    @classmethod
    def of(cls, advice: LiveAdvice) -> WaiverAdvice:
        return cls(
            week=advice.week,
            starters=list(advice.starters),
            roster=[_player(p) for p in advice.roster],
            moves=[
                WaiverMove(
                    add=_player(m.add),
                    drop=None if m.drop is None else _player(m.drop),
                    gain=round(m.gain, 1),
                    bid=m.bid,
                )
                for m in advice.moves
            ],
            budget_left=advice.budget_left,
            projections_at=advice.projections_at,
            trending=[
                WaiverTrend(
                    player=_player(t.player),
                    adds=t.adds,
                    gain=round(t.gain, 1),
                    drop=None if t.drop is None else _player(t.drop),
                    worth_claim=t.worth_claim,
                )
                for t in advice.trending
            ],
            trending_at=advice.trending_at,
            news_window=advice.news_window,
            refresh_seconds=advice.refresh_seconds,
            start_sit=None if advice.start_sit is None else WaiverStartSit.of(advice.start_sit),
        )


def _player(p: LivePlayer) -> WaiverPlayer:
    return WaiverPlayer(
        player_id=p.player_id,
        name=p.name,
        position=None if p.position is None else p.position.value,
        team=p.team,
        injury=p.injury,
        projected=round(p.this_week, 1),
        per_game=round(p.per_game, 1),
        updated_at=p.updated_at,
    )


def get_waivers(request: Request) -> WaiverService:
    service: WaiverService | None = getattr(request.app.state, "waivers", None)
    if service is None:
        service = WaiverService(request.app.state.sleeper_client)
        request.app.state.waivers = service
    return service


@router.get("/sleeper/leagues/{league_id}/waivers", response_model=WaiverAdvice)
async def league_waivers(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    user: Annotated[str, Query(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username")],
    service: Annotated[WaiverService, Depends(get_waivers)],
    refresh: Annotated[
        bool, Query(description="read this week's news again (if a minute old)")
    ] = False,
) -> WaiverAdvice:
    try:
        return WaiverAdvice.of(await service.advice(league_id, user, refresh=refresh))
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LeagueNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


# ---------------------------------------------------------------------------- ESPN

MAX_SNAPSHOT_BYTES = 1_000_000
"""A 12-team league with 200 free agents trims to about 60 KB."""


class EspnLeagueKept(DomainModel):
    league_id: str
    season: int
    read_at: datetime
    """When the extension last read the league on ESPN."""


def get_espn_store_of(app: FastAPI) -> EspnWaiverStore:
    store: EspnWaiverStore | None = getattr(app.state, "espn_waivers", None)
    if store is None:
        store = EspnWaiverStore()
        app.state.espn_waivers = store
    return store


def get_espn_store(request: Request) -> EspnWaiverStore:
    return get_espn_store_of(request.app)


def _caller_account(request: Request) -> Account | None:
    caller = getattr(request.state, "caller", None)
    return caller.account if isinstance(caller, Caller) else None


def _caller_key(request: Request) -> str:
    caller = getattr(request.state, "caller", None)
    return caller.key if isinstance(caller, Caller) else "local"


EspnLeagueId = Annotated[str, Path(pattern=r"^\d{1,12}$")]


@router.post("/espn/leagues/{league_id}/waivers", response_model=WaiverAdvice)
async def espn_waivers_from_snapshot(
    request: Request,
    league_id: EspnLeagueId,
    store: Annotated[EspnWaiverStore, Depends(get_espn_store)],
) -> WaiverAdvice:
    """Advice from a league snapshot the extension read on ESPN (docs/WAIVERS.md); the
    answer is also kept for the League page."""
    snapshot = _parse(EspnWaiverSnapshot, await _body(request, MAX_SNAPSHOT_BYTES))
    read_at = datetime.now(UTC)
    # Off the event loop: a big league takes a fair part of a second (docs/WAIVERS.md).
    advice = await asyncio.to_thread(espn_advice, snapshot, read_at)
    store.put(_caller_key(request), league_id, snapshot.season, advice, read_at)
    await forget_if_deleted(request.app, _caller_account(request))
    return WaiverAdvice.of(advice)


@router.get("/espn/leagues", response_model=list[EspnLeagueKept])
def espn_leagues_kept(
    request: Request, store: Annotated[EspnWaiverStore, Depends(get_espn_store)]
) -> list[EspnLeagueKept]:
    """The ESPN leagues the extension sent for this person, most recent first."""
    return [
        EspnLeagueKept(league_id=k.league_id, season=k.season, read_at=k.read_at)
        for k in store.leagues(_caller_key(request))
    ]


@router.get("/espn/leagues/{league_id}/waivers", response_model=WaiverAdvice)
def espn_waivers_kept(
    request: Request,
    league_id: EspnLeagueId,
    store: Annotated[EspnWaiverStore, Depends(get_espn_store)],
) -> WaiverAdvice:
    kept = store.get(_caller_key(request), league_id)
    if kept is None:
        raise HTTPException(
            status_code=404,
            detail="No ESPN read of this league yet: open the league on ESPN with the extension.",
        )
    return WaiverAdvice.of(kept.advice)
