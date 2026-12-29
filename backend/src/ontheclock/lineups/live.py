"""The week once games have started (docs/LINEUP.md, "During the games"). Pure: no I/O.

A player whose game has kicked off is locked. What he has scored counts as it stands, and
what is left of his game is his projection and variance times the share of the game left,
estimated from the kickoff time.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

import numpy as np
from numpy.typing import NDArray
from scipy.fft import irfft, next_fast_len, rfft
from scipy.special import gammainc, ndtr

from ontheclock.domain.enums import Position
from ontheclock.lineups.league import LineupTeam, LineupWeek, Live
from ontheclock.lineups.odds import MIN_SHAPE, SYMMETRIC, Spread, total, win_chance
from ontheclock.waivers.defenders import SITS_OUT, Defender
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import WeekLines

GAME = timedelta(minutes=195)
"""How long a game is taken to last, from kickoff."""
OVER = timedelta(minutes=240)
"""Overtime and delays run long, so a game isn't taken as finished before this."""
STILL_LEFT = 0.03
"""The share still to come of a game past :data:`GAME` but not yet :data:`OVER`."""
FEW_LEFT = 6
"""With fewer players than this left on both sides, a bell curve is poor, so the matchup
is worked out from each player's own curve."""
STEP = 0.05
"""The grid, in points, the few scores left are worked out on."""

NO_SCHEDULE = (
    "The NFL schedule couldn't be read, so games already played aren't taken into account."
)
NO_SCORES = "Some games have started, but their scores aren't here, so they aren't included."


def share_left(kickoff: datetime, at: datetime) -> float:
    """How much of a game is still to be played at ``at``."""
    if at - kickoff >= OVER:
        return 0.0
    return min(1.0, max(STILL_LEFT, 1.0 - (at - kickoff) / GAME))


def live_week(week: LineupWeek, games: WeekLines | None, now: datetime) -> LineupWeek:
    """``week`` with what the games say at ``now``. Before the first kickoff it is
    returned as it is."""
    if week.out:
        return week
    if games is None:
        return replace(week, live=Live(started=week.locked, note=NO_SCHEDULE))
    games = games.as_played(now)
    started = week.locked | {p for p, x in week.players.items() if games.started(x.team, now)}
    defenders = {p: week.defenders[p] for p in _rostered(week) & week.defenders.keys()}
    defenders = {p: d for p, d in defenders.items() if p not in week.players}
    started |= {p for p, d in defenders.items() if games.started(d.team, now)}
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
    _count_unrated(week, share, points, games, at)
    # What is over and what began after the read come from the clock now, not the read.
    unscored: set[str] = set()
    ended: set[str] = set()
    finished: set[str] = set()
    for player_id in started:
        player = week.players.get(player_id)
        game = None if player is None or player.team is None else games.games.get(player.team)
        if game is None:
            continue
        over = share_left(game.kickoff, now) <= 0.0
        if over:
            finished.add(player_id)
        if week.scored_at is None:
            continue
        if game.kickoff >= at:
            unscored.add(player_id)  # began after the read: no score in it
        elif over and share_left(game.kickoff, at) > 0.0:
            ended.add(player_id)  # on at the read, over now: the score stops mid-game
    finished |= {p for p, d in defenders.items() if _over(games, d.team, now)}
    starters = _starters(week)
    if week.best_ball:  # anyone on a roster can count
        starters |= {p for t in (week.mine, week.opponent) if t is not None for p in t.active}
    pending = {p for p in starters if _to_play(week, games, p, now)}
    unscored &= starters
    ended &= starters
    return replace(
        week,
        live=Live(
            frozenset() if week.best_ball else frozenset(started),  # best ball: no one is locked
            share,
            points,
            scores=True,
            unscored=frozenset(unscored),
            ended=frozenset(ended),
            finished=frozenset(finished),
            pending=frozenset(pending),
            as_of=week.scored_at if unscored or ended else None,
        ),
    )


def _to_play(week: LineupWeek, games: WeekLines, player_id: str, now: datetime) -> bool:
    """Whether his game isn't over. A defender we don't rate has one too, where we know his
    club, unless he can't play."""
    player: LivePlayer | Defender | None = week.players.get(player_id)
    if player is None:
        player = week.defenders.get(player_id)
        if player is not None and player.injury in SITS_OUT:
            return False
    game = None if player is None or player.team is None else games.games.get(player.team)
    return game is not None and share_left(game.kickoff, now) > 0.0


def _over(games: WeekLines, team: str | None, now: datetime) -> bool:
    game = None if team is None else games.games.get(team)
    return game is not None and share_left(game.kickoff, now) <= 0.0


