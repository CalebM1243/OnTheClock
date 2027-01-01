"""A league's rules in plain words (:mod:`ontheclock.league_rules`). Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/rules``
* ``GET /api/v1/espn/leagues/{league_id}/rules``

Sleeper's league is read as every page reads it. For ESPN only what the extension's last
read holds is told, with that read's time, however old. No person's name is in the answer."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request

from ontheclock import league_facts
from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.espn.mapping import map_position_limits, map_roster
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.api.security import client_address, limit_client, require_token
from ontheclock.api.swap import SleeperLeagueId
from ontheclock.api.waivers import (
    MAX_LEAGUE_NAME,
    EspnLeagueId,
    Lines,
    get_waivers,
    last_read_of,
    league_place,
)
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.league_rules import Facts, different, rules
from ontheclock.practice.espn import espn_draft_date
from ontheclock.season_dates import SeasonDate, espn_dates, sleeper_dates, week_ends
from ontheclock.usage.features import LOOKUP_PAGE, not_counted
from ontheclock.waivers.matchup import GameLines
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


class DateRow(DomainModel):
    """One of the season's dates (:class:`ontheclock.season_dates.SeasonDate`)."""

    key: str
    label: str
    at: datetime | None
    first_week: int | None
    last_week: int | None
    week_ends: datetime | None
    note: str | None


class LeagueRulesAnswer(DomainModel):
    different: list[str]
    """What sets the league apart from most, at most four."""
    groups: list[RuleGroup]
    partial: bool
    """The platform doesn't send everything, so a rule may be missing."""
    best_ball: bool
    read_at: datetime | None
    """When the extension read the league; ``None`` for Sleeper, read now."""
    dates: list[DateRow]
    season: int | None
    league_name: str | None


@dataclass(frozen=True)
class _Season:
    dates: list[SeasonDate]
    year: int | None
    league_name: str | None


def _answer(
    facts: Facts, season: _Season, *, partial: bool, read_at: datetime | None
) -> LeagueRulesAnswer:
    return LeagueRulesAnswer(
        different=different(facts),
        groups=[RuleGroup.model_validate(asdict(group)) for group in rules(facts)],
        partial=partial,
        best_ball=facts.best_ball,
        read_at=read_at,
        dates=[DateRow.model_validate(asdict(row)) for row in season.dates],
        season=season.year,
        league_name=season.league_name,
    )


async def _ends(lines: GameLines, year: int | None) -> dict[int, datetime]:
    """Empty when the schedule can't be had: a week is then said without its date."""
    return {} if year is None else week_ends(await lines.season_games(year))


async def _draft_start(service: WaiverService, draft_id: object) -> int | None:
    """The draft's start time; never a reason to fail the page."""
    if not isinstance(draft_id, str) or not draft_id.isdecimal():
        return None
    try:
        return (await service.client.get_draft(draft_id)).start_time
    except (NotFoundError, UnexpectedPayloadError, PlatformUnavailableError):
        return None


def _name(value: object) -> str | None:
    return value.strip()[:MAX_LEAGUE_NAME] or None if isinstance(value, str) else None


async def _sleeper_season(
    service: WaiverService, lines: GameLines, league: dict[str, Any]
) -> _Season:
    text = str(league.get("season") or "")
    year = int(text) if text.isdecimal() and len(text) == 4 else None
    draft_ms = await _draft_start(service, league.get("draft_id"))
    dates = sleeper_dates(league, draft_ms, await _ends(lines, year))
    return _Season(dates, year, _name(league.get("name")))


@router.get(
    "/sleeper/leagues/{league_id}/rules",
    response_model=LeagueRulesAnswer,
    dependencies=[Depends(league_place)],
)
@not_counted(LOOKUP_PAGE)
async def sleeper_league_rules(
    league_id: SleeperLeagueId,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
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
    season = await _sleeper_season(service, lines, league)
    return _answer(league_facts.sleeper_facts(league), season, partial=False, read_at=None)


@router.get(
    "/espn/leagues/{league_id}/rules",
    response_model=LeagueRulesAnswer,
    dependencies=[restored(Kind.WAIVERS), restored(Kind.PRACTICE)],
)
@not_counted(LOOKUP_PAGE)
async def espn_league_rules(
    request: Request, league_id: EspnLeagueId, lines: Lines
) -> LeagueRulesAnswer:
    """As :func:`sleeper_league_rules`, from the extension's last read of an ESPN league."""
    kept = await last_read_of(request, league_id)
    if kept is None or kept.snapshot is None:
        raise HTTPException(
            status_code=404,
            detail="No ESPN read of this league yet: open the league on ESPN with the extension.",
        )
    snapshot = kept.snapshot
    drafts = request.app.state.practice_drafts
    copy = drafts.espn_leagues.get(client_address(request), league_id)
    if copy is not None and copy.season != snapshot.season:
        copy = None  # a page of another season says nothing about this one
    page = None if copy is None else copy.league
    facts = league_facts.espn_facts(snapshot, kept.read_at)
    facts = replace(facts, position_limits=_espn_limits(page))
    ends = await _ends(lines, snapshot.season)
    draft_ms = None if copy is None else espn_draft_date(copy)
    dates = espn_dates(snapshot, page, draft_ms, ends, datetime.now(UTC))
    season = _Season(dates, snapshot.season, _name(None if page is None else page.settings.name))
    return _answer(facts, season, partial=True, read_at=kept.read_at)


def _espn_limits(page: EspnLeague | None) -> dict[str, int]:
    """The weekly read doesn't carry ESPN's position limits; the league page's copy,
    sent for practice drafts, does. Without one of this season there is no row."""
    if page is None:
        return {}
    try:
        roster = map_roster(page)
    except UnexpectedPayloadError:
        return {}
    return {str(k): n for k, n in map_position_limits(page, roster.size).items()}
