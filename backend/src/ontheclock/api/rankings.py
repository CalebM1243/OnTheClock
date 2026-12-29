"""``GET /api/v1/rankings?scoring=&te_premium=&position=&span=`` (issue #2196): this week's
players, or the rest of the season's, ranked with no league. Signed in, and one answer for
each scoring, shared by everyone: the projections are read as the Lineup tab reads them
(:meth:`~ontheclock.waivers.service.WaiverService.league_players`)."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.projections import STANDARD
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.stat_lines import stat_lines_of
from ontheclock.api.waivers import game_lines_of, get_waivers, league_place
from ontheclock.domain.enums import Position
from ontheclock.domain.models import DomainModel
from ontheclock.shared_read import SharedReads
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.rankings import FLEX, Ranked, Span, State, ranking, weeks_left
from ontheclock.waivers.rankings_kept import Places
from ontheclock.waivers.service import WaiverService

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

KEPT_SECONDS = 60.0
ROWS = 200
"""The most players one answer holds."""
PER_RECEPTION = {"ppr": 1.0, "half": 0.5, "std": 0.0}
CLOSED = "Rankings open again when the NFL season does."

Scoring = Literal["ppr", "half", "std"]
Shown = Literal["all", "QB", "RB", "WR", "TE", "FLEX", "K", "DEF", "four"]
FOUR: tuple[Shown, ...] = ("QB", "RB", "WR", "TE")
"""The lists ``position=four`` answers with, side by side on a wide screen."""
FOUR_ROWS = 25
"""The most players of each of them."""


class RankedPlayer(DomainModel):
    rank: int
    player_id: str
    name: str
    position: str
    team: str | None
    injury: str | None
    opponent: str | None
    home: bool | None
    kickoff: datetime | None
    state: State
    points: float
    """Expected points: this week, or added up over ``weeks``."""
    scored: float | None
    """What he has scored in this week's game, once it has started."""
    move: int | None
    """Places risen since yesterday (below 0: fallen); ``None``: not known."""


class Rankings(DomainModel):
    week: int
    weeks: int
    """How many weeks ``points`` adds up: 1 for this week."""
    projections_at: datetime | None
    closed: str | None
    """Why there is nothing to rank; then ``players`` is empty."""
    players: list[RankedPlayer]


@dataclass(frozen=True)
class _Kept:
    at: float
    week: int
    weeks: int
    projections_at: datetime | None
    rows: list[Ranked]
    scored: dict[str, float]


class _Store:
    """Each scoring and span, worked out once and kept a minute: many visitors, one read."""

    def __init__(self) -> None:
        self.kept: dict[tuple[str, float, Span], _Kept] = {}
        self.reads = SharedReads[_Kept | None]()


def _store(request: Request) -> _Store:
    store: _Store | None = getattr(request.app.state, "rankings", None)
    if store is None:
        store = request.app.state.rankings = _Store()
    return store


def _places(request: Request) -> Places:
    places: Places | None = getattr(request.app.state, "ranking_places", None)
    if places is None:
        places = request.app.state.ranking_places = Places(request.app.state.settings.kept_dir)
    return places


def _table(scoring: Scoring, te_premium: float) -> dict[str, float]:
    table = {**STANDARD, "rec": PER_RECEPTION[scoring]}
    if te_premium:
        table["bonus_rec_te"] = te_premium
    return table


async def _scored(
    request: Request, season: str, week: int, rows: list[Ranked], table: dict[str, float]
) -> dict[str, float]:
    """What the players whose games have started have scored; empty when it can't be read."""
    started = [r.player.player_id for r in rows if r.state != "upcoming"]
    if not started:
        return {}
    stats = (await stat_lines_of(request.app).stats(int(season), week)).rows
    found = {}
    for player_id in started:
        numbers = obj(obj(stats.get(player_id)).get("stats"))
        if numbers:
            found[player_id] = round(
                sum(
                    pays * value
                    for key, pays in table.items()
                    if isinstance(value := numbers.get(key), int | float)
                ),
                1,
            )
    return found