def _count_unrated(
    week: LineupWeek,
    share: dict[str, float],
    points: dict[str, float],
    games: WeekLines,
    at: datetime,
) -> None:
    """A starter we don't rate (a defensive player) still scored for his team: his points
    count as they stand and nothing is left to play (issue #1226). Sleeper sends 0 for
    everybody before kickoff, so a 0 counts only once his club's game has begun, where we
    know his club."""
    for player_id in _starters(week):
        if not week.scored or player_id not in week.scored or player_id in week.players:
            continue
        defender = week.defenders.get(player_id)
        if defender is not None and defender.team is not None and not week.scored[player_id]:
            game = games.games.get(defender.team)
            if game is None or game.kickoff > at:
                continue
        share[player_id], points[player_id] = 0.0, week.scored[player_id]


def _rostered(week: LineupWeek) -> set[str]:
    teams = [week.mine] if week.opponent is None else [week.mine, week.opponent]
    return {p for t in teams for p in t.active}


def _starters(week: LineupWeek) -> set[str]:
    teams: list[LineupTeam] = [week.mine]
    if week.opponent is not None:
        teams.append(week.opponent)
    if week.knockout is not None:
        teams.extend(week.knockout.rivals)
    return {p for t in teams for p in t.starters or ()}


class Remaining:
    """The chance one lineup outscores another from what each player has left, worked out
    over their score curves on a fine grid rather than drawn at random: a swap between two
    players must differ by the curves, not by luck."""

    def __init__(self) -> None:
        self._curves: dict[tuple[bool, Spread], tuple[int, NDArray[np.float64]]] = {}

    def _curve(self, position: Position | None, left: Spread) -> tuple[int, NDArray[np.float64]]:
        """(first grid step, chance of each step) of a score."""
        symmetric = position in SYMMETRIC
        found = self._curves.get((symmetric, left))
        if found is None:
            mean, sd = left.mean, math.sqrt(left.variance)
            low = math.floor((mean - 6.0 * sd) / STEP) if symmetric else 0
            high = math.ceil((mean + 10.0 * sd + 10.0) / STEP)
            edges = (np.arange(low, high) + 0.5) * STEP
            if symmetric:
                below = ndtr((edges - mean) / sd)
            else:
                shape = max(mean * mean / left.variance, MIN_SHAPE)
                below = gammainc(shape, edges * shape / mean)
            chances = np.diff(below, prepend=0.0, append=1.0)
            found = self._curves[(symmetric, left)] = (low, chances)
        return found

    def chance(
        self,
        mine: Sequence[tuple[Position | None, Spread]],
        theirs: Sequence[tuple[Position | None, Spread]],
        ahead: float,
    ) -> float:
        """My chance to finish in front, ``ahead`` points up so far; a tie is half."""
        curves = [(*self._curve(p, s), False) for p, s in mine if _varies(s)]
        curves += [(*self._curve(p, s), True) for p, s in theirs if _varies(s)]
        if not curves:
            margin = round(ahead, 6)
            return 0.5 if margin == 0.0 else float(margin > 0.0)
        first, margin_curve = 0, np.ones(1)
        for low, chances, against in curves:
            if against:  # their points count against the margin
                low, chances = -(low + len(chances) - 1), chances[::-1]
            first += low
            margin_curve = _convolve(margin_curve, chances)
        # From the lower edge of the first step, where nothing is below, so that a level
        # game reads the same from both sides.
        edges = (first + np.arange(len(margin_curve) + 1) - 0.5) * STEP
        steps = np.concatenate(([0.0], np.cumsum(margin_curve)))
        below = np.interp(-ahead, edges, steps, left=0.0, right=1.0)
        return float(min(1.0, max(0.0, 1.0 - below)))


def _convolve(a: NDArray[np.float64], b: NDArray[np.float64]) -> NDArray[np.float64]:
    """``scipy.signal.fftconvolve`` of two rows of numbers, to the last bit. Importing
    ``scipy.signal`` (and ``scipy.stats`` with it) costs some 27 MB of memory."""
    if len(a) == 1 or len(b) == 1:
        return a * b
    n = len(a) + len(b) - 1
    size = next_fast_len(n, True)
    return np.asarray(irfft(rfft(a, size) * rfft(b, size), size)[:n], dtype=np.float64)


def _varies(left: Spread) -> bool:
    return left.mean > 0.0 and left.variance > 0.0


@dataclass(frozen=True)
class Side:
    """One lineup of a game at this moment."""

    points: float
    """What it has scored."""
    left: tuple[tuple[Position | None, Spread], ...]
    """What each player has still to score."""
    scores: bool = False
    """Games have started and their scores are counted."""

    def total(self) -> Spread:
        rest = total(spread for _, spread in self.left)
        return Spread(self.points + rest.mean, rest.variance)


def side_chance(mine: Side, theirs: Side) -> float:
    """The chance ``mine`` outscores ``theirs``, as the Lineup tab works it out: a bell
    curve, or each player's own curve when few are left."""
    left = sum(spread.mean > 0.0 for _, spread in (*mine.left, *theirs.left))
    if not (mine.scores or theirs.scores) or left >= FEW_LEFT:
        return win_chance(mine.total(), theirs.total())
    return Remaining().chance(mine.left, theirs.left, mine.points - theirs.points)
