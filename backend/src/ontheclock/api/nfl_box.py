"""``GET /api/v1/nfl/games/{week}/{home}`` (issue #2198): one game's two clubs, player by
player. With ``platform`` and ``league`` the points are in that league's scoring, and an
ESPN league's own players go by their ESPN ids; without them a catch is worth a point.

The reads are shared: the week's stats are the live pages' (:mod:`ontheclock.api.stat_lines`)
and the projections are kept :data:`PROJECTIONS_KEPT`, so a visitor costs no call of its
own."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.espn.mapping import defense_team
from ontheclock.adapters.sleeper.projections import SleeperStatRow, league_table
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.nfl_games import LAST_WEEK, NflGameOut, current_week, week_games
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.stat_lines import stat_lines_of
from ontheclock.api.swap import _espn_kept
from ontheclock.api.waivers import get_waivers
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.models import DomainModel
from ontheclock.domain.nfl import team_code
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.lineups import box
from ontheclock.waivers.espn_form import league_scoring_of
from ontheclock.waivers.espn_news import sleeper_id

_LOG = logging.getLogger(__name__)

PROJECTIONS_KEPT = timedelta(minutes=15)
_WEEKS_KEPT = 4

router = APIRouter(
    prefix="/api/v1/nfl",
    tags=["nfl"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class BoxPlayerOut(DomainModel):
    player_id: str
    """The id the chosen league knows him by; empty when we can't tell who that is."""
    name: str
    position: str | None
    line: str | None
    points: float | None
    """``None``: no fantasy number is kept for him."""


class BoxGroupOut(DomainModel):
    key: box.GroupKey
    players: list[BoxPlayerOut]


class BoxClubOut(DomainModel):
    team: str
    groups: list[BoxGroupOut]


class NflBoxOut(DomainModel):
    week: int
    game: NflGameOut
    previous: str | None
    """The home club of the week's game before this one, and of the one after."""
    following: str | None
    scoring: Literal["league", "ppr"]
    kind: Literal["played", "expected", "none"]
    """``expected``: before kickoff, projections; ``none``: postponed or canceled."""
    read: bool
    """False: the players' numbers couldn't be read just now."""
    as_of: datetime | None
    """The older of the times the score and the players' numbers were read."""
    clubs: list[BoxClubOut]
    """Away first, then home."""


@dataclass(frozen=True)
class _Scoring:
    table: Mapping[str, float]
    of_league: bool
    ids: Mapping[str, str] | None = None
    """An ESPN league: its id for each player by Sleeper's; ``None``: Sleeper's own."""


def _plain() -> _Scoring:
    return _Scoring(league_table(league_scoring(1.0)), of_league=False)


async def _sleeper_scoring(request: Request, league_id: str) -> _Scoring:
    try:
        league = obj(await get_waivers(request).client.get_raw(f"/league/{league_id}"))
        scoring = finite_numbers(league.get("scoring_settings"))
    except (AdapterError, ValueError) as error:
        _LOG.warning("nfl box: a league's scoring couldn't be read: %s", type(error).__name__)
        return _plain()
    if not scoring:
        return _plain()
    settings = league_scoring(
        scoring.get("rec", 0.0), scoring.get("bonus_rec_te", 0.0), table=scoring
    )
    return _Scoring(league_table(settings), of_league=True)


async def _espn_scoring(request: Request, league_id: str) -> _Scoring:
    """From the caller's own last read of the league; without one, the plain table and no
    ids, so no name opens the wrong player."""
    try:
        _, snapshot = await _espn_kept(request, league_id)
    except HTTPException:
        return _Scoring(_plain().table, of_league=False, ids={})
    advice = getattr(request.app.state, "advice", None)
    index = None if advice is None else await advice.players.index()
    ids: dict[str, str] = {}
    for player in snapshot.players:
        key = defense_team(player.id)
        if key is None and index is not None:
            key = sleeper_id(player, index)
        if key is not None:
            ids[key] = str(player.id)
    settings = league_scoring_of(snapshot)
    if settings is None:
        return _Scoring(_plain().table, of_league=False, ids=ids)
    return _Scoring(league_table(settings), of_league=True, ids=ids)