async def _made(
    request: Request, service: WaiverService, scoring: Scoring, te_premium: float, span: Span
) -> _Kept | None:
    """``None``: the NFL is not in its season."""
    now_week = await service.nfl_week()
    if now_week is None:
        return None
    season, week = now_week
    table = _table(scoring, te_premium)
    players, read_at, outlook, _, _ = await service.league_players(
        {"scoring_settings": table}, season, week, average=True
    )
    lines = game_lines_of(request.app)
    games = await lines.week(int(season), week)
    rows = ranking(
        players,
        {} if games is None else games.games,
        outlook,
        week=week,
        span=span,
        now=lines.now(),
    )
    return _Kept(
        time.monotonic(),
        week,
        len(weeks_left(week)) if span == "rest" else 1,
        read_at,
        rows,
        await _scored(request, season, week, rows, table),
    )


async def _kept(
    request: Request, service: WaiverService, scoring: Scoring, te_premium: float, span: Span
) -> _Kept | None:
    store = _store(request)
    key = (scoring, te_premium, span)
    found = store.kept.get(key)
    if found is not None and time.monotonic() - found.at < KEPT_SECONDS:
        return found

    async def making() -> _Kept | None:
        made = await _made(request, service, scoring, te_premium, span)
        if made is not None:
            store.kept[key] = made
        return made

    # One read for all who ask for the same; who asks for another scoring doesn't wait for it.
    return await store.reads.get(f"{scoring}/{te_premium}/{span}", making)


def _wanted(row: Ranked, position: Shown) -> bool:
    if position == "all":
        return True
    if position == "FLEX":
        return row.player.position in FLEX
    return row.player.position == Position(position)


@router.get("/rankings", response_model=Rankings, dependencies=[Depends(league_place)])
@counts_as(Feature.WAIVERS)
async def rankings(
    request: Request,
    service: Annotated[WaiverService, Depends(get_waivers)],
    scoring: Annotated[Scoring, Query()] = "ppr",
    te_premium: Annotated[Literal["0", "0.5", "1"], Query()] = "0",
    position: Annotated[Shown, Query()] = "all",
    span: Annotated[Span, Query()] = "week",
) -> Rankings:
    """Who is expected to score most, in the scoring asked for."""
    bonus = float(te_premium)
    try:
        kept = await _kept(request, service, scoring, bonus, span)
    except (AdapterError, ValueError) as exc:
        _log.warning("the rankings can't be read (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="The rankings can't be read just now. Try again in a minute.",
            headers={"Retry-After": "60"},
        ) from exc
    if kept is None:
        return Rankings(week=0, weeks=0, projections_at=None, closed=CLOSED, players=[])
    today = datetime.now().astimezone().date()
    lists, most = (FOUR, FOUR_ROWS) if position == "four" else ((position,), ROWS)
    return Rankings(
        week=kept.week,
        weeks=kept.weeks,
        projections_at=kept.projections_at,
        closed=None,
        players=[
            player
            for shown in lists
            for player in _listed(
                kept, shown, _places(request), f"{scoring}:{te_premium}:{span}", today, most
            )
        ],
    )


def _listed(
    kept: _Kept, position: Shown, places: Places, asked: str, today: date, most: int
) -> list[RankedPlayer]:
    """One list, ranked from 1, with its moves since yesterday (kept by list, so that a list
    shown beside others moves as it does alone)."""
    rows = [r for r in kept.rows if _wanted(r, position)]
    moves = places.moves(
        f"{asked}:{position}:{kept.week}", today, [r.player.player_id for r in rows]
    )
    return [
        RankedPlayer(
            rank=rank,
            player_id=r.player.player_id,
            name=r.player.name,
            position=str(r.player.position),
            team=r.player.team,
            injury=r.player.injury,
            opponent=r.opponent,
            home=r.home,
            kickoff=r.kickoff,
            state=r.state,
            points=r.points,
            scored=kept.scored.get(r.player.player_id),
            move=moves.get(r.player.player_id),
        )
        for rank, r in enumerate(rows[:most], 1)
    ]
