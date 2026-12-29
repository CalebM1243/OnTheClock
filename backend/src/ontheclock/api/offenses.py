"""``GET /api/v1/offenses`` (issue #2231): how each offense plays. No league in it.
Answered from what was counted last night, this season and the one before; nothing is
downloaded for a visitor. Signed in, as the other routes."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Request

from ontheclock.api.security import limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.lineups import offenses
from ontheclock.lineups.play_reader import Fetch, PlayKeeper
from ontheclock.usage.features import NFL_PLAYS, not_counted

router = APIRouter(
    prefix="/api/v1",
    tags=["nfl"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class FiguresOut(DomainModel):
    games: int
    plays: float
    pace: float | None
    """Seconds between plays while the score is close: less is faster."""
    pass_share: float
    over_expected: float | None
    """Points of pass share above what is usual in the same spots."""
    points: float
    sacks: float
    wr_share: float | None
    te_share: float | None
    rb_share: float | None
    first_back_share: float | None


class OffenseOut(DomainModel):
    team: str
    season: FiguresOut
    recent: FiguresOut
    """The last four games."""
    last_season: FiguresOut | None
    sentence: str | None


class OffensesOut(DomainModel):
    season: int | None
    """``None``: nothing has been counted yet."""
    through: int | None
    last_season: int | None
    teams: list[OffenseOut]


def _before(fetch: Fetch) -> Fetch:
    """The season before the one asked for (read once: its file no longer changes)."""

    def of(season: int, seen: str | None) -> dict[str, Any] | None:
        return fetch(season - 1, seen)

    return of


def _keepers(app: FastAPI) -> tuple[PlayKeeper, PlayKeeper]:
    held: tuple[PlayKeeper, PlayKeeper] | None = getattr(app.state, "offenses", None)
    if held is None:
        folder = app.state.settings.kept_dir
        now, then = (
            (None, None)
            if folder is None
            else (folder / "offenses.json", folder / "offenses_before.json")
        )
        held = app.state.offenses = (
            PlayKeeper(now, offenses.fetch),
            PlayKeeper(then, _before(offenses.fetch)),
        )
    return held


@asynccontextmanager
async def counting_nightly(app: FastAPI) -> AsyncIterator[None]:
    """Count last night's play file while the server runs."""

    async def one_after_the_other() -> None:
        now, then = _keepers(app)
        if then.held is None:
            await asyncio.to_thread(then.refresh)
        await asyncio.gather(now.run(), then.run())

    task = asyncio.create_task(one_after_the_other(), name="offenses")
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def _answer(kept: Mapping[str, Any], before: Mapping[str, Any] | None) -> OffensesOut:
    clubs = offenses.by_club(kept)
    old = {} if before is None else offenses.by_club(before)
    said = offenses.sentences({code: season for code, (season, _) in clubs.items()})

    def shown(figures: offenses.Figures) -> FiguresOut:
        return FiguresOut.model_validate(figures, from_attributes=True)

    return OffensesOut(
        season=kept["season"],
        through=kept["through"],
        last_season=None if before is None else before["season"],
        teams=[
            OffenseOut(
                team=code,
                season=shown(season),
                recent=shown(recent),
                last_season=shown(old[code][0]) if code in old else None,
                sentence=said.get(code),
            )
            for code, (season, recent) in sorted(clubs.items())
        ],
    )


@router.get("/offenses", response_model=OffensesOut)
@not_counted(NFL_PLAYS)
async def nfl_offenses(request: Request) -> OffensesOut:
    """Plays, pace, pass share, points and who gets the ball, for each offense."""
    now, then = _keepers(request.app)
    kept, before = now.held, then.held
    if kept is None:
        return OffensesOut(season=None, through=None, last_season=None, teams=[])
    if before is not None and before["season"] >= kept["season"]:
        before = None
    return await asyncio.to_thread(_answer, kept, before)
