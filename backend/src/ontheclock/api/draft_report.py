"""Draft vs reality (docs/TRANSACTIONS.md, "Draft vs reality"). Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/draft-report``: a Sleeper league's draft,
  graded against its season, read by the server (shares the report card's read).
* ``GET /api/v1/espn/leagues/{league_id}/draft-report``: an ESPN league's, from the
  history the extension sent for the report card (kept in memory with it).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import Field

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.league_names import own_team
from ontheclock.api.look_back import history_is_current
from ontheclock.api.my_team import MyUser, sleeper_my_team
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.transactions import OMITTED_WHEN_OFF, EspnLeagueId, get_card_store, get_service
from ontheclock.api.waivers import OMITTED, _caller_key, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.transactions.draft import DraftCard, PickGrade, TeamDraft
from ontheclock.transactions.service import TransactionService, TransactionsNotReadyError
from ontheclock.transactions.store import CardStore
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1",
    tags=["draft-report"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class SeasonDraftPick(DomainModel):
    pick_no: int
    slot: int
    """Overall pick; in an auction the rank by price."""
    round: int
    team: int
    name: str
    position: str | None
    amount: int | None
    keeper: bool
    value: float
    """Starting-lineup points the pick added to its drafter's class over the weeks."""
    expected: float
    """What the slot returned across this league's draft."""
    over: float
    player_id: str | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED_WHEN_OFF
    )
    """The platform's id: it finds his picture."""
    club: str | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED_WHEN_OFF
    )
    """His NFL team letters; left out for a player no longer listed (and on ESPN)."""
    unrated: bool = Field(
        default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF
    )
    """A player we don't rate (a defender): in none of the grades, and his points mean nothing."""

    @classmethod
    def of(cls, g: PickGrade, clubs: Mapping[str, str]) -> SeasonDraftPick:
        return cls(
            player_id=g.player,
            club=clubs.get(g.player),
            pick_no=g.pick_no,
            slot=g.slot,
            round=g.round,
            team=g.team,
            name=g.name,
            position=g.position.value if g.position is not None else None,
            amount=g.amount,
            keeper=g.keeper,
            value=g.value,
            expected=g.expected,
            over=round(g.over, 1),
            unrated=g.unrated,
        )


class SeasonDraftTeam(DomainModel):
    team: int
    picks: int
    value: float
    over: float
    grade: str
    """Empty for a team that drafted nobody we rate."""
    rank: int
    best: SeasonDraftPick | None
    worst: SeasonDraftPick | None
    out_week: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED_WHEN_OFF
    )
    """The week a team in a guillotine league went out."""

    @classmethod
    def of(cls, t: TeamDraft, clubs: Mapping[str, str]) -> SeasonDraftTeam:
        return cls(
            team=t.team,
            picks=t.picks,
            value=t.value,
            over=t.over,
            grade=t.grade,
            rank=t.rank,
            best=SeasonDraftPick.of(t.best, clubs) if t.best else None,
            worst=SeasonDraftPick.of(t.worst, clubs) if t.worst else None,
            out_week=t.out_week,
        )


class SeasonDraftCurvePoint(DomainModel):
    slot: int
    expected: float


class SeasonDraftRound(DomainModel):
    round: int
    best: SeasonDraftPick


class SeasonDraftReport(DomainModel):
    kind: Literal["snake", "auction"]
    teams: int
    weeks_graded: int
    picks: list[SeasonDraftPick]
    curve: list[SeasonDraftCurvePoint]
    team_drafts: list[SeasonDraftTeam]
    """Best draft first."""
    steals: list[SeasonDraftPick]
    busts: list[SeasonDraftPick]
    round_bests: list[SeasonDraftRound]
    team_names: dict[str, str] = Field(default_factory=dict)
    """Team number (as text) to the name the platform shows; missing = "Team N"."""
    my_team: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The person's own team, when it is known."""
    read_at: datetime | None = None
    only_season: str | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED_WHEN_OFF
    )
    """Set in a dynasty league: the one season these grades are for."""

    @classmethod
    def of(
        cls,
        card: DraftCard,
        read_at: datetime | None = None,
        team_names: Mapping[int, str] | None = None,
    ) -> SeasonDraftReport:
        return cls(
            kind="auction" if card.kind == "auction" else "snake",
            teams=card.teams,
            weeks_graded=card.weeks_graded,
            picks=[SeasonDraftPick.of(g, card.clubs) for g in card.picks],
            curve=[SeasonDraftCurvePoint(slot=s, expected=round(v, 1)) for s, v in card.curve],
            team_drafts=[SeasonDraftTeam.of(t, card.clubs) for t in card.team_drafts],
            steals=[SeasonDraftPick.of(g, card.clubs) for g in card.steals],
            busts=[SeasonDraftPick.of(g, card.clubs) for g in card.busts],
            round_bests=[
                SeasonDraftRound(round=r.round, best=SeasonDraftPick.of(r.best, card.clubs))
                for r in card.round_bests
            ],
            team_names={str(k): v for k, v in (team_names or {}).items()},
            read_at=read_at,
            only_season=card.only_season,
        )


NO_DRAFT = "This league has no finished draft to grade."


@router.get(
    "/sleeper/leagues/{league_id}/draft-report",
    response_model=SeasonDraftReport,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.DRAFT_REPORT)
async def sleeper_draft_report(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[TransactionService, Depends(get_service)],
    request: Request,
    user: MyUser = None,
) -> SeasonDraftReport:
    try:
        names = (await service.report(league_id)).team_names
        card = await service.draft(league_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TransactionsNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
    if card is None:
        raise HTTPException(status_code=409, detail=NO_DRAFT)
    out = SeasonDraftReport.of(card, datetime.now(UTC), names)
    mine = await sleeper_my_team(request.app.state.sleeper_client, league_id, user)
    return out.model_copy(update={"my_team": mine})


@router.get(
    "/espn/leagues/{league_id}/draft-report",
    response_model=SeasonDraftReport,
    dependencies=[restored(Kind.HISTORY, Kind.WAIVERS)],
)
@counts_as(Feature.DRAFT_REPORT)
def espn_draft_report(
    request: Request,
    league_id: EspnLeagueId,
    store: Annotated[CardStore, Depends(get_card_store)],
) -> SeasonDraftReport:
    kept = store.get(_caller_key(request), league_id)
    if not history_is_current(request, league_id, None if kept is None else kept.season):
        kept = None
    if kept is None:
        raise HTTPException(
            status_code=404,
            detail="No ESPN read of this league yet: open it on ESPN with the extension.",
        )
    if kept.draft is None:
        raise HTTPException(status_code=409, detail=NO_DRAFT)
    out = SeasonDraftReport.of(kept.draft, kept.read_at, kept.card.team_names)
    mine = own_team(request.app, _caller_key(request), league_id)
    return out.model_copy(update={"my_team": mine})
