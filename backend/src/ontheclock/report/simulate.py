"""Seasons played out week by week from drafted rosters, many times over.

A season projection says how many points a player is worth on average. A fantasy
season is won one week at a time, by the lineup a team can field that week, so this
module plays each roster's season :attr:`SimSettings.seasons` times:

* **How good the player really is.** Each season a player's scoring rate is his
  projected rate times ``1 + spread x z`` (``z`` standard normal, never below 0), with
  the measured :data:`~ontheclock.valuation.replacement.OUTCOME_SPREAD` of his
  position: preseason projections miss by about that much even for players who stay
  healthy.
* **Games missed.** Each player misses a block of weeks drawn from :data:`MISSED`, at a
  random point in the season (a defense misses none), and sits out his NFL team's bye
  week, shared with his teammates and drawn at random each season. A player the
  research expects to miss games misses at least that many.
* **One week's points** are his rate that season times a gamma draw with mean 1 and
  his position's week-to-week :data:`WEEKLY_CV`.
* **The lineup** each week is the best one the team can field from players who play
  that week, slot by slot, ranked by the season's true rates (a manager learns over a
  season who is good, not who will have a big week). Any slot the roster can't fill
  better is filled from the waiver wire, at the :data:`wire <SimTeam>` rate the
  caller gives per position. Fixed slots are filled first, then flex slots from the
  narrowest to the widest, which is the best lineup whenever the flex slots nest
  (RB/WR/TE inside a superflex); a league with both a WR/RB and a WR/TE flex may get a
  lineup a hair short of its best.

The weekly points then go to :mod:`ontheclock.backtest.season`'s rules (all-play win
rate, random round-robin schedules, the platforms' fixed playoff bracket) for each
team's weekly win rate, playoff odds and title odds. The season is the league's own
when the caller has it (:meth:`~ontheclock.backtest.season.SeasonFormat.for_settings`:
regular weeks, playoff teams, two-week rounds, re-seeding, a median game, divisions),
else the common one for the league's size. Either way at least :data:`SEASON_WEEKS` weeks are
played, so a league whose settings match the common format gets the very same odds.

What is left out on purpose: trades, waiver pickups that become starters (the wire
rate is the same for everyone), and the order of a player's good and bad weeks. They
widen real outcomes further, so the odds here are if anything still too sure.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ontheclock.backtest.season import (
    SeasonFormat,
    champion,
    division_winners_first,
    median_wins,
    round_robin,
)
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import MAX_SEASON_WEEKS, RosterRequirements
from ontheclock.valuation.findings import SEASON_GAMES
from ontheclock.valuation.replacement import OUTCOME_SPREAD

__all__ = [
    "BYE_WEEKS",
    "DEFAULT_CV",
    "DEFAULT_SPREAD",
    "MAX_SEASONS",
    "MISSED",
    "SEASON_WEEKS",
    "WEEKLY_CV",
    "SeasonsPlayed",
    "SimPlayer",
    "SimSettings",
    "SimTeam",
    "lineup_order",
    "play_seasons",
]

SEASON_WEEKS = 17
"""Weeks of the common fantasy season (NFL weeks 1 to 17): the regular season and
playoffs. A league whose season runs into week 18 plays 18."""

BYE_WEEKS = (4, 13)
"""Bye weeks fall between NFL weeks 5 and 14 (indexes 4 to 13, both included)."""

MAX_SEASONS = 20_000
"""More simulated seasons than any report needs; more is a bug upstream."""

MISSED: tuple[int, ...] = (150, 44, 36, 27, 17, 15, 6, 11, 15, 9, 2, 1, 5, 2, 1, 1, 2)
"""How many players missed 0, 1, 2, ... 16 of their team's sixteen games in fantasy
weeks 1 to 17 (bye left out): the quarterbacks, running backs, receivers, tight ends
and kickers projected inside two ten-team lineups (24 / 48 / 60 / 24 / 16), in 2024
and 2025, 344 player-seasons in all, 2.4 games missed on average. Positions are
pooled: apart, backs missed 2.6, receivers 2.5, tight ends 2.3, kickers 2.2 and
quarterbacks 2.0, too close for 16 to 48 player-seasons each to tell apart. Defenses
never miss a game."""

WEEKLY_CV: Mapping[Position, float] = {
    Position.QB: 0.41,
    Position.RB: 0.57,
    Position.WR: 0.60,
    Position.TE: 0.63,
    Position.K: 0.58,
    Position.DEF: 0.83,
}
"""A player's week-to-week swing: the standard deviation of his weekly points over his
mean, in the weeks he played. Averaged over the same players as :data:`MISSED`
(those with six games or more), 2024 and 2025 (each season alone within 0.04)."""

DEFAULT_CV = 0.6
"""The weekly swing at a position :data:`WEEKLY_CV` does not list."""
DEFAULT_SPREAD = 0.3
"""The season spread at a position ``OUTCOME_SPREAD`` does not list."""


@dataclass(frozen=True)
class SimPlayer:
    """A rostered player as the season sees him."""

    player_id: str
    position: Position | None
    points: float
    """Projected season points, over :attr:`games` games."""
    nfl_team: str | None = None
    games: float = float(SEASON_GAMES)
    """The games the projection counts him for: a full season unless the research
    expects him to miss some, and then he misses at least those."""

    def __post_init__(self) -> None:
        if not math.isfinite(self.points) or not math.isfinite(self.games):
            raise ValueError(f"points and games of {self.player_id} must be numbers")
        if not 0 < self.games <= SEASON_GAMES:
            raise ValueError(
                f"games of {self.player_id} must be above 0 and at most {SEASON_GAMES}"
            )

    @property
    def rate(self) -> float:
        """Points in a game he plays."""
        return max(0.0, self.points) / self.games

    @property
    def known_missed(self) -> int:
        return max(0, min(SEASON_GAMES - 1, round(SEASON_GAMES - self.games)))


@dataclass(frozen=True)
class SimTeam:
    players: tuple[SimPlayer, ...]


@dataclass(frozen=True)
class SimSettings:
    seasons: int = 2_000
    """Seasons played. Title odds move by about half a point between runs at 2,000."""
    schedules: int = 200
    """Different random schedules, reused round-robin across the seasons."""
    seed: int | None = 0
    """A fixed seed by default: the same draft gets the same report every time."""

    def __post_init__(self) -> None:
        if not 1 <= self.seasons <= MAX_SEASONS:
            raise ValueError(f"seasons must be between 1 and {MAX_SEASONS}")
        if self.schedules < 1:
            raise ValueError("schedules must be >= 1")


@dataclass(frozen=True)
class SeasonsPlayed:
    """What the simulated seasons came to, per team (in the order given)."""

    points: NDArray[np.float64]
    """Regular-season points, per season (rows) and team (columns)."""
    win_rate: NDArray[np.float64]
    """All-play share of weekly games won over the regular season, per season and team."""
    seed: NDArray[np.int64]
    """Final regular-season place (0 = first) per season and team, by wins then points
    on that season's schedule."""
    playoffs: NDArray[np.float64] | None
    """Per team, the share of seasons it made the playoffs (``None``: no format given
    and the league is too small for playoffs by the common one)."""
    titles: NDArray[np.float64] | None
    fmt: SeasonFormat | None


