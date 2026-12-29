"""The record of the lineup advice for a person's own team (issue #2142).

* ``GET /api/v1/sleeper/leagues/{league_id}/advice-record``: graded from Sleeper's own
  finished matchups, so a corrected score shows.
* ``GET /api/v1/espn/leagues/{league_id}/advice-record``: graded from what the last read
  after the week's games held. ESPN can't be asked later.

Only the caller's own kept rows are read (:mod:`ontheclock.lineups.record_store`), and no
page adds up anyone else's.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.seasons import SeasonProblems, finished_week, team_week_from
from ontheclock.api.advice_record import get_record_of
from ontheclock.api.own_team import kept_under
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.swap import SleeperLeagueId
from ontheclock.api.waivers import EspnLeagueId, Lines, get_waivers, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.lineups.record import KeptWeek, Man
from ontheclock.lineups.record_grade import Graded, Totals, Verdict, grade, totals
from ontheclock.lineups.record_store import season_of
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.matchup import GameLines
from ontheclock.waivers.service import WaiverService

log = logging.getLogger(__name__)
router = APIRouter(
    prefix="/api/v1",
    tags=["advice record"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

WEEKS = 18
GAMES_LAST = timedelta(hours=5)
"""From the last kickoff until that game's numbers are in."""

State = Literal["graded", "waiting", "unread"]
"""``waiting``: the week isn't over. ``unread``: it is, and its scores aren't known."""


class AdviceManOut(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None


class AdviceSwapOut(DomainModel):
    start: AdviceManOut
    sit: AdviceManOut | None
    """``None``: the slot was empty."""
    expected: float
    out: bool
    """It replaced a starter who couldn't play (or filled an empty slot)."""
    made: bool
    start_points: float | None
    sit_points: float | None
    difference: float | None
    verdict: Verdict


class AdviceTotalOut(DomainModel):
    advised: int
    right: int
    wrong: int
    level: int
    unknown: int
    made: int
    points: float
    out_replaced: int
    out_points: float


class AdviceWeekOut(DomainModel):
    week: int
    state: State
    swaps: list[AdviceSwapOut]
    """Empty unless ``graded``."""


class AdviceRecordOut(DomainModel):
    season: int
    weeks: list[AdviceWeekOut]
    """The kept weeks, newest first."""
    missing: list[int]
    """Weeks after the first kept one, up to the last finished one, with nothing kept."""
    total: AdviceTotalOut


Result = tuple[State, tuple[Graded, ...]]


def _man(man: Man) -> AdviceManOut:
    return AdviceManOut(**asdict(man))


def _swap(g: Graded) -> AdviceSwapOut:
    advised = g.advised
    return AdviceSwapOut(
        start=_man(advised.start),
        sit=None if advised.sit is None else _man(advised.sit),
        expected=advised.points,
        out=advised.out,
        made=g.made,
        start_points=g.start_points,
        sit_points=g.sit_points,
        difference=g.difference,
        verdict=g.verdict,
    )


def _answer(season: int, results: Mapping[int, Result], finished: int) -> AdviceRecordOut:
    graded = [g for _, rows in results.values() for g in rows]
    total: Totals = totals(graded)
    first = min(results, default=WEEKS + 1)
    return AdviceRecordOut(
        season=season,
        weeks=[
            AdviceWeekOut(week=week, state=state, swaps=[_swap(g) for g in rows])
            for week, (state, rows) in sorted(results.items(), reverse=True)
        ],
        missing=[week for week in range(first + 1, finished + 1) if week not in results],
        total=AdviceTotalOut(**asdict(total)),
    )


async def _kept(
    request: Request, platform: str, league_id: str, now: datetime
) -> tuple[int, dict[int, KeptWeek]]:
    season = season_of(now.date())
    store = get_record_of(request.app)
    caller = kept_under(request.state.caller)
    return season, await asyncio.to_thread(store.weeks, caller, platform, league_id, season)


async def _week_points(
    service: WaiverService, league_id: str, week: int, team_id: str
) -> tuple[dict[str, float], tuple[str, ...]] | None:
    """Every player's points and the team's final starters; ``None`` when unreadable."""
    try:
        raw = await service.client.get_raw(f"/league/{league_id}/matchups/{week}")
    except (AdapterError, ValueError) as exc:
        log.warning("a week's matchups could not be read (%s)", type(exc).__name__)
        return None
    problems = SeasonProblems()
    teams = [
        t for e in (raw if isinstance(raw, list) else []) if (t := team_week_from(e, problems))
    ]
    mine = next((t for t in teams if str(t.roster_id) == team_id), None)
    if mine is None:
        return None
    points = {player: pts for team in teams for player, pts in team.player_points.items()}
    return points, mine.starters


async def _sleeper_week(
    service: WaiverService, league_id: str, week: int, kept: KeptWeek, finished: int
) -> Result:
    if week > finished:
        return "waiting", ()
    found = await _week_points(service, league_id, week, kept.team_id)
    if found is None:
        return "unread", ()
    return "graded", grade(kept.swaps, *found)


@router.get(
    "/sleeper/leagues/{league_id}/advice-record",
    response_model=AdviceRecordOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.LINEUP)
async def sleeper_advice_record(
    request: Request,
    league_id: SleeperLeagueId,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
) -> AdviceRecordOut:
    season, weeks = await _kept(request, "sleeper", league_id, lines.now())
    if not weeks:
        return _answer(season, {}, 0)
    finished = 0
    try:
        league = await service.client.get_raw(f"/league/{league_id}")
        state = await service.client.get_raw_nfl_state()
        if isinstance(league, Mapping) and isinstance(state, Mapping):
            finished = finished_week(league, state, max_week=WEEKS)
    except (AdapterError, ValueError) as exc:
        log.warning("a league's week could not be read (%s)", type(exc).__name__)
    results = await asyncio.gather(
        *(_sleeper_week(service, league_id, w, k, finished) for w, k in weeks.items())
    )
    return _answer(season, dict(zip(weeks, results, strict=True)), finished)


async def _espn_week(lines: GameLines, season: int, week: int, kept: KeptWeek) -> Result:
    games = await lines.week(season, week)
    if games is None or not games.games:
        return "waiting", ()
    over = max(game.kickoff for game in games.games.values()) + GAMES_LAST
    if lines.now() < over:
        return "waiting", ()
    if kept.seen is None or kept.seen < over:
        return "unread", ()  # what was scored after the last read isn't known
    return "graded", grade(kept.swaps, kept.scored, kept.starters)


@router.get("/espn/leagues/{league_id}/advice-record", response_model=AdviceRecordOut)
@counts_as(Feature.LINEUP)
async def espn_advice_record(
    request: Request, league_id: EspnLeagueId, lines: Lines
) -> AdviceRecordOut:
    season, weeks = await _kept(request, "espn", league_id, lines.now())
    found = await asyncio.gather(*(_espn_week(lines, season, w, k) for w, k in weeks.items()))
    results = dict(zip(weeks, found, strict=True))
    finished = max((week for week, (state, _) in results.items() if state != "waiting"), default=0)
    return _answer(season, results, finished)
