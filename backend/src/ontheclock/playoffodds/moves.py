"""Playoff and title odds from the current week on, and what a roster move does to them.

:mod:`ontheclock.playoffodds.weekly` reads a team's level off its points so far, which
can't see a trade or a waiver pickup. Here each team's weeks still to play come from
its **roster**: every remaining week each simulated season fields the best lineup the
team can from the players who play that week, with any slot it can't fill better
taken by a waiver pickup at the league's :attr:`LeagueState.wire` rate. A roster move
changes the players, so it changes the lineups, so it changes the odds.

**Players.** A player's scoring rate for the rest of the season is his expected points
per game times ``1 + spread x TALENT_SCALE x z`` (``z`` standard normal, never below 0;
the spread is his position's preseason
:data:`~ontheclock.valuation.replacement.OUTCOME_SPREAD`, scaled down because games
already played tell part of the story). He plays a week with the chance the caller
gives (0 on a bye, below 1 when hurt or doubtful), and a week's points are that rate
times a gamma draw with his position's week-to-week swing
(:data:`~ontheclock.report.simulate.WEEKLY_CV`). The lineup each week is picked by the
season's true rates among players who play, like :mod:`ontheclock.report.simulate`.

**Weeks already played** keep their real points and results; the weeks left are
played on the league's real schedule (a random round-robin for weeks whose pairings
are not known yet), then the playoffs, by
:func:`~ontheclock.playoffodds.weekly.play_out` (wins, points, divisions, median game,
bracket, re-seeding).

**Common random numbers.** Every random draw is tied to what it is for: a player's
draws to his id, a waiver fill to its team and slot, an unknown week's pairings to the
week. Two runs that differ by one move share every other draw, so the difference in
odds is the move's effect and not two independent samples' noise. The interval of a
delta comes from the spread of the paired difference over batches of seasons.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

import numpy as np
from numpy.typing import NDArray

from ontheclock.backtest.season import SeasonFormat, round_robin
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.playoffodds.weekly import play_out
from ontheclock.report.simulate import DEFAULT_CV, DEFAULT_SPREAD, WEEKLY_CV
from ontheclock.valuation.replacement import OUTCOME_SPREAD

__all__ = [
    "BATCHES",
    "MAX_SIMULATIONS",
    "SIMULATIONS",
    "TALENT_SCALE",
    "LeagueState",
    "Move",
    "OddsDelta",
    "OddsPlayer",
    "OddsRun",
    "RosterChange",
    "TeamDelta",
    "odds_delta",
    "simulate_from_week",
    "slot_order",
]

SIMULATIONS = 2_000
"""Seasons played for a league's odds."""

MAX_SIMULATIONS = 20_000
"""More than any caller needs; more is a bug upstream."""

BATCHES = 20
"""Batches the seasons are split into for the interval of a delta."""

TALENT_SCALE = 1.0
"""How much of a position's preseason outcome spread is still unknown about a
player's rate for the rest of the season (tuned on the tune half of the crawled
seasons; see docs/PLAYOFF_ODDS.md, "Odds for a roster move")."""

INTERVAL_Z = 1.645
"""A 90% interval."""


@dataclass(frozen=True)
class OddsPlayer:
    """A rostered player as the rest of the season sees him."""

    player_id: str
    position: Position | None
    per_game: float
    """Expected points in a game he plays."""
    plays: tuple[float, ...]
    """Chance he plays each week still to play (first the next week), 0 on a bye."""

    def __post_init__(self) -> None:
        if not math.isfinite(self.per_game):
            raise ValueError(f"points per game of {self.player_id} must be a number")
        if any(not 0.0 <= p <= 1.0 for p in self.plays):
            raise ValueError(f"chances to play of {self.player_id} must be 0 to 1")


