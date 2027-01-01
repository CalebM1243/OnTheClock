"""What each draft round has given since 2015 (issue #2878), from the counts that ship with
the server (:mod:`ontheclock.seasons_past.rounds`). A record, not advice: nothing in the
draft advice reads it.

* ``GET /api/v1/draft-rounds?scoring=ppr|half|std``"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query

from ontheclock.api.security import limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.seasons_past import rounds
from ontheclock.usage.features import PAST_SEASONS, not_counted

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class RoundPick(DomainModel):
    player_id: str | None
    """``None``: not among the best of any season here, so there is nothing to open."""
    name: str
    team: str | None
    """His club that season; ``None`` where he didn't finish high enough to be listed."""
    year: int
    place: int | None
    """His finish at his position; ``None``: not among the best 60."""


class RoundCell(DomainModel):
    position: str
    drafted: int
    top12: int
    top24: int
    top36: int
    best: list[RoundPick]
    worst: list[RoundPick]


class DraftRound(DomainModel):
    round: int
    cells: list[RoundCell]


class DraftRounds(DomainModel):
    teams: int
    """The size of draft the rounds are counted for."""
    years: list[int]
    rounds: list[DraftRound]


def answer(scoring: str, held: Any = None) -> DraftRounds:
    table = rounds.held() if held is None else held
    return DraftRounds.model_validate({"teams": table["teams"], **table["scorings"][scoring]})


@router.get("/draft-rounds", response_model=DraftRounds)
@not_counted(PAST_SEASONS)
async def draft_rounds(
    scoring: Annotated[Literal["ppr", "half", "std"], Query()] = "half",
) -> DraftRounds:
    return answer(scoring)
