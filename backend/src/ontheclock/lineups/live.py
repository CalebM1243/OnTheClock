"""The week once games have started (docs/LINEUP.md, "During the games"). Pure: no I/O.

A player whose game has kicked off is locked. What he has scored counts as it stands, and
what is left of his game is his projection and variance times the share of the game left,
estimated from the kickoff time.
"""

from __future__ import annotations

import math
import zlib
from collections.abc import Collection
from dataclasses import replace
from datetime import datetime, timedelta

import numpy as np
from numpy.typing import NDArray

from ontheclock.domain.enums import Position
from ontheclock.lineups.league import LineupTeam, LineupWeek, Live
from ontheclock.lineups.odds import MIN_SHAPE, SYMMETRIC, Spread
from ontheclock.waivers.matchup import WeekLines

GAME = timedelta(minutes=195)
"""How long a game is taken to last, from kickoff."""
FEW_LEFT = 6
"""With fewer players than this left on both sides, a bell curve is poor, so the matchup
is simulated instead."""
DRAWS = 4000

NO_SCHEDULE = (
    "The NFL schedule couldn't be read, so games already played aren't taken into account."
)
NO_SCORES = "Some games have started, but their scores aren't here, so they aren't included."


def share_left(kickoff: datetime, at: datetime) -> float:
    """How much of a game is still to be played at ``at``."""
    return min(1.0, max(0.0, 1.0 - (at - kickoff) / GAME))


def live_week(week: LineupWeek, games: WeekLines | None, now: datetime) -> LineupWeek:
    """``week`` with what the games say at ``now``. Before the first kickoff it is
    returned as it is."""
    if week.out:
        return week
    if games is None:
        return replace(week, live=Live(started=week.locked, note=NO_SCHEDULE))
    started = week.locked | {p for p, x in week.players.items() if games.started(x.team, now)}
    if not started:
        return week
    # Scores are as old as the read they came with, so the game left is too.
    at = week.scored_at or now
    share: dict[str, float] = {}
    for player_id in started:
        player = week.players.get(player_id)
        game = None if player is None or player.team is None else games.games.get(player.team)
        if game is not None and (left := share_left(game.kickoff, at)) < 1.0:
            share[player_id] = left
    if week.scored is None:
        if share.keys() & _starters(week):
            return replace(week, live=Live(started=frozenset(started), note=NO_SCORES))
        share = {}
    points = {p: (week.scored or {}).get(p, 0.0) for p in share}
    return replace(week, live=Live(frozenset(started), share, points, scores=True))


def _starters(week: LineupWeek) -> set[str]:
    teams: list[LineupTeam] = [week.mine]
    if week.opponent is not None:
        teams.append(week.opponent)
    if week.knockout is not None:
        teams.extend(week.knockout.rivals)
    return {p for t in teams for p in t.starters or ()}


class Simulation:
    """Seeded draws of what each player has left, the same for the same player and week,
    so two lineups are compared on the same games."""

    def __init__(self, week: int) -> None:
        self._week = week
        self._drawn: dict[tuple[str, Spread], NDArray[np.float64]] = {}

    def draws(self, player_id: str, position: Position | None, left: Spread) -> NDArray[np.float64]:
        key = (player_id, left)
        found = self._drawn.get(key)
        if found is None:
            rng = np.random.default_rng([self._week, zlib.crc32(player_id.encode())])
            mean, variance = left.mean, left.variance
            if mean <= 0.0 or variance <= 0.0:
                found = np.full(DRAWS, max(mean, 0.0))
            elif position in SYMMETRIC:
                found = rng.normal(mean, math.sqrt(variance), DRAWS)
            else:
                shape = max(mean * mean / variance, MIN_SHAPE)
                found = rng.gamma(shape, mean / shape, DRAWS)
            self._drawn[key] = found
        return found


def beats(mine: NDArray[np.float64], theirs: NDArray[np.float64]) -> float:
    """The chance ``mine`` outscores ``theirs``; a tie is half."""
    margin = np.round(mine - theirs, 6)
    return float((margin > 0).mean() + 0.5 * (margin == 0).mean())


def total_draws(draws: Collection[NDArray[np.float64]], banked: float) -> NDArray[np.float64]:
    out = np.full(DRAWS, banked)
    for one in draws:
        out = out + one
    return out