@dataclass(frozen=True)
class LeagueState:
    """A league as it stands after :attr:`played` weeks."""

    fmt: SeasonFormat
    played: int
    """Weeks of the season (regular then playoffs) already played."""
    points: NDArray[np.float64]
    """Real points per team (rows) and played week (columns)."""
    opponent: NDArray[np.int64]
    """``opponent[w, t]``: team ``t``'s opponent in regular week ``w``, -1 for a bye,
    -2 when that week's pairings are not known yet."""
    rosters: tuple[tuple[OddsPlayer, ...], ...]
    """Each team's players."""
    slots: tuple[RosterSlot, ...]
    """The league's starting slots, one per starter."""
    wire: Mapping[Position, float]
    """Points per game a waiver pickup scores, per position."""
    lineups: Mapping[int, tuple[str, ...]] = field(default_factory=dict)
    """Team -> the starters it has set for the next week; a team not listed plays its
    best lineup."""

    def __post_init__(self) -> None:
        teams = len(self.rosters)
        if not 0 <= self.played < self.fmt.weeks:
            raise ValueError(f"played weeks must be 0 to {self.fmt.weeks - 1}")
        if self.points.shape != (teams, self.played):
            raise ValueError("points need a row per team and a column per played week")
        if self.opponent.shape != (self.fmt.regular_weeks, teams):
            raise ValueError("the schedule needs a row per regular week, a column per team")
        if self.fmt.playoff_teams > teams:
            raise ValueError(f"{self.fmt.playoff_teams} playoff teams in a league of {teams}")
        if self.fmt.divisions and len(self.fmt.divisions) != teams:
            raise ValueError("divisions must name one per team")
        if not np.isfinite(self.points).all():
            raise ValueError("played points must be numbers")
        for w in range(min(self.played, self.fmt.regular_weeks)):
            if (self.opponent[w] == -2).any():
                raise ValueError(f"week {w + 1} was played but its pairings are unknown")
        for roster in self.rosters:
            for player in roster:
                if len(player.plays) != self.remaining:
                    raise ValueError(f"{player.player_id} needs a chance for each week left")
        for team in self.lineups:
            if not 0 <= team < teams:
                raise ValueError(f"no team {team}")

    @property
    def teams(self) -> int:
        return len(self.rosters)

    @property
    def remaining(self) -> int:
        return self.fmt.weeks - self.played


@dataclass(frozen=True)
class RosterChange:
    """Players one team adds and drops."""

    team: int
    add: tuple[OddsPlayer, ...] = ()
    drop: tuple[str, ...] = ()


@dataclass(frozen=True)
class Move:
    """A waiver add/drop (one change), a trade (one change per team), or a lineup for
    the next week (``lineup``: team and its starters)."""

    changes: tuple[RosterChange, ...] = ()
    lineup: tuple[int, tuple[str, ...]] | None = None

    def apply(self, state: LeagueState) -> LeagueState:
        rosters = list(state.rosters)
        for change in self.changes:
            if not 0 <= change.team < state.teams:
                raise ValueError(f"no team {change.team}")
            have = {p.player_id for p in rosters[change.team]}
            missing = [p for p in change.drop if p not in have]
            if missing:
                raise ValueError(f"team {change.team} does not have {', '.join(missing)}")
            kept = tuple(p for p in rosters[change.team] if p.player_id not in change.drop)
            ids = {p.player_id for p in kept}
            if any(p.player_id in ids for p in change.add):
                raise ValueError(f"team {change.team} already has a player it adds")
            rosters[change.team] = kept + change.add
        lineups = dict(state.lineups)
        if self.lineup is not None:
            team, starters = self.lineup
            if not 0 <= team < state.teams:
                raise ValueError(f"no team {team}")
            have = {p.player_id for p in rosters[team]}
            if any(p not in have for p in starters):
                raise ValueError(f"team {team} starts a player it does not have")
            if len(starters) > len([s for s in state.slots if s.is_starter]):
                raise ValueError(f"team {team} starts more players than it has slots")
            lineups[team] = starters
        return replace(state, rosters=tuple(rosters), lineups=lineups)

    @property
    def teams(self) -> frozenset[int]:
        moved = {c.team for c in self.changes}
        if self.lineup is not None:
            moved.add(self.lineup[0])
        return frozenset(moved)


@dataclass(frozen=True)
class OddsRun:
    """One league's simulated seasons: the odds, and what a delta reuses."""

    state: LeagueState
    seed: int
    weeks: NDArray[np.float64]
    """Simulated points per season, team and week still to play."""
    opponent: NDArray[np.int64]
    """The schedule each season plays (season, regular week, team)."""
    made: NDArray[np.float64]
    """Per batch (rows) and team, seasons in which it made the playoffs."""
    won: NDArray[np.float64]

    @property
    def sims(self) -> int:
        return int(self.weeks.shape[0])

    @property
    def playoffs(self) -> NDArray[np.float64]:
        result: NDArray[np.float64] = self.made.sum(axis=0) / self.sims
        return result

    @property
    def titles(self) -> NDArray[np.float64]:
        result: NDArray[np.float64] = self.won.sum(axis=0) / self.sims
        return result


