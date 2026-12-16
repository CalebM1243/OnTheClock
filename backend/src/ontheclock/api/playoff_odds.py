"""Playoff and title odds week by week (docs/PLAYOFF_ODDS.md). Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/playoff-odds``: a Sleeper league, read by
  the server.
* ``GET /api/v1/espn/leagues/{league_id}/playoff-odds``: an ESPN league, worked out when
  the extension last sent the league's history (with its games) and kept in memory.

The odds after each played week use only what was known after that week.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import _caller_key
from ontheclock.domain.models import DomainModel
from ontheclock.playoffodds.convert import NotASeasonError
from ontheclock.playoffodds.espn import EspnGame, espn_games
from ontheclock.playoffodds.service import (
    MAX_NAME,
    OddsNotReadyError,
    OddsReport,
    OddsService,
    report_of_games,
)
from ontheclock.playoffodds.store import OddsStore

log = logging.getLogger(__name__)
ESPN_SIMULATIONS = 300
ESPN_DEFAULT_REGULAR_WEEKS = 14

router = APIRouter(
    prefix="/api/v1",
    tags=["playoff-odds"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class OddsTeamOut(DomainModel):
    team: int
    playoffs: list[float]
    """Chance of making the playoffs after each week in ``weeks``."""
    title: list[float]
    """Chance of winning the title after each week in ``weeks``."""


class OddsSwingOut(DomainModel):
    team: int
    week: int
    change: float
    """Playoff odds after ``week`` minus after the week before (a fraction)."""


class PlayoffOdds(DomainModel):
    weeks: list[int]
    teams: list[OddsTeamOut]
    playoff_teams: int
    regular_weeks: int
    in_season: bool
    swings: list[OddsSwingOut]
    mine: int | None
    """The named user's team, when found in the league."""
    read_at: datetime
    team_names: dict[str, str]
    """Team id -> the name its manager gave it; teams left out have none (show "Team N")."""

    @classmethod
    def of(cls, report: OddsReport, mine: int | None) -> PlayoffOdds:
        return cls(
            weeks=list(report.weeks),
            teams=[
                OddsTeamOut(team=t.team, playoffs=list(t.playoffs), title=list(t.title))
                for t in report.teams
            ],
            playoff_teams=report.playoff_teams,
            regular_weeks=report.regular_weeks,
            in_season=report.in_season,
            swings=[OddsSwingOut(team=t, week=w, change=c) for t, w, c in report.swings],
            mine=mine,
            read_at=report.read_at,
            team_names={str(t): n for t, n in report.team_names.items()},
        )


def get_service(request: Request) -> OddsService:
    service: OddsService | None = getattr(request.app.state, "playoff_odds", None)
    if service is None:
        service = OddsService(request.app.state.sleeper_client)
        request.app.state.playoff_odds = service
    return service


@router.get("/sleeper/leagues/{league_id}/playoff-odds", response_model=PlayoffOdds)
async def sleeper_playoff_odds(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[OddsService, Depends(get_service)],
    user: Annotated[
        str | None,
        Query(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username, to find your team"),
    ] = None,
) -> PlayoffOdds:
    try:
        report, mine = await service.report(league_id, user)
        return PlayoffOdds.of(report, mine)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OddsNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


# ---------------------------------------------------------------------------- ESPN


def get_odds_store_of(app: FastAPI) -> OddsStore:
    store: OddsStore | None = getattr(app.state, "espn_playoff_odds", None)
    if store is None:
        store = OddsStore()
        app.state.espn_playoff_odds = store
    return store


def get_odds_store(request: Request) -> OddsStore:
    return get_odds_store_of(request.app)


def espn_report(snapshot: Any, now: datetime) -> OddsReport | None:
    """The weekly odds of an ESPN history snapshot, or ``None`` when it carries no games
    (an extension from before the schedule read) or can't make a season. ``snapshot``:
    the history the extension sent (``games``, ``weeks``, ``regular_weeks``,
    ``playoff_teams``)."""
    raw_games: Sequence[Any] = getattr(snapshot, "games", None) or ()
    if not raw_games:
        return None
    games = [EspnGame(g.week, g.home, g.away, g.home_score, g.away_score) for g in raw_games]
    finished = max((w.week for w in snapshot.weeks), default=0)
    teams = {t.id for w in snapshot.weeks for t in w.teams}
    regular = getattr(snapshot, "regular_weeks", None) or ESPN_DEFAULT_REGULAR_WEEKS
    try:
        season_games, done, ids = espn_games(
            games,
            teams=sorted(teams),
            finished=finished,
            regular_weeks=regular,
            playoff_teams=getattr(snapshot, "playoff_teams", None),
        )
        report = report_of_games(season_games, done, ids, start=1, sims=ESPN_SIMULATIONS, now=now)
        return replace(report, team_names=_espn_names(snapshot, ids))
    except (NotASeasonError, OddsNotReadyError, ValueError) as exc:
        log.info("ESPN history makes no playoff odds: %s", exc)
        return None


def _espn_names(snapshot: Any, ids: Sequence[int]) -> dict[int, str]:
    """The names of the teams in the odds, as the history's team list gives them."""
    named = {t.id: t.name.strip() for t in getattr(snapshot, "teams", None) or ()}
    return {i: named[i][:MAX_NAME] for i in ids if named.get(i)}


def keep_espn_odds(
    app: FastAPI, caller: str, league_id: str, season: int, report: OddsReport | None
) -> None:
    """Keep the odds worked out from a history the extension just sent."""
    if report is not None:
        get_odds_store_of(app).put(caller, league_id, season, report)


@router.get("/espn/leagues/{league_id}/playoff-odds", response_model=PlayoffOdds)
def espn_playoff_odds(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,12}$")],
    store: Annotated[OddsStore, Depends(get_odds_store)],
    team: Annotated[int | None, Query(ge=0, le=1000, description="your ESPN team id")] = None,
) -> PlayoffOdds:
    kept = store.get(_caller_key(request), league_id)
    if kept is None:
        raise HTTPException(
            status_code=404,
            detail="No ESPN schedule read for this league yet: open it on ESPN with the extension.",
        )
    mine = team if team is not None and any(t.team == team for t in kept.report.teams) else None
    return PlayoffOdds.of(kept.report, mine)
