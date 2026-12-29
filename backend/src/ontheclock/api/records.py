"""The league's record book (docs/RIVALRIES.md), from the games Rivalries reads. Read-only.

``GET /api/v1/{sleeper|espn}/leagues/{league_id}/records``. Teams are this season's team
numbers; the only names are the ones managers gave their teams, never a manager's own.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import Field

from ontheclock.api.my_team import MyUser
from ontheclock.api.rivalries import (
    EspnLeagueId,
    espn_kept,
    get_rivalry_store,
    get_service,
    named,
    sleeper_mine,
    sleeper_read,
)
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import league_place
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.rivalry.records import Entries, Mark, record_book
from ontheclock.rivalry.service import LeagueRivalries, RivalryService
from ontheclock.rivalry.store import RivalryStore
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1",
    tags=["records"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class MarkOut(DomainModel):
    team: int
    season: int
    value: float
    week: int | None = None
    """Not set for a whole season."""
    other: int | None = None
    points: float | None = None
    other_points: float | None = None

    @classmethod
    def of(cls, mark: Mark) -> MarkOut:
        return cls(
            team=mark.team, season=mark.season, value=mark.value, week=mark.week,
            other=mark.other, points=mark.points, other_points=mark.other_points,
        )  # fmt: skip


class RecordEntriesOut(DomainModel):
    key: str
    top: list[MarkOut]
    yours: MarkOut | None = None
    broken_this_season: bool = False

    @classmethod
    def of(cls, entries: Entries) -> RecordEntriesOut:
        return cls(
            key=entries.key,
            top=[MarkOut.of(m) for m in entries.top],
            yours=None if entries.yours is None else MarkOut.of(entries.yours),
            broken_this_season=entries.broken_this_season,
        )


class RecordBookOut(DomainModel):
    records: list[RecordEntriesOut]
    team_bests: list[MarkOut]
    first_season: int
    last_season: int
    other_rules: list[int] = Field(default_factory=list)
    """Past seasons with other scoring or starting spots (Sleeper only)."""
    my_team: int | None = None
    team_names: dict[str, str] = Field(default_factory=dict)
    season_names: dict[str, dict[str, str]] = Field(default_factory=dict)
    """Season -> team number -> the name the team had then."""

    @classmethod
    def of(cls, value: LeagueRivalries, mine: int | None) -> RecordBookOut:
        mine = mine if mine in value.teams else None
        book = record_book(value.games, mine)
        if book is None:
            said = "no game of this league has been played yet"
            raise HTTPException(status_code=409, detail=said)
        return cls(
            records=[RecordEntriesOut.of(e) for e in book.records],
            team_bests=[MarkOut.of(m) for m in book.team_bests],
            first_season=book.first_season,
            last_season=book.last_season,
            other_rules=list(value.other_rules),
            my_team=mine,
            team_names={str(t): n for t, n in value.team_names.items()},
            season_names={
                str(season): {str(t): n for t, n in names.items()}
                for season, names in value.season_names.items()
            },
        )


@router.get(
    "/sleeper/leagues/{league_id}/records",
    response_model=RecordBookOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.RIVALRIES)
async def sleeper_records(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[RivalryService, Depends(get_service)],
    request: Request,
    user: MyUser = None,
) -> RecordBookOut:
    read = await sleeper_read(service, league_id, never="there is no record book")
    value = await service.with_season_names(read)
    return RecordBookOut.of(value, await sleeper_mine(request, league_id, user))


@router.get(
    "/espn/leagues/{league_id}/records",
    response_model=RecordBookOut,
    dependencies=[restored(Kind.RIVALRIES, Kind.HISTORY, Kind.WAIVERS)],
)
@counts_as(Feature.RIVALRIES)
def espn_records(
    request: Request,
    league_id: EspnLeagueId,
    store: Annotated[RivalryStore, Depends(get_rivalry_store)],
) -> RecordBookOut:
    value = named(request, league_id, espn_kept(request, league_id, store).value)
    return RecordBookOut.of(value, value.my_team)
