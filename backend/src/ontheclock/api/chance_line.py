"""A person's chance to win as the games go (issue #2182): kept, and read back.

* ``GET /api/v1/{sleeper|espn}/leagues/{league_id}/chance-line?week=``: the caller's own
  kept readings of that week, and the biggest turn in them.

The Lineup answer keeps it after it has been sent, and the phone alerts keep what they
work out. Nothing is worked out just for this. Only a person's own team, as for the advice
record (:mod:`ontheclock.api.advice_record`).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, Path, Query, Request

from ontheclock.account_data import caller_key, forget_if_deleted
from ontheclock.alerts_push.store import League
from ontheclock.api.own_team import kept_under, own_sleeper_team
from ontheclock.api.security import Caller, limit_client, require_token
from ontheclock.api.waivers import EspnLeagueId, Lines, get_game_lines, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.lineups.advice import Advice
from ontheclock.lineups.chance_line import (
    BEFORE,
    Line,
    Reading,
    biggest_turn,
    in_game_window,
    with_reading,
)
from ontheclock.lineups.chance_store import ChanceStore
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.record_store import season_of
from ontheclock.usage.features import Feature, counts_as

if TYPE_CHECKING:
    from ontheclock.api.lineup import LineupOut

log = logging.getLogger(__name__)
router = APIRouter(
    prefix="/api/v1",
    tags=["chance line"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

READ_NOW = timedelta(minutes=5)
"""An alert's ESPN read older than this has points behind the page's, so isn't kept."""

ChanceKeeper = Callable[[int, League, LineupWeek, Advice, Mapping[str, datetime], datetime], None]


def get_chances_of(app: FastAPI) -> ChanceStore:
    store: ChanceStore | None = getattr(app.state, "chance_lines", None)
    if store is None:
        store = app.state.chance_lines = ChanceStore(None)
    return store


def _keep_reading(
    store: ChanceStore,
    account: str,
    platform: str,
    league_id: str,
    week: LineupWeek,
    reading: Reading,
    now: datetime,
) -> None:
    if week.opponent is None or week.out or not week.season:
        return
    store.update(
        account,
        platform,
        league_id,
        week.season,
        week.week,
        lambda kept: with_reading(kept, week, reading, now),
        now.date(),
    )


def alert_keeper(app: FastAPI) -> ChanceKeeper:
    """What the phone alerts call with each league they work out. Blocks: call in a thread."""

    def keep(
        account: int,
        league: League,
        week: LineupWeek,
        advice: Advice,
        kickoffs: Mapping[str, datetime],
        now: datetime,
    ) -> None:
        board, chance = advice.scoreboard, advice.odds_set
        if league.platform not in ("sleeper", "espn") or chance is None:
            return
        if board is None or board.opponent_points is None or not board.known:
            return
        stale = week.scored_at is not None and now - week.scored_at > READ_NOW
        if stale or not in_game_window(kickoffs.values(), now):
            return
        reading = Reading(board.points, board.opponent_points, chance)
        _keep_reading(
            get_chances_of(app),
            caller_key(account),
            league.platform,
            league.league_id,
            week,
            reading,
            now,
        )

    return keep


async def _keep(
    request: Request,
    platform: str,
    league_id: str,
    week: LineupWeek,
    out: LineupOut,
    user: str | None,
) -> None:
    caller = getattr(request.state, "caller", None)
    live = out.live
    if not isinstance(caller, Caller) or live is None or not live.known:
        return
    if out.odds_set is None or live.opponent_points is None:
        return
    account = caller.account
    try:
        lines = get_game_lines(request)
        games = await lines.week(week.season, week.week)
        now = lines.now()
        if games is None or not in_game_window((g.kickoff for g in games.games.values()), now):
            return
        someone_elses = (
            user is not None
            and account is not None
            and not await own_sleeper_team(request, account.id, user)
        )
        if someone_elses:
            return
        reading = Reading(live.points, live.opponent_points, out.odds_set)
        store = get_chances_of(request.app)
        await asyncio.to_thread(
            _keep_reading, store, kept_under(caller), platform, league_id, week, reading, now
        )
        await forget_if_deleted(request.app, account)
    except Exception as exc:
        # The answer is already sent; a full disk or a slow read must not fail anything.
        log.warning("the chance line wasn't kept (%s)", type(exc).__name__)


def chance_after(
    request: Request,
    background: BackgroundTasks,
    platform: str,
    league_id: str,
    week: LineupWeek,
    out: LineupOut,
    user: str | None = None,
) -> None:
    """Keep ``out``'s chance once it has been sent. ``user``: the Sleeper name asked for."""
    background.add_task(_keep, request, platform, league_id, week, out, user)


class ChancePointOut(DomainModel):
    at: datetime
    until: datetime
    """Nothing had changed when it was last looked at then."""
    chance: float


class ChanceTurnOut(DomainModel):
    at: datetime
    before: float
    after: float
    player: str | None
    by: float
    news: bool


class ChanceLineOut(DomainModel):
    team_id: str
    """Whose line it is; empty when nothing was kept."""
    points: list[ChancePointOut]
    """Oldest first. More than 20 minutes between one's ``until`` and the next's ``at``:
    nobody was looking."""
    turn: ChanceTurnOut | None
    kickoffs: list[datetime]
    """When the week's NFL games began, those inside the line, earliest first."""


Week = Annotated[int, Query(ge=1, le=18)]
SleeperLeague = Annotated[str, Path(pattern=r"^\d{1,25}$")]


async def _kickoffs(request: Request, line: Line, season: int, week: int) -> list[datetime]:
    games = await get_game_lines(request).week(season, week)
    if games is None or not line.points:
        return []
    first, last = line.points[0].at - BEFORE, line.points[-1].until
    return sorted({g.kickoff for g in games.games.values() if first <= g.kickoff <= last})


async def _read(
    request: Request, platform: str, league_id: str, week: int, now: datetime
) -> ChanceLineOut:
    line = await asyncio.to_thread(
        get_chances_of(request.app).line,
        kept_under(request.state.caller),
        platform,
        league_id,
        season_of(now.date()),
        week,
    )
    if line is None:
        return ChanceLineOut(team_id="", points=[], turn=None, kickoffs=[])
    turn = biggest_turn(line)
    return ChanceLineOut(
        team_id=line.team_id,
        points=[ChancePointOut(at=p.at, until=p.until, chance=p.chance) for p in line.points],
        turn=None if turn is None else ChanceTurnOut(**asdict(turn)),
        kickoffs=await _kickoffs(request, line, season_of(now.date()), week),
    )


@router.get(
    "/sleeper/leagues/{league_id}/chance-line",
    response_model=ChanceLineOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.LINEUP)
async def sleeper_chance_line(
    request: Request, league_id: SleeperLeague, week: Week, lines: Lines
) -> ChanceLineOut:
    return await _read(request, "sleeper", league_id, week, lines.now())


@router.get("/espn/leagues/{league_id}/chance-line", response_model=ChanceLineOut)
@counts_as(Feature.LINEUP)
async def espn_chance_line(
    request: Request, league_id: EspnLeagueId, week: Week, lines: Lines
) -> ChanceLineOut:
    return await _read(request, "espn", league_id, week, lines.now())