def lineup_order(roster: RosterRequirements) -> list[RosterSlot]:
    """The league's starting slots one by one, in the order they are filled: fixed
    slots first, then flex slots from the narrowest to the widest."""
    slots = [slot for slot, count in roster.slots.items() if slot.is_starter for _ in range(count)]
    return sorted(slots, key=lambda slot: (len(slot.eligible), list(RosterSlot).index(slot)))


def _spread(position: Position | None) -> float:
    return OUTCOME_SPREAD.get(position, DEFAULT_SPREAD) if position else DEFAULT_SPREAD


def _cv(position: Position | None) -> float:
    return WEEKLY_CV.get(position, DEFAULT_CV) if position else DEFAULT_CV


def _missed(rng: np.random.Generator, size: tuple[int, ...]) -> NDArray[np.int64]:
    counts = np.asarray(MISSED, dtype=np.float64)
    return rng.choice(len(MISSED), size=size, p=counts / counts.sum())


def _availability(
    players: Sequence[SimPlayer],
    byes: Mapping[str | None, NDArray[np.int64]],
    seasons: int,
    span: int,
    rng: np.random.Generator,
) -> NDArray[np.bool_]:
    """Who plays which of ``span`` weeks: ``out[s, w, p]``."""
    weeks = np.arange(span)
    count = len(players)
    missed = _missed(rng, (seasons, count))
    for p, player in enumerate(players):
        if player.position is Position.DEF:
            missed[:, p] = 0
        missed[:, p] = np.maximum(missed[:, p], player.known_missed)
    start = np.floor(rng.random((seasons, count)) * (span - missed + 1)).astype(np.int64)
    out_block = (weeks[None, :, None] >= start[:, None, :]) & (
        weeks[None, :, None] < (start + missed)[:, None, :]
    )
    bye = np.empty((seasons, count), dtype=np.int64)
    for p, player in enumerate(players):
        shared = byes.get(player.nfl_team) if player.nfl_team else None
        bye[:, p] = (
            shared
            if shared is not None
            else rng.integers(BYE_WEEKS[0], BYE_WEEKS[1] + 1, size=seasons)
        )
    on_bye = weeks[None, :, None] == bye[:, None, :]
    free: NDArray[np.bool_] = ~(out_block | on_bye)
    return free


