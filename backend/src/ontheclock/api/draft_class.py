"""``GET /api/v1/draft-class?year=``: one year's combine numbers and draft places.

Public, counted against the per-client limit, answered from what the keeper holds: nothing
is read for a visitor.
"""

from __future__ import annotations

from typing import Final

from fastapi import APIRouter, Depends, Query, Request, Response

from ontheclock.api import placed_by_hand
from ontheclock.api.security import limit_client
from ontheclock.domain.models import DomainModel
from ontheclock.draft_class import FIRST_YEAR, TESTS, DraftClasses, Prospect
from ontheclock.usage.features import ABOUT, not_counted

CACHE: Final = "public, max-age=3600"

router = APIRouter(prefix="/api/v1", tags=["draft class"])


class ClassTest(DomainModel):
    test: str
    value: float
    better_than: int | None
    """Percent of earlier players at the position this beats."""


class Alike(DomainModel):
    name: str
    year: int
    round: int | None
    pick: int | None
    club: str | None
    games: int | None
    starts: int | None
    pro_bowls: int | None


class ClassPlayer(DomainModel):
    name: str
    position: str
    college: str
    height: int | None
    weight: int | None
    round: int | None
    pick: int | None
    club: str | None
    tests: tuple[ClassTest, ...]
    alike: tuple[Alike, ...]


class DraftClass(DomainModel):
    year: int | None
    """``None`` until the files have been read."""
    years: tuple[int, ...]
    players: tuple[ClassPlayer, ...]


def _alike(p: Prospect) -> Alike:
    return Alike(
        name=p.name,
        year=p.year,
        round=p.round,
        pick=p.pick,
        club=p.club,
        games=p.games,
        starts=p.starts,
        pro_bowls=p.pro_bowls,
    )


def shown(classes: DraftClasses | None, year: int | None) -> DraftClass:
    """One year's class: the newest when none is asked for, or a year never held."""
    if classes is None or not classes.years:
        return DraftClass(year=None, years=(), players=())
    chosen = year if year in classes.years else classes.years[0]
    players = tuple(
        ClassPlayer(
            name=row.player.name,
            position=row.player.position,
            college=row.player.college,
            height=row.player.height,
            weight=row.player.weight,
            round=row.player.round,
            pick=row.player.pick,
            club=row.player.club,
            tests=tuple(
                ClassTest(
                    test=test,
                    value=getattr(row.player, test),
                    better_than=row.percents.get(test),
                )
                for test in TESTS
                if getattr(row.player, test) is not None
            ),
            alike=tuple(_alike(p) for p in row.alike),
        )
        for row in classes.year(chosen)
    )
    return DraftClass(year=chosen, years=classes.years, players=players)


@router.get("/draft-class", response_model=DraftClass, dependencies=[Depends(limit_client)])
@not_counted(ABOUT)
async def draft_class(
    request: Request,
    response: Response,
    year: int | None = Query(default=None, ge=FIRST_YEAR, le=2100),
) -> DraftClass:
    found = shown(request.app.state.draft_class.classes, year)
    response.headers["Cache-Control"] = CACHE if found.players else "no-store"
    return found


INCLUDE = placed_by_hand
