"""Scoring an ESPN league's advised pickups (issue #2511), from what is already held of it.

The history read the extension sends has every team's roster and points, week by week. A
player nobody rostered has no points there: he is scored from Sleeper's weekly stats with
the league's own scoring rules, which the waivers read carries. A week counts only when the
read was made after its games. Nothing is read from ESPN, and nothing new is kept on disk.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime, timedelta

from fastapi import Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.espn.mapping import map_scoring
from ontheclock.adapters.espn.schemas import EspnScoringItem
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.api.espn_numbers import player_of
from ontheclock.api.transactions import _player_index, get_card_store_of
from ontheclock.api.waivers import _caller_key, get_espn_store_of, get_waivers
from ontheclock.domain.enums import Position
from ontheclock.transactions.grade import SeasonData
from ontheclock.waivers.matchup import GameLines
from ontheclock.waivers.record import KeptPickups, Pickup
from ontheclock.waivers.record_grade import (
    LAST_WEEK,
    SPAN,
    GradedPickup,
    PlayedWeek,
    advised_in,
    grade_pickup,
)

log = logging.getLogger(__name__)

GAMES_LAST = timedelta(hours=5)
"""From the last kickoff until that game's numbers are in."""


def _scoring(request: Request, league_id: str) -> Mapping[str, float]:
    """The league's scoring in Sleeper's stat keys; empty when no waivers read says it."""
    kept = get_espn_store_of(request.app).get(_caller_key(request), league_id)
    snapshot = None if kept is None else kept.snapshot
    if snapshot is None or snapshot.scoring_items is None:
        return {}
    items = [
        EspnScoringItem.model_validate(
            {"statId": i.stat_id, "points": i.points, "pointsOverrides": i.points_overrides}
        )
        for i in snapshot.scoring_items
    ]
    return map_scoring(items)[0].raw


async def _final(lines: GameLines, season: int, week: int, read_at: datetime) -> bool:
    games = await lines.week(season, week)
    if games is None:
        return False
    kickoffs = [g.kickoff for g in games.games.values() if g.kickoff is not None]
    return bool(kickoffs) and read_at >= max(kickoffs) + GAMES_LAST


async def _stats(
    request: Request, season: int, week: int, table: Mapping[str, float]
) -> list[SleeperStatRow]:
    if not table:
        return []
    try:
        return await get_waivers(request).client.get_week_stats(str(season), week)
    except (AdapterError, ValueError) as exc:
        log.warning("a week's stats could not be read (%s)", type(exc).__name__)
        return []


async def _unrostered(
    request: Request, season: int, week: int, table: Mapping[str, float], players: set[str]
) -> tuple[dict[str, float], set[str]]:
    """Points of ``players`` (ESPN numbers) from Sleeper's stats, and who couldn't be
    scored."""
    rows = await _stats(request, season, week, table) if players else []
    index = await _player_index(request.app) if rows else None
    if index is None:
        return {}, players
    by_id = {r.player_id: r.stats for r in rows}
    points: dict[str, float] = {}
    unknown: set[str] = set()
    for player in players:
        found = player_of(index, player)
        if found is None:
            unknown.add(player)
        else:  # no row for him: he didn't play
            stats = by_id.get(found.player_id, {})
            points[player] = sum(v * table.get(k, 0.0) for k, v in stats.items())
    return points, unknown


async def _played_week(
    request: Request,
    data: SeasonData,
    season: int,
    week: int,
    team: int,
    table: Mapping[str, float],
    advised: set[str],
) -> PlayedWeek | None:
    teams = data.rosters.get(week, {})
    if team not in teams:
        return None
    rostered = frozenset[str]().union(*teams.values())
    extra, unknown = await _unrostered(request, season, week, table, advised - rostered)
    return PlayedWeek(
        teams[team],
        rostered - teams[team],
        {**extra, **data.points.get(week, {})},
        frozenset(unknown),
    )


def _ids(pickup: Pickup) -> set[str]:
    return {pickup.add.player_id} | ({pickup.drop.player_id} if pickup.drop else set())


def _positions(data: SeasonData, pickup: Pickup) -> dict[str, Position]:
    named = {
        man.player_id: Position(man.position)
        for man in (pickup.add, pickup.drop)
        if man is not None and man.position in set(Position)
    }
    return {**data.positions, **named}


async def grade_espn(
    request: Request,
    league_id: str,
    season: int,
    kept: Mapping[int, KeptPickups],
    lines: GameLines,
) -> tuple[list[GradedPickup], bool]:
    """Every advised pickup, and whether a read was there to score them with."""
    card = get_card_store_of(request.app).get(_caller_key(request), league_id)
    data = None if card is None or card.season != season else card.season_data
    played: dict[int, PlayedWeek] = {}
    if card is not None and data is not None and kept:
        table = _scoring(request, league_id)
        team = int(kept[max(kept)].team_id)
        advised = {i for k in kept.values() for p in advised_in(k) for i in _ids(p)}
        wanted = sorted(
            {w for k in kept for w in range(k, min(k + SPAN, LAST_WEEK + 1)) if w in data.rosters}
        )
        for week in wanted:
            if not await _final(lines, season, week, card.read_at):
                continue
            found = await _played_week(request, data, season, week, team, table, advised)
            if found is not None:
                played[week] = found
    graded = [
        grade_pickup(
            week,
            pickup,
            () if data is None else data.seats,
            {} if data is None else _positions(data, pickup),
            played,
            made_seen=pickup.add.player_id in held.made,
            claim_failed=False,
        )
        for week, held in sorted(kept.items())
        for pickup in advised_in(held)
    ]
    return graded, data is not None