def _gamma(cv: float, rng: np.random.Generator, size: tuple[int, ...]) -> NDArray[np.float64]:
    """Draws with mean 1 and standard deviation ``cv``."""
    if cv <= 0:
        return np.ones(size)
    shape = 1.0 / (cv * cv)
    return rng.gamma(shape, 1.0 / shape, size=size)


def _team_weeks(
    team: SimTeam,
    order: Sequence[RosterSlot],
    wire: Mapping[Position, float],
    byes: Mapping[str | None, NDArray[np.int64]],
    seasons: int,
    span: int,
    rng: np.random.Generator,
) -> NDArray[np.float64]:
    """One team's lineup points per season and week, over ``span`` weeks."""
    players = team.players
    total = np.zeros((seasons, span))
    count = len(players)
    if count:
        spread = np.array(
            [
                OUTCOME_SPREAD.get(p.position, DEFAULT_SPREAD) if p.position else DEFAULT_SPREAD
                for p in players
            ]
        )
        rate = np.array([p.rate for p in players])
        true_rate = rate * np.maximum(0.0, 1.0 + spread * rng.standard_normal((seasons, count)))
        cv = [_cv(p.position) for p in players]
        weekly = (
            np.stack([_gamma(c, rng, (seasons, span)) for c in cv], axis=2) * true_rate[:, None, :]
        )
        free = _availability(players, byes, seasons, span, rng)
        rank = np.broadcast_to(true_rate[:, None, :], free.shape)
    for slot in order:
        options = [(wire[p], p) for p in slot.eligible if p in wire]
        wire_rate, wire_position = max(options, default=(0.0, None), key=lambda o: o[0])
        wire_points = (
            wire_rate * _gamma(_cv(wire_position), rng, total.shape)
            if wire_position is not None
            else np.zeros(total.shape)
        )
        if not count:
            total += wire_points
            continue
        eligible = np.array([p.position in slot.eligible for p in players])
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


def _byes(
    teams: Sequence[SimTeam], seasons: int, rng: np.random.Generator
) -> dict[str | None, NDArray[np.int64]]:
    nfl = sorted({p.nfl_team for team in teams for p in team.players if p.nfl_team})
    return {name: rng.integers(BYE_WEEKS[0], BYE_WEEKS[1] + 1, size=seasons) for name in nfl}


