"""A league's rules in plain words (:mod:`ontheclock.league_rules`). Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/rules``
* ``GET /api/v1/espn/leagues/{league_id}/rules``

Sleeper's league is read as every page reads it. For ESPN only what the extension's last
read holds is told, with that read's time, however old. No names are in the answer."""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from ontheclock import league_facts
from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.espn.mapping import map_position_limits, map_roster
from ontheclock.api.security import client_address, limit_client, require_token
from ontheclock.api.swap import SleeperLeagueId
from ontheclock.api.waivers import (
    EspnLeagueId,
    get_waivers,
    last_read_of,
    league_place,
)
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.league_rules import Facts, different, rules
from ontheclock.usage.features import LOOKUP_PAGE, not_counted
from ontheclock.waivers.service import WaiverService

router = APIRouter(
    prefix="/api/v1",
    tags=["league"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class RuleRow(DomainModel):
    label: str
    value: str


class RuleGroup(DomainModel):
    title: str
    rows: list[RuleRow]
    closed: bool
    """Long and rarely wanted: shown folded."""


class LeagueRulesAnswer(DomainModel):
    different: list[str]
    """What sets the league apart from most, at most four."""
    groups: list[RuleGroup]
    partial: bool
    """The platform doesn't send everything, so a rule may be missing."""
    best_ball: bool
    read_at: datetime | None
    """When the extension read the league; ``None`` for Sleeper, read now."""


def _answer(facts: Facts, *, partial: bool, read_at: datetime | None) -> LeagueRulesAnswer:
    return LeagueRulesAnswer(
        different=different(facts),
        groups=[RuleGroup.model_validate(asdict(group)) for group in rules(facts)],
        partial=partial,
        best_ball=facts.best_ball,
        read_at=read_at,
    )


@router.get(
    "/sleeper/leagues/{league_id}/rules",
    response_model=LeagueRulesAnswer,
    dependencies=[Depends(league_place)],
)
@not_counted(LOOKUP_PAGE)
async def sleeper_league_rules(
    league_id: SleeperLeagueId,
    service: Annotated[WaiverService, Depends(get_waivers)],
) -> LeagueRulesAnswer:
    """This Sleeper league's lineup, scoring, pickups, trades and season."""
    try:
        league = await service.client.get_raw(f"/league/{league_id}")
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
    if not isinstance(league, dict):
        raise HTTPException(status_code=404, detail="Sleeper has no league with that id.")
    return _answer(league_facts.sleeper_facts(league), partial=False, read_at=None)


@router.get(
    "/espn/leagues/{league_id}/rules",
    response_model=LeagueRulesAnswer,
    dependencies=[restored(Kind.WAIVERS), restored(Kind.PRACTICE)],
)
@not_counted(LOOKUP_PAGE)
async def espn_league_rules(request: Request, league_id: EspnLeagueId) -> LeagueRulesAnswer:
    """As :func:`sleeper_league_rules`, from the extension's last read of an ESPN league."""
    kept = await last_read_of(request, league_id)
    if kept is None or kept.snapshot is None:
        raise HTTPException(
            status_code=404,
            detail="No ESPN read of this league yet: open the league on ESPN with the extension.",
        )
    facts = league_facts.espn_facts(kept.snapshot, kept.read_at)
    facts = replace(facts, position_limits=_espn_limits(request, league_id, kept.snapshot.season))
    return _answer(facts, partial=True, read_at=kept.read_at)


def _espn_limits(request: Request, league_id: str, season: int) -> dict[str, int]:
    """The weekly read doesn't carry ESPN's position limits; the league page's copy,
    sent for practice drafts, does. Without one of this season there is no row."""
    drafts = request.app.state.practice_drafts
    page = drafts.espn_leagues.get(client_address(request), league_id)
    if page is None or page.season != season:
        return {}
    try:
        roster = map_roster(page.league)
    except UnexpectedPayloadError:
        return {}
    return {str(k): n for k, n in map_position_limits(page.league, roster.size).items()}