async def _scoring(request: Request, platform: str | None, league_id: str | None) -> _Scoring:
    if league_id is None or platform is None:
        return _plain()
    if platform == "sleeper":
        return await _sleeper_scoring(request, league_id)
    return await _espn_scoring(request, league_id)


class Projections:
    """A week's projections, read once per :data:`PROJECTIONS_KEPT` however many ask."""

    def __init__(self) -> None:
        self._kept: dict[tuple[int, int], tuple[datetime, list[SleeperStatRow]]] = {}
        self._lock = asyncio.Lock()

    async def week(self, request: Request, season: int, week: int) -> list[SleeperStatRow] | None:
        async with self._lock:
            now = datetime.now(UTC)
            kept = self._kept.get((season, week))
            if kept is not None and now - kept[0] < PROJECTIONS_KEPT:
                return kept[1]
            try:
                client = get_waivers(request).client
                rows = await asyncio.wait_for(client.get_week_projections(str(season), week), 8.0)
            except Exception:  # someone else's feed: any failure is the same here
                _LOG.warning("nfl box: the projections couldn't be read", exc_info=True)
                return None
            if len(self._kept) >= _WEEKS_KEPT:
                self._kept.clear()
            self._kept[(season, week)] = (now, rows)
            return rows


def _projections(request: Request) -> Projections:
    held: Projections | None = getattr(request.app.state, "box_projections", None)
    if held is None:
        held = request.app.state.box_projections = Projections()
    return held


async def _played(
    request: Request, season: int, week: int
) -> tuple[list[SleeperStatRow], datetime | None]:
    stats = await stat_lines_of(request.app).stats(season, week)
    rows = await asyncio.to_thread(box.stat_rows, stats.rows.values())
    return rows, stats.at


def _group(group: box.BoxGroup, ids: Mapping[str, str] | None) -> BoxGroupOut:
    return BoxGroupOut(
        key=group.key,
        players=[
            BoxPlayerOut(
                player_id=p.player_id if ids is None else ids.get(p.player_id, ""),
                name=p.name,
                position=p.position,
                line=p.line,
                points=p.points,
            )
            for p in group.players
        ],
    )


@router.get("/games/{week}/{home}", response_model=NflBoxOut)
async def nfl_box(
    request: Request,
    week: Annotated[int, Path(ge=1, le=LAST_WEEK)],
    home: Annotated[str, Path(min_length=2, max_length=3)],
    platform: Annotated[Literal["sleeper", "espn"] | None, Query()] = None,
    league: Annotated[str | None, Query(pattern=r"^\d{1,25}$")] = None,
) -> NflBoxOut:
    season, _ = await current_week(request)
    listed = await week_games(request, season, week)
    games = listed.games
    at = next((i for i, g in enumerate(games) if g.home == team_code(home)), None)
    if at is None:
        raise HTTPException(404, "No game of that club that week.")
    game = games[at]
    scoring = await _scoring(request, platform, league)
    rows: list[SleeperStatRow] = []
    read_at = listed.as_of
    read = True
    kind: Literal["played", "expected", "none"] = "none"
    if game.state == "before":
        kind = "expected"
        found = await _projections(request).week(request, season, week)
        rows, read = found or [], found is not None
        read_at = None
    elif game.state in ("on", "over"):
        kind = "played"
        rows, stats_at = await _played(request, season, week)
        read = stats_at is not None
        times = [t for t in (listed.as_of, stats_at) if t is not None]
        read_at = min(times) if times else None
    build = box.expected if kind == "expected" else box.played
    clubs = [
        BoxClubOut(
            team=team,
            groups=[_group(g, scoring.ids) for g in build(rows, team, scoring.table)],
        )
        for team in (game.away, game.home)
    ]
    return NflBoxOut(
        week=week,
        game=game,
        previous=games[at - 1].home if at > 0 else None,
        following=games[at + 1].home if at + 1 < len(games) else None,
        scoring="league" if scoring.of_league else "ppr",
        kind=kind,
        read=read,
        as_of=read_at,
        clubs=clubs,
    )