def _seed_order(
    points: NDArray[np.float64],
    schedule: NDArray[np.int64],
    weeks: int,
    *,
    median_game: bool = False,
    divisions: Sequence[int | None] = (),
) -> tuple[NDArray[np.int64], NDArray[np.float64]]:
    """Teams in seed order after the regular season, and their wins: the rule of
    :func:`ontheclock.backtest.season.seeds`, sorted by numpy."""
    teams = points.shape[0]
    wins = np.zeros(teams)
    for w in range(weeks):
        opponent = schedule[w]
        played = opponent >= 0
        mine = points[:, w]
        theirs = points[np.maximum(opponent, 0), w]
        wins += np.where(played, (mine > theirs) + 0.5 * (mine == theirs), 0.0)
    if median_game:
        wins += median_wins(points, weeks)
    scored = points[:, :weeks].sum(axis=1)
    order = np.lexsort((np.arange(teams), -scored, -wins))
    if divisions:
        order = np.array(division_winners_first(order.tolist(), divisions), dtype=np.int64)
    return order, wins


def _all_play(points: NDArray[np.float64], weeks: int) -> NDArray[np.float64]:
    """Per season and team, the share of the other teams outscored each regular week."""
    regular = points[:, :, :weeks]
    teams = points.shape[1]
    if teams < 2:
        return np.zeros(points.shape[:2])
    # Rank within each week: wins = teams below, ties half.
    below = (regular[:, :, None, :] > regular[:, None, :, :]).sum(axis=2)
    tied = (regular[:, :, None, :] == regular[:, None, :, :]).sum(axis=2) - 1
    share: NDArray[np.float64] = ((below + 0.5 * tied) / (teams - 1)).mean(axis=2)
    return share


def play_seasons(
    teams: Sequence[SimTeam],
    roster: RosterRequirements,
    wire: Mapping[Position, float],
    settings: SimSettings | None = None,
    *,
    fmt: SeasonFormat | None = None,
    check: Callable[[], None] | None = None,
) -> SeasonsPlayed:
    """Play the league's season :attr:`SimSettings.seasons` times. ``wire`` is the
    weekly points a waiver pickup scores per position (in a game he plays). ``fmt``:
    the league's own season (``None``: the common one for its size). ``check`` is
    called before each team and each season; it raises to stop the calculation."""
    settings = settings or SimSettings()
    count = len(teams)
    if fmt is None:
        fmt = SeasonFormat.for_league(count, SEASON_WEEKS)
    elif fmt.playoff_teams > count:
        raise ValueError(f"{fmt.playoff_teams} playoff teams in a league of {count}")
    elif fmt.divisions and len(fmt.divisions) != count:
        raise ValueError(f"{len(fmt.divisions)} divisions given for {count} teams")
    span = max(SEASON_WEEKS, fmt.weeks if fmt is not None else 0)
    if span > MAX_SEASON_WEEKS:
        raise ValueError(f"the season runs past NFL week {MAX_SEASON_WEEKS}")
    rng = np.random.default_rng(settings.seed)
    seasons = settings.seasons
    order = lineup_order(roster)
    byes = _byes(teams, seasons, rng)
    check = check or (lambda: None)
    each = []
    for team in teams:
        check()
        each.append(_team_weeks(team, order, wire, byes, seasons, span, rng))
    weekly = np.stack(each, axis=1)  # (seasons, teams, weeks)
    regular = fmt.regular_weeks if fmt is not None else SEASON_WEEKS
    median_game = fmt is not None and fmt.median_game
    win_rate = _all_play(weekly, regular)
    seed = np.zeros((seasons, count), dtype=np.int64)
    made = np.zeros(count)
    won = np.zeros(count)
    schedules = [round_robin(count, regular, rng) for _ in range(min(settings.schedules, seasons))]
    for s in range(seasons):
        check()
        order_s, _wins = _seed_order(
            weekly[s],
            schedules[s % len(schedules)],
            regular,
            median_game=median_game,
            divisions=fmt.divisions if fmt is not None else (),
        )
        seed[s, order_s] = np.arange(count)
        if fmt is not None:
            seeded = [int(t) for t in order_s]
            made[seeded[: fmt.playoff_teams]] += 1
            won[champion(weekly[s], seeded, fmt)] += 1
    return SeasonsPlayed(
        points=weekly[:, :, :regular].sum(axis=2),
        win_rate=win_rate,
        seed=seed,
        playoffs=made / seasons if fmt is not None else None,
        titles=won / seasons if fmt is not None else None,
        fmt=fmt,
    )