@dataclass(frozen=True)
class TeamDelta:
    team: int
    playoffs: tuple[float, float]
    """Odds before and after the move."""
    title: tuple[float, float]
    playoffs_interval: tuple[float, float]
    """90% interval of the change in playoff odds."""
    title_interval: tuple[float, float]

    @property
    def playoffs_change(self) -> float:
        return self.playoffs[1] - self.playoffs[0]

    @property
    def title_change(self) -> float:
        return self.title[1] - self.title[0]


@dataclass(frozen=True)
class OddsDelta:
    teams: tuple[TeamDelta, ...]
    after: OddsRun


# ------------------------------------------------------------------ random draws


def _stream(seed: int, *key: str | int) -> np.random.Generator:
    """A generator tied to ``key``: the same key gives the same draws in every run."""
    text = "\x1f".join(str(k) for k in key).encode()
    digest = int.from_bytes(hashlib.blake2b(text, digest_size=8).digest(), "big")
    return np.random.default_rng([seed, digest])


def _cv(position: Position | None) -> float:
    return WEEKLY_CV.get(position, DEFAULT_CV) if position else DEFAULT_CV


def _spread(position: Position | None) -> float:
    return OUTCOME_SPREAD.get(position, DEFAULT_SPREAD) if position else DEFAULT_SPREAD


def _gamma(cv: float, rng: np.random.Generator, size: tuple[int, ...]) -> NDArray[np.float64]:
    shape = 1.0 / (cv * cv)
    out: NDArray[np.float64] = rng.gamma(shape, 1.0 / shape, size=size)
    return out


@dataclass(frozen=True)
class _Draws:
    rate: NDArray[np.float64]
    """True rate per season."""
    weekly: NDArray[np.float64]
    """Points per season and week if he plays."""
    plays: NDArray[np.bool_]


def _player(player: OddsPlayer, sims: int, seed: int, talent: float) -> _Draws:
    rng = _stream(seed, "player", player.player_id)
    weeks = len(player.plays)
    z = rng.standard_normal(sims)
    gamma = _gamma(_cv(player.position), rng, (sims, weeks))
    u = rng.random((sims, weeks))
    rate = max(0.0, player.per_game) * np.maximum(0.0, 1.0 + _spread(player.position) * talent * z)
    return _Draws(rate, gamma * rate[:, None], u < np.asarray(player.plays)[None, :])


def slot_order(slots: Sequence[RosterSlot]) -> list[RosterSlot]:
    """Starting slots in the order they are filled: fixed slots first, then flex slots
    from the narrowest to the widest (as :func:`ontheclock.report.simulate.lineup_order`)."""
    return sorted(
        (s for s in slots if s.is_starter),
        key=lambda slot: (len(slot.eligible), list(RosterSlot).index(slot)),
    )


def _team_weeks(
    state: LeagueState, team: int, sims: int, seed: int, talent: float
) -> NDArray[np.float64]:
    """One team's lineup points per season and week still to play."""
    roster = state.rosters[team]
    weeks = state.remaining
    total = np.zeros((sims, weeks))
    draws = [_player(p, sims, seed, talent) for p in roster]
    count = len(roster)
    if count:
        weekly = np.stack([d.weekly for d in draws], axis=2)
        free = np.stack([d.plays for d in draws], axis=2)
        rank = np.broadcast_to(np.stack([d.rate for d in draws], axis=1)[:, None, :], free.shape)
    else:
        weekly = np.zeros((sims, weeks, 0))
        free = np.zeros((sims, weeks, 0), dtype=bool)
        rank = np.zeros((sims, weeks, 0))
    set_lineup = state.lineups.get(team)
    if set_lineup is not None:
        # The set lineup plays the next week, whatever the season's rates say.
        ids = [p.player_id for p in roster]
        starters = np.array([pid in set_lineup for pid in ids], dtype=bool)
        total[:, 0] = (weekly[:, 0, :] * (free[:, 0, :] & starters[None, :])).sum(axis=1)
        free = free.copy()
        free[:, 0, :] = False
    for index, slot in enumerate(slot_order(state.slots)):
        options = [(state.wire[p], p) for p in slot.eligible if p in state.wire]
        wire_rate, wire_position = max(options, default=(0.0, None), key=lambda o: o[0])
        rng = _stream(seed, "wire", team, index)
        wire_points = (
            wire_rate * _gamma(_cv(wire_position), rng, total.shape)
            if wire_position is not None and wire_rate > 0
            else np.zeros(total.shape)
        )
        if set_lineup is not None:
            wire_points[:, 0] = 0.0  # the set lineup's empty slots score nothing
        if not count:
            total += wire_points
            continue
        eligible = np.array([p.position in slot.eligible for p in roster])
        candidates = np.where(free & eligible, rank, -np.inf)
        best = candidates.argmax(axis=2)
        best_rate = np.take_along_axis(candidates, best[..., None], axis=2)[..., 0]
        starts = best_rate > wire_rate
        mine = np.take_along_axis(weekly, best[..., None], axis=2)[..., 0]
        total += np.where(starts, mine, wire_points)
        seated = np.zeros_like(free)
        np.put_along_axis(seated, best[..., None], starts[..., None], axis=2)
        free = free & ~seated
    return total


