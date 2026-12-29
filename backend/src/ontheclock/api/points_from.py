"""One week of one player's points, part by part (:mod:`ontheclock.waivers.points_from`),
asked for when a week is tapped in the player view, so that view's own answer doesn't grow.

* ``GET /api/v1/sleeper/leagues/{league_id}/players/{player_id}/weeks/{week}/points``
* ``GET /api/v1/espn/leagues/{league_id}/players/{player_id}/weeks/{week}/points``

The number printed under the parts is the page's own for that week; where the parts add up
to something else, the answer says so and no part is changed to fit."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.projections import league_table
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.player import (
    PlayerId,
    _espn_scored,
    _sleeper_scored,
    sleeper_scoring,
)
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.stat_lines import stat_lines_of
from ontheclock.api.swap import SleeperLeagueId, sleeper_key
from ontheclock.api.waivers import (
    EspnLeagueId,
    current_league,
    get_waivers,
    league_place,
)
from ontheclock.domain.models import DomainModel, ScoringSettings
from ontheclock.features import STAT_LINES, feature_on
from ontheclock.league_copies import Kind, restored
from ontheclock.usage.features import ON_THE_WAY, not_counted
from ontheclock.waivers.espn_form import league_scoring_of
from ontheclock.waivers.points_from import points_from
from ontheclock.waivers.service import MAX_WEEK, WaiverService
from ontheclock.waivers.stats import SeasonStats

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

Week = Annotated[int, Path(ge=1, le=MAX_WEEK)]
DIFFERENCE = 0.01


class PointsPart(DomainModel):
    what: str
    points: float


class PointsFrom(DomainModel):
    week: int
    parts: list[PointsPart]
    total: float | None
    """The page's own number for that week. ``None``, with no parts: the week can't be
    taken apart (no stats for him, or they can't be read just now)."""
    differs: bool
    """The parts add up to something else than ``total``."""


def _nothing(week: int) -> PointsFrom:
    return PointsFrom(week=week, parts=[], total=None, differs=False)


def _answer(
    week: int,
    row: Mapping[str, float] | None,
    scoring: ScoringSettings,
    shown: float | None,
) -> PointsFrom:
    if not row:
        return _nothing(week)
    parts = points_from(row, league_table(scoring))
    added = sum(part.points for part in parts)
    total = added if shown is None else shown
    return PointsFrom(
        week=week,
        parts=[PointsPart(what=p.what, points=p.points) for p in parts],
        total=round(total, 2),
        differs=abs(added - total) > DIFFERENCE,
    )


async def _row(
    request: Request,
    service: WaiverService,
    season: str,
    stats: SeasonStats,
    key: str,
    week: int,
) -> tuple[Mapping[str, float] | None, bool]:
    """His stats of ``week``, and whether that is the week being played."""
    if week <= stats.weeks:
        return service.week_stats(season, stats.weeks + 1, key).get(week), False
    if week != stats.weeks + 1 or not feature_on(request, STAT_LINES):
        return None, False
    live = await stat_lines_of(request.app).stats(int(season), week)
    raw = live.rows.get(key, {}).get("stats")
    numbers = raw if isinstance(raw, dict) else {}
    return {k: float(v) for k, v in numbers.items() if isinstance(v, int | float)}, True


@router.get(
    "/sleeper/leagues/{league_id}/players/{player_id}/weeks/{week}/points",
    response_model=PointsFrom,
    dependencies=[Depends(league_place)],
)
@not_counted(ON_THE_WAY)
async def sleeper_points_from(
    request: Request,
    league_id: SleeperLeagueId,
    player_id: PlayerId,
    week: Week,
    service: Annotated[WaiverService, Depends(get_waivers)],
) -> PointsFrom:
    """What a player's points in a week are made of, in this league's scoring."""
    try:
        league = obj(await service.client.get_raw(f"/league/{league_id}"))
        season = str(league.get("season") or "")
        state = obj(await service.client.get_raw_nfl_state())
        now = state.get("week") if state.get("season_type") == "regular" else MAX_WEEK
        if not season.isdecimal() or str(state.get("season")) != season:
            return _nothing(week)
        if state.get("season_type") == "pre" or not isinstance(now, int) or week > now:
            return _nothing(week)
        scoring = sleeper_scoring(league)
        stats = await service.season_stats(season, min(now, MAX_WEEK), scoring)
    except (AdapterError, ValueError) as exc:
        _log.warning("a week's points could not be read (%s)", type(exc).__name__)
        return _nothing(week)
    if stats is None:
        return _nothing(week)
    row, live = await _row(request, service, season, stats, player_id, week)
    shown = (
        await _sleeper_scored(service, league_id, week, player_id)
        if live
        else stats.shown_points(week).get(player_id)
    )
    return _answer(week, row, scoring, shown)


@router.get(
    "/espn/leagues/{league_id}/players/{player_id}/weeks/{week}/points",
    response_model=PointsFrom,
    dependencies=[restored(Kind.WAIVERS)],
)
@not_counted(ON_THE_WAY)
async def espn_points_from(
    request: Request,
    league_id: EspnLeagueId,
    player_id: PlayerId,
    week: Week,
    service: Annotated[WaiverService, Depends(get_waivers)],
) -> PointsFrom:
    """As :func:`sleeper_points_from`, by the rules the extension read on ESPN."""
    kept = await current_league(request, league_id, this_week_only=False)
    snapshot = None if kept is None else kept.snapshot
    scoring = None if snapshot is None else league_scoring_of(snapshot)
    if kept is None or snapshot is None or scoring is None:
        return _nothing(week)
    player = next((p for p in snapshot.players if str(p.id) == player_id), None)
    if player is None:
        return _nothing(week)
    try:
        # As for the player view: never another season, or a week ahead of the NFL's.
        state = await service.nfl_week()
        if state is None or state[0] != str(snapshot.season) or week > state[1]:
            return _nothing(week)
        key = await sleeper_key(request, player)
        stats = None if key is None else await service.season_stats(state[0], state[1], scoring)
    except (AdapterError, ValueError) as exc:
        _log.warning("an ESPN week's points could not be read (%s)", type(exc).__name__)
        return _nothing(week)
    if key is None or stats is None:
        return _nothing(week)
    row, live = await _row(request, service, state[0], stats, key, week)
    shown = _espn_scored(kept, week, player_id) if live else stats.shown_points(week).get(key)
    return _answer(week, row, scoring, shown)
