"""Puts our running count (:mod:`ontheclock.lineups.espn_count`) into an ESPN league's
week before its lineup answer is worked out, and the stat lines on its rows after."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Protocol

from fastapi import FastAPI, Request
from pydantic import BaseModel

from ontheclock.adapters.espn.mapping import defense_team
from ontheclock.api.security import Caller
from ontheclock.api.stat_lines import any_scored, stat_lines_of, with_lines
from ontheclock.api.waivers import get_espn_news, get_espn_store_of
from ontheclock.features import ESPN_COUNT, STAT_LINES, feature_on
from ontheclock.lineups.espn_count import (
    Check,
    Checks,
    Count,
    check,
    counted_week,
    league_pay,
    paying_rules,
    row_points,
    running_count,
)
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.moments import Stats
from ontheclock.waivers.matchup import WeekLines

_LOG = logging.getLogger(__name__)


class Lines(Protocol):
    def now(self) -> datetime: ...

    async def week(self, season: int, week: int) -> WeekLines | None: ...


def checks_of(app: FastAPI) -> Checks:
    """This server's record of how each league's count checked out."""
    checks: Checks | None = getattr(app.state, "espn_checks", None)
    if checks is None:
        checks = app.state.espn_checks = Checks()
    return checks


async def counted(
    request: Request, week: LineupWeek, caller: str, league_id: str, lines: Lines
) -> tuple[LineupWeek, Count | None]:
    """``week`` with our count where there is one to make, and the count; none for a league
    whose finished games the count doesn't match. Never raises: the read as it stands is
    always an answer."""
    if not feature_on(request, ESPN_COUNT) or week.scored_at is None or week.out:
        return week, None
    kept = get_espn_store_of(request.app).get(caller, league_id)
    snapshot = None if kept is None else kept.snapshot
    games = await lines.week(week.season, week.week)
    now = lines.now()
    if (
        snapshot is None
        or games is None
        or not any(game.kickoff <= now for game in games.games.values())
    ):
        return week, None
    stats = await stat_lines_of(request.app).stats(week.season, week.week)
    news = get_espn_news(request.app)
    index = None if news is None else await news.player_index()
    found: Check | None = None
    rules: frozenset[int] = frozenset()
    try:
        found = check(week, snapshot, index, stats.rows, games, now)
        rules = paying_rules(snapshot)
    except Exception:  # without a check the count goes on
        _LOG.warning("espn count: the check couldn't be made", exc_info=True)
    if checks_of(request.app).note(caller, league_id, week.season, week.week, found, rules):
        return week, None
    try:
        count = running_count(week, snapshot, index, stats.rows, games, now)
    except Exception:  # an extra: ESPN's own read is always an answer
        _LOG.warning("espn count: the running count couldn't be made", exc_info=True)
        return week, None
    return (week, None) if count is None else (counted_week(week, count), count)


def espn_scorer(
    request: Request, week: LineupWeek, ids: Mapping[str, str]
) -> Callable[[str], Callable[[Stats], float]] | None:
    """How the caller's ESPN league scores a player's totals, the same way the running
    count does. ``ids``: ESPN's id by Sleeper's number."""
    caller = getattr(request.state, "caller", None)
    key = caller.key if isinstance(caller, Caller) else "local"
    league_id = request.path_params["league_id"]
    kept = get_espn_store_of(request.app).get(key, str(league_id))
    snapshot = None if kept is None else kept.snapshot
    if snapshot is None or (pay := league_pay(snapshot)) is None:
        return None
    defenses = {str(p.id) for p in snapshot.players if defense_team(p.id) is not None}

    def of(sleeper_id: str) -> Callable[[Stats], float]:
        defense = ids.get(sleeper_id) in defenses
        return lambda stats: row_points({"stats": dict(stats)}, pay, defense=defense) or 0.0

    return of


async def espn_lined[T: BaseModel](
    request: Request, answer: T, week: LineupWeek, count: Count | None
) -> T:
    """``answer`` with what each matched player has done in his game. Only beside our
    count: a line from now next to points from an older read would not explain them."""
    if count is None or not feature_on(request, STAT_LINES) or not any_scored(answer):
        return answer
    lines = await stat_lines_of(request.app).week(week.season, week.week)
    by_espn = {espn: lines[key] for espn, key in count.sleeper_ids.items() if key in lines}
    return with_lines(answer, by_espn)