def _schedule(state: LeagueState, sims: int, seed: int) -> NDArray[np.int64]:
    regular = state.fmt.regular_weeks
    opponent = np.broadcast_to(state.opponent, (sims, regular, state.teams)).copy()
    for w in range(regular):
        if (state.opponent[w] == -2).any():
            rng = _stream(seed, "schedule", w)
            for s in range(sims):
                opponent[s, w] = round_robin(state.teams, 1, rng)[0]
    return opponent


def _batched(
    state: LeagueState,
    weeks: NDArray[np.float64],
    opponent: NDArray[np.int64],
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    sims = weeks.shape[0]
    known = np.broadcast_to(state.points[None, :, :], (sims, state.teams, state.played))
    scored = np.concatenate([known, weeks], axis=2)
    batches = min(BATCHES, sims)
    made = np.zeros((batches, state.teams))
    won = np.zeros((batches, state.teams))
    for b, part in enumerate(np.array_split(np.arange(sims), batches)):
        made[b], won[b] = play_out(scored[part], opponent[part], state.fmt)
    return made, won


def simulate_from_week(
    state: LeagueState,
    *,
    sims: int = SIMULATIONS,
    seed: int = 0,
    talent: float = TALENT_SCALE,
) -> OddsRun:
    """Play the rest of the season ``sims`` times from where ``state`` stands."""
    if not 1 <= sims <= MAX_SIMULATIONS:
        raise ValueError(f"sims must be 1 to {MAX_SIMULATIONS}")
    weeks = np.stack(
        [_team_weeks(state, t, sims, seed, talent) for t in range(state.teams)], axis=1
    )
    opponent = _schedule(state, sims, seed)
    made, won = _batched(state, weeks, opponent)
    return OddsRun(state, seed, weeks, opponent, made, won)


def _sizes(sims: int) -> NDArray[np.float64]:
    """Seasons in each batch, as :func:`_batched` splits them."""
    batches = min(BATCHES, sims)
    return np.array([len(p) for p in np.array_split(np.arange(sims), batches)], dtype=float)


def _interval(
    before: NDArray[np.float64], after: NDArray[np.float64], sims: int
) -> tuple[float, float]:
    """90% interval of the change, from the per-batch paired differences."""
    batches = before.shape[0]
    diff = (after - before) / _sizes(sims)
    mean = float(diff.mean())
    if batches < 2:
        return (mean, mean)
    half = INTERVAL_Z * float(diff.std(ddof=1)) / math.sqrt(batches)
    return (round(mean - half, 4), round(mean + half, 4))


def odds_delta(
    state: LeagueState,
    move: Move,
    *,
    base: OddsRun | None = None,
    sims: int = SIMULATIONS,
    seed: int = 0,
    talent: float = TALENT_SCALE,
) -> OddsDelta:
    """Every team's odds before and after ``move``. Pass ``base`` (a run of ``state``)
    to reuse it: only the teams the move touches are played again."""
    if base is None:
        base = simulate_from_week(state, sims=sims, seed=seed, talent=talent)
    elif base.state is not state:
        raise ValueError("the base run is of another state")
    after_state = move.apply(state)
    weeks = base.weeks.copy()
    for team in move.teams:
        weeks[:, team, :] = _team_weeks(after_state, team, base.sims, base.seed, talent)
    made, won = _batched(after_state, weeks, base.opponent)
    after = OddsRun(after_state, base.seed, weeks, base.opponent, made, won)
    teams = tuple(
        TeamDelta(
            team=t,
            playoffs=(round(float(base.playoffs[t]), 4), round(float(after.playoffs[t]), 4)),
            title=(round(float(base.titles[t]), 4), round(float(after.titles[t]), 4)),
            playoffs_interval=_interval(base.made[:, t], made[:, t], base.sims),
            title_interval=_interval(base.won[:, t], won[:, t], base.sims),
        )
        for t in range(state.teams)
    )
    return OddsDelta(teams, after)
