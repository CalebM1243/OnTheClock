"""Sell-high and buy-low flags on a live Sleeper league (issue #315, docs/WAIVERS.md).
Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/regression?user=``: your players likely
  to score less from here on than their points so far (sell high), and rivals' players
  likely to score more (buy low), each with the numbers behind it and what the flags
  were measured to gain.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.security import limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.inseason.store import CaptureStore
from ontheclock.waivers.live_form import WeeklyStatsStore
from ontheclock.waivers.regression import FLAG_GAP, MEASURED, FlagKind
from ontheclock.waivers.regression_service import (
    RegressionCard,
    RegressionService,
)
from ontheclock.waivers.service import LeagueNotReadyError

router = APIRouter(
    prefix="/api/v1",
    tags=["regression"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class RegressionFlagOut(DomainModel):
    kind: Literal["sell", "buy"]
    player_id: str
    name: str
    position: str
    nfl_team: str | None
    team: int
    """The roster holding him: yours for a sell, a rival's for a buy."""
    team_name: str
    games: int
    points_per_game: float
    """Points per game so far, in the league's scoring."""
    form_per_game: float
    """The form estimate for a game from here on."""
    rest_of_season: float
    """The gap over the regular-season weeks left, if he plays them all."""


class RegressionMeasuredOut(DomainModel):
    """What acting on a flag of this kind gained in the measurement (issue #315)."""

    edge_low: float
    """Points per game gained over a same-priced player, in the weaker season."""
    edge_high: float
    hit: float
    """Share of flagged players who moved the flagged way, both seasons averaged."""


class RegressionCardOut(DomainModel):
    week: int
    weeks_left: int
    trade_deadline: int | None
    past_deadline: bool
    prior: Literal["preseason", "current"]
    """``current``: no preseason projection was kept, so Sleeper's current one stands
    in; the measurement used the preseason one."""
    gap: float
    """Points per game between the two prices that make a flag."""
    sell: list[RegressionFlagOut]
    buy: list[RegressionFlagOut]
    measured: dict[Literal["sell", "buy"], RegressionMeasuredOut]
    read_at: datetime

    @classmethod
    def of(cls, card: RegressionCard) -> RegressionCardOut:
        flags = [
            RegressionFlagOut(
                kind=f.kind.value,
                player_id=f.player_id,
                name=card.players[f.player_id].name,
                position=f.position.value,
                nfl_team=card.players[f.player_id].team,
                team=f.team,
                team_name=card.teams.get(f.team) or f"Team {f.team}",
                games=f.games,
                points_per_game=round(f.points_per_game, 1),
                form_per_game=round(f.form_per_game, 1),
                rest_of_season=round(f.gap * card.weeks_left, 1),
            )
            for f in card.flags
        ]
        deadline = card.trade_deadline
        return cls(
            week=card.week,
            weeks_left=card.weeks_left,
            trade_deadline=deadline,
            past_deadline=deadline is not None and card.week > deadline,
            prior=card.prior.value,
            gap=FLAG_GAP,
            sell=[f for f in flags if f.kind == FlagKind.SELL.value],
            buy=[f for f in flags if f.kind == FlagKind.BUY.value],
            measured={
                k.value: RegressionMeasuredOut(
                    edge_low=min(m.edge_2025, m.edge_2026),
                    edge_high=max(m.edge_2025, m.edge_2026),
                    hit=round(m.hit, 2),
                )
                for k, m in MEASURED.items()
            },
            read_at=card.read_at,
        )


def _captures(app: FastAPI) -> CaptureStore | None:
    loop = getattr(app.state, "captures", None)
    store = getattr(loop, "store", None)
    return store if isinstance(store, CaptureStore) else None


def get_service(request: Request) -> RegressionService:
    service: RegressionService | None = getattr(request.app.state, "regression", None)
    if service is None:
        client = request.app.state.sleeper_client
        weekly: WeeklyStatsStore | None = getattr(request.app.state, "weekly_stats", None)
        if weekly is None:
            weekly = WeeklyStatsStore(client)
            request.app.state.weekly_stats = weekly
        app = request.app
        service = RegressionService(client, weekly, lambda: _captures(app))
        request.app.state.regression = service
    return service


@router.get("/sleeper/leagues/{league_id}/regression", response_model=RegressionCardOut)
async def league_regression(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    user: Annotated[str, Query(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username")],
    service: Annotated[RegressionService, Depends(get_service)],
) -> RegressionCardOut:
    try:
        return RegressionCardOut.of(await service.card(league_id, user))
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LeagueNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
