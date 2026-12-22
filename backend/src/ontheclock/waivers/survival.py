"""Waiver bids for guillotine (Knockout) leagues: what raises the chance of winning.

In these leagues the lowest score each week is out and that roster goes to waivers, so a
move is worth what it adds to the chance of being the last team standing, not lineup
points. The rest of the season is played many times over (``worlds``): waiver runs,
free pickups, lineups, scores, and the knock-out, week by week. Each plan for this
week's run is played in the same worlds (same injuries, scores and rival habits), so the
difference between two plans is the plans' alone.

Projections come from the caller's :class:`~ontheclock.waivers.knowledge.Outlook` (the
live one or the backtest's); there is no second projection here. What rivals do is a
guess: every such number is in :class:`Assumptions` and is listed in the answer.

Method, assumptions and test results: docs/WAIVERS.md, "Guillotine leagues".
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace

import numpy as np
from numpy.typing import NDArray
from scipy.special import ndtri

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers.knowledge import Outlook

Floats = NDArray[np.float64]
Ints = NDArray[np.intp]
Bools = NDArray[np.bool_]

SPREAD: Mapping[Position, tuple[float, float]] = {
    Position.QB: (5.6, 0.1),
    Position.RB: (3.7, 0.29),
    Position.WR: (3.3, 0.32),
    Position.TE: (2.15, 0.42),
    Position.K: (4.5, 0.0),
    Position.DEF: (6.0, 0.0),
}
"""A player's weekly standard deviation as ``a + b * mean``, by position. QB to TE were
fitted on 2020-2022 weekly PPR points (players with 8+ games averaging 4+); K and DEF
are round guesses."""
OTHER_SPREAD = (3.5, 0.3)

MAX_TEAMS = 32
MAX_WEEKS = 18
MAX_PLAYERS = 1200
FREE_PER_POSITION = 14
"""Free agents kept per position (the best by expected points over the weeks left)."""
HORIZON = 4
"""Weeks ahead a team looks when it values a claim."""
FULL_WORLDS_UP_TO = 48
"""Teams x weeks left up to which every world asked for is played; a longer season costs
more per world, so fewer are played (never under :data:`FEWEST_WORLDS`)."""
FEWEST_WORLDS = 200


@dataclass(frozen=True)
class Assumptions:
    """Every guess about how others behave (and about luck beyond the projections)."""

    rival_bids_chance: float = 0.75
    """Chance a rival takes part in a given waiver run."""
    rival_low_share: float = 0.0
    rival_high_share: float = 0.5
    """A rival wanting a player bids between these shares of its money, scaled by how
    much the player helps."""
    rival_full_gain: float = 3.0
    """Points a week a player must add for a rival to bid its full chosen share."""
    rival_noise: float = 0.15
    """How differently rivals rate players (log standard deviation)."""
    rival_claims: int = 2
    """Most claims a rival makes in one run."""
    free_pickup_me: float = 0.9
    """Chance I fill a hole with a free agent in a week."""
    free_pickup_rival: float = 0.6
    """... and a rival does."""
    projection_error: float = 0.1
    """How wrong a player's projection may be all season (log standard deviation)."""
    availability_memory: float = 0.6
    """How much a player out one week tends to stay out the next (0 none, under 1)."""
    spread_scale: float = 1.0
    """Multiplier on :data:`SPREAD`."""
    final_week_rest: float = 0.11
    """Chance an NFL team rests its starters in NFL week 18, for a club
    :attr:`Elimination.rest` doesn't give (the stars' average, 2013-2025)."""
    my_claims: int = 3
    """Most claims I make in a later run."""
    my_bid_share: float = 0.25
    """... each bidding this share of my money (no more than would beat the richest
    rival) for a player adding :attr:`my_share_gain` points a week, else $1. In the
    last run all my money."""
    my_share_gain: float = 2.0
    min_bid_gain: float = 0.7
    """Points over the horizon under which nobody claims a player."""

    def __post_init__(self) -> None:
        chances = (
            self.rival_bids_chance,
            self.rival_low_share,
            self.rival_high_share,
            self.my_bid_share,
            self.free_pickup_me,
            self.free_pickup_rival,
            self.final_week_rest,
        )
        if not all(0 <= c <= 1 for c in chances):
            raise ValueError("chances and shares must be between 0 and 1")
        if not 0 <= self.availability_memory < 1:
            raise ValueError("availability_memory must be at least 0 and under 1")
        if self.rival_full_gain <= 0 or min(self.rival_claims, self.my_claims) < 0:
            raise ValueError("rival_full_gain must be over 0 and claim counts at least 0")
        if self.rival_low_share > self.rival_high_share:
            raise ValueError("rival_low_share can't be over rival_high_share")
        if min(self.rival_noise, self.projection_error, self.spread_scale, self.min_bid_gain) < 0:
            raise ValueError("noise, error, spread and floor can't be negative")


ALTERNATIVES: Mapping[str, Mapping[str, float]] = {
    "rivals bid more": {"rival_bids_chance": 1.0, "rival_low_share": 0.3, "rival_high_share": 1.0},
    "rivals bid less": {"rival_bids_chance": 0.4, "rival_high_share": 0.2},
    "rivals ignore free agents": {"free_pickup_rival": 0.2},
    "wider scores": {"spread_scale": 1.25},
}
"""Other reasonable guesses: a plan that stops helping under one is "too close to call"."""


@dataclass(frozen=True)
class AliveTeam:
    """A team still in the league."""

    team_id: int
    budget: int
    """FAAB dollars left."""
    waiver_rank: int | None
    """1 wins ties; ``None``: not known (ranks after every known one)."""
    players: tuple[str, ...]
    """Active roster (no IR or taxi players)."""


@dataclass(frozen=True)
class Elimination:
    """A guillotine league before this week's waiver run."""

    week: int
    final_week: int
    seats: tuple[RosterSlot, ...]
    roster_cap: int
    teams: tuple[AliveTeam, ...]
    my_team_id: int
    free: frozenset[str]
    positions: Mapping[str, Position]
    clubs: Mapping[str, str] | None = None
    """Player -> NFL team, for resting starters in week 18; ``None``: nobody rests."""
    rest: Mapping[str, float] | None = None
    """NFL team -> chance it rests its starters in week 18
    (:mod:`ontheclock.waivers.resting`); ``None``: every team the same."""


@dataclass(frozen=True)
class Move:
    add: str
    drop: str | None
    bid: int


@dataclass(frozen=True)
class ClaimAdvice:
    add: str
    drop: str | None
    bid: int
    win_change: float
    """Change in the chance to win the league from adding this claim to the ones above."""
    error: float
    """95% error of ``win_change`` (the worlds are a sample)."""
    claim_chance: float
    """Chance the claim wins."""


@dataclass(frozen=True)
class SurvivalAdvice:
    claims: tuple[ClaimAdvice, ...]
    keep_win: float
    """Chance to win with no claim this run."""
    plan_win: float
    """Chance to win with the claims above."""
    change: float
    error: float
    """``plan_win - keep_win`` and its 95% error, in worlds not used to pick the plan."""
    out_this_week: Mapping[int, float]
    """Team id -> chance it is knocked out this week, with the plan."""
    money_worth: Mapping[int, float]
    """Money kept after this run -> chance to win with it and no claim."""
    too_close: bool
    """Some other reasonable assumption turns the plan's gain around (or it has none)."""
    checked: Mapping[str, float]
    """Assumption set -> the plan's change in win chance under it."""
    assumptions: Mapping[str, float]
    worlds: int
    complete: bool
    """``False`` when the time limit stopped the search: the best plan found so far."""


# ------------------------------------------------------------------ lineups


class Lineups:
    """Best lineups for many rosters at once; the same total as
    :func:`~ontheclock.waivers.replay.best_lineup` for every usual slot mix."""

    def __init__(self, seats: Sequence[RosterSlot], codes: Sequence[Position]) -> None:
        kinds: dict[tuple[bool, ...], int] = {}
        for slot in seats:
            eligible = (*(p in slot.eligible for p in codes), False)
            kinds[eligible] = kinds.get(eligible, 0) + 1
        self.none = len(codes)
        # Slots for one position are filled together (one sort); then the flex kinds,
        # narrowest first: greedy is exact while slots nest.
        self.need = np.zeros(len(codes) + 1, dtype=np.intp)
        for eligible, count in kinds.items():
            if sum(eligible) == 1:
                self.need[eligible.index(True)] += count
        self.flex: list[tuple[Bools, int]] = [
            (np.array(eligible), count)
            for eligible, count in sorted(kinds.items(), key=lambda x: (sum(x[0]), x[0]))
            if sum(eligible) > 1
        ]

    def seat(self, worth: Floats, pos: Ints) -> tuple[Bools, Floats]:
        """``worth`` and ``pos`` are ``(rosters, spots)``. Returns who starts
        ``(rosters, spots)`` and, per position, what a new player must beat to start
        ``(rosters, positions + 1)`` (0: an empty seat takes him; infinite: none does)."""
        rows, spots = worth.shape
        row = np.arange(rows)[:, None]
        worth = np.where(worth > 0, worth, 0.0)
        # By position, best first (worth is under the gap between positions).
        order = np.argsort(pos * 1e6 - worth, axis=1, kind="stable")
        sorted_pos = pos[row, order]
        column = np.arange(spots)
        first = np.ones((rows, spots), dtype=bool)
        first[:, 1:] = sorted_pos[:, 1:] != sorted_pos[:, :-1]
        rank = column - np.maximum.accumulate(np.where(first, column, 0), axis=1)
        sorted_worth = worth[row, order]
        sorted_starts = (rank < self.need[sorted_pos]) & (sorted_worth > 0)
        starts = np.zeros((rows, spots), dtype=bool)
        starts[row, order] = sorted_starts
        bar = np.full((rows, len(self.need)), np.inf)
        # A position's own seats: the last starter's worth, 0 while one is empty.
        for code in np.flatnonzero(self.need):
            here = sorted_starts & (sorted_pos == code)
            full = here.sum(axis=1) == self.need[code]
            lowest = np.where(here, sorted_worth, np.inf).min(axis=1)
            bar[:, code] = np.where(full, lowest, 0.0)
        for eligible, count in self.flex:
            left = np.where(eligible[pos] & ~starts, worth, 0.0)
            best = np.argsort(-left, axis=1, kind="stable")[:, :count]
            got = left[row, best]
            starts[row, best] |= got > 0
            lowest = got.min(axis=1) if got.shape[1] == count else np.zeros(rows)
            bar[:, eligible] = np.minimum(bar[:, eligible], lowest[:, None])
        return starts, bar


# ------------------------------------------------------------------- worlds


@dataclass(frozen=True)
class _Board:
    """The players of one decision as arrays; index ``n`` is "nobody"."""

    ids: tuple[str, ...]
    index: Mapping[str, int]
    pos: Ints
    mean: Floats
    """``(weeks, n + 1)``: points when he plays."""
    chance: Floats
    """``(weeks, n + 1)``: chance he plays."""
    club: Ints
    rest: tuple[float | None, ...]
    """Each club's own chance of resting starters, by :attr:`club` number."""
    codes: tuple[Position, ...]

    @property
    def nobody(self) -> int:
        return len(self.ids)


def _board(league: Elimination, knowledge: Outlook) -> _Board:
    weeks = range(league.week, league.final_week + 1)
    rostered = sorted({p for t in league.teams for p in t.players})

    def expected(player: str, week: int) -> float:
        value = knowledge.outlook(player, week, league.week)
        return value if math.isfinite(value) and value > 0 else 0.0

    total = {p: sum(expected(p, w) for w in weeks) for p in league.free}
    free: list[str] = []
    taken: dict[Position | None, int] = {}
    for player in sorted(total, key=lambda p: (-total[p], p)):
        position = league.positions.get(player)
        if position is None or total[player] <= 0 or player in rostered:
            continue
        if taken.get(position, 0) < FREE_PER_POSITION:
            taken[position] = taken.get(position, 0) + 1
            free.append(player)
    ids = tuple(rostered + free)
    if len(ids) > MAX_PLAYERS:
        raise ValueError(f"at most {MAX_PLAYERS} players")
    codes = tuple(Position)
    none = len(codes)
    pos = np.array(
        [codes.index(q) if (q := league.positions.get(p)) else none for p in ids] + [none],
        dtype=np.intp,
    )
    mean = np.zeros((len(weeks), len(ids) + 1))
    chance = np.zeros_like(mean)
    for i, player in enumerate(ids):
        per_game = knowledge.per_game(player, league.week)
        for k, week in enumerate(weeks):
            value = expected(player, week)
            if value == 0.0:
                continue
            likely = _chance(knowledge, player, k, value, per_game)
            chance[k, i] = likely
            mean[k, i] = value / likely
    clubs = league.clubs or {}
    names = sorted(set(clubs.values()))
    club = np.array(
        [names.index(clubs[p]) if p in clubs else -1 for p in ids] + [-1], dtype=np.intp
    )
    rest = tuple((league.rest or {}).get(name) for name in names)
    return _Board(ids, {p: i for i, p in enumerate(ids)}, pos, mean, chance, club, rest, codes)


def _chance(knowledge: Outlook, player: str, ahead: int, value: float, per_game: float) -> float:
    """The chance he plays, split out of his expected points ``value``."""
    live = getattr(knowledge, "players", None)
    if ahead == 0 and live is not None and player in live:
        # This week's projection already weighs a doubtful or questionable player.
        return float(min(0.97, max(0.05, live[player].chance)))
    if per_game <= 0 or not math.isfinite(per_game):
        return 0.92
    return float(min(0.95, max(0.05, value / per_game)))


@dataclass(frozen=True)
class _Worlds:
    """Everything left to chance, drawn once so every plan meets the same."""

    n: int
    active: Bools
    """``(weeks, worlds, players)``"""
    points: Floats
    """``(weeks, worlds, players)``: what he scores if he plays."""
    joins: Floats
    """``(weeks, worlds, teams)``: uniform, takes part in the run."""
    share: Floats
    """``(weeks, worlds, teams, claims)``: uniform, how much it bids."""
    taste: Floats
    """``(weeks, worlds, teams, players)``: its own rating of a player (a factor)."""
    pickup: Floats
    """``(weeks, worlds, teams)``: uniform, fills holes with free agents."""


def _draw(board: _Board, teams: int, n: int, a: Assumptions, final_week: int, seed: int) -> _Worlds:
    weeks, players = board.mean.shape[0], board.mean.shape[1]
    rng = np.random.default_rng(seed)
    error = np.exp(rng.standard_normal((n, players)) * a.projection_error)
    error /= math.exp(a.projection_error**2 / 2)
    memory = a.availability_memory
    hidden = rng.standard_normal((n, players))
    active = np.zeros((weeks, n, players), dtype=bool)
    points = np.zeros((weeks, n, players))
    codes = board.codes
    sd_a = np.array([SPREAD.get(p, OTHER_SPREAD)[0] for p in codes] + [0.0])
    sd_b = np.array([SPREAD.get(p, OTHER_SPREAD)[1] for p in codes] + [0.0])
    for w in range(weeks):
        if w:
            fresh = rng.standard_normal((n, players))
            hidden = memory * hidden + math.sqrt(1 - memory**2) * fresh
        active[w] = hidden < ndtri(board.chance[w])
        if final_week == MAX_WEEKS and w == weeks - 1 and (clubs := int(board.club.max()) + 1) > 0:
            odds = [a.final_week_rest if r is None else r for r in board.rest]
            rests = rng.random((n, clubs)) < np.array(odds)
            listed = board.club >= 0
            active[w][:, listed] &= ~rests[:, board.club[listed]]
        mean = np.maximum(board.mean[w] * error, 0.5)
        sd = np.maximum((sd_a[board.pos] + sd_b[board.pos] * mean) * a.spread_scale, 0.1)
        shape = (mean / sd) ** 2
        points[w] = rng.standard_gamma(shape) * (mean / shape)
        points[w][:, board.mean[w] <= 0] = 0.0
    claims = max(1, a.rival_claims)
    return _Worlds(
        n,
        active,
        points,
        rng.random((weeks, n, teams)),
        rng.random((weeks, n, teams, claims)),
        np.exp(rng.standard_normal((weeks, n, teams, players)).astype(np.float32) * a.rival_noise),
        rng.random((weeks, n, teams)),
    )


# --------------------------------------------------------------- simulation


@dataclass
class _Result:
    won: Bools
    claims: Bools
    """``(worlds, my claims)``: which of this run's claims won."""
    out_first: Ints
    """Team index knocked out this week, per world."""


@dataclass(frozen=True)
class _Offers:
    """Every team's claims for one run, per world."""

    target: Ints
    """``(worlds, teams, claims)``: the player (nobody: no claim)."""
    bid: Floats
    drops: Ints
    """``(worlds, teams, spots)``: each team's spots, the one it misses least first."""
    forced: Ints
    """My named claims: the player each drops (-1: the least missed spot)."""


class _Season:
    def __init__(self, league: Elimination, board: _Board, a: Assumptions) -> None:
        self.board, self.a = board, a
        self.lineups = Lineups(league.seats, board.codes)
        self.teams = league.teams
        self.me = next(i for i, t in enumerate(league.teams) if t.team_id == league.my_team_id)
        self.cap = max([league.roster_cap] + [len(t.players) for t in league.teams])
        ranks = [(t.waiver_rank is None, t.waiver_rank or 0, t.team_id) for t in league.teams]
        order = sorted(range(len(ranks)), key=lambda i: ranks[i])
        self.tiebreak = np.array([order.index(i) for i in range(len(order))])
        start = np.full((len(self.teams), self.cap), board.nobody, dtype=np.intp)
        for t, team in enumerate(self.teams):
            for s, player in enumerate(team.players):
                start[t, s] = board.index[player]
        self.start = start
        self.start_free = np.ones(board.nobody + 1, dtype=bool)
        self.start_free[start.ravel()] = False
        self.start_free[board.nobody] = False
        expected = board.mean * board.chance
        weeks = expected.shape[0]
        self.expected = expected
        self.ahead = [expected[w : w + HORIZON] for w in range(weeks)]

    def run(
        self,
        worlds: _Worlds,
        moves: Sequence[Move],
        money: int | None = None,
    ) -> _Result:
        """The season in ``worlds``, with ``moves`` as my claims this run (``money``:
        my dollars before it, if not my real budget)."""
        b, me = self.board, self.me
        n, teams, weeks = worlds.n, len(self.teams), self.expected.shape[0]
        rows = np.arange(n)
        roster = np.broadcast_to(self.start, (n, teams, self.cap)).copy()
        free = np.broadcast_to(self.start_free, (n, b.nobody + 1)).copy()
        cash = np.tile(np.array([float(t.budget) for t in self.teams]), (n, 1))
        if money is not None:
            cash[:, me] = money
        alive = np.ones((n, teams), dtype=bool)
        won = np.zeros(n, dtype=bool)
        claimed = np.zeros((n, len(moves)), dtype=bool)
        out_first = np.full(n, -1, dtype=np.intp)
        live = rows  # worlds still undecided for me
        for w in range(weeks):
            self._waivers(w, worlds, live, roster, free, cash, alive, moves, claimed)
            self._pickups(w, worlds, live, roster, free, alive)
            squads = roster[live].reshape(live.size * teams, self.cap)
            world = np.repeat(live, teams)[:, None]
            worth = np.where(worlds.active[w][world, squads], self.expected[w][squads], 0.0)
            starts, _ = self.lineups.seat(worth, b.pos[squads])
            got = np.where(starts, worlds.points[w][world, squads], 0.0).sum(axis=1)
            scores = np.where(alive[live], got.reshape(live.size, teams), np.inf)
            if w == weeks - 1:
                best = np.where(np.isfinite(scores), scores, -np.inf)
                won[live] = best.argmax(axis=1) == me
                if w == 0:
                    out_first[live] = scores.argmin(axis=1)
                break
            lowest = scores.argmin(axis=1)
            if w == 0:
                out_first[live] = lowest
            alive[live, lowest] = False
            released = roster[live, lowest]
            free[live[:, None], released] = True
            free[:, b.nobody] = False
            roster[live, lowest] = b.nobody
            last = alive[live].sum(axis=1) == 1
            won[live] = last & alive[live, me]
            live = live[~last & alive[live, me]]
            if live.size == 0:
                break
        return _Result(won, claimed, out_first)

    # -- what a team wants ------------------------------------------------

    def _view(self, w: int, squad: Ints) -> tuple[Floats, Floats]:
        """For rosters ``(k, spots)`` before week ``w``: the bar a new player must beat
        each week ahead ``(weeks, k, positions + 1)``, and what each spot is worth
        keeping ``(k, spots)`` (starters count far above bench players)."""
        pos = self.board.pos[squad]
        ahead = self.ahead[w]
        bars = np.empty((len(ahead), squad.shape[0], len(self.board.codes) + 1))
        keep = np.zeros(squad.shape)
        for k, expected in enumerate(ahead):
            worth = expected[squad]
            starts, bars[k] = self.lineups.seat(worth, pos)
            keep += worth + 1000.0 * starts
        keep[squad == self.board.nobody] = -1.0
        return bars, keep

    def _gains(self, w: int, bars: Floats, players: Ints) -> Floats:
        """What each of ``players`` ``(k, c)`` adds to lineups over the weeks ahead."""
        pos = self.board.pos[players]
        gain = np.zeros(players.shape)
        for k, expected in enumerate(self.ahead[w]):
            over = expected[players] - np.take_along_axis(bars[k], pos, axis=1)
            gain += np.maximum(over, 0.0)
        return gain

    def _best_free(self, w: int, free: Bools, per_position: int = 3) -> Ints:
        """The best few free players of each position, ``(worlds, c)`` (the rest of a
        position can't be anyone's first choice)."""
        total = self.ahead[w].sum(axis=0)
        picks = []
        rows = np.arange(free.shape[0])[:, None]
        for code in range(len(self.board.codes)):
            members = np.flatnonzero((self.board.pos == code) & (total > 0))
            if members.size == 0:
                continue
            members = members[np.argsort(-total[members], kind="stable")]
            open_ = free[:, members]
            order = np.argsort(~open_, axis=1, kind="stable")[:, :per_position]
            found = members[order]
            picks.append(np.where(open_[rows, order], found, self.board.nobody))
        if not picks:
            return np.full((free.shape[0], 1), self.board.nobody, dtype=np.intp)
        return np.concatenate(picks, axis=1)

    # -- the waiver run ---------------------------------------------------

    def _waivers(
        self,
        w: int,
        worlds: _Worlds,
        live: Ints,
        roster: Ints,
        free: Bools,
        cash: Floats,
        alive: Bools,
        moves: Sequence[Move],
        claimed: Bools,
    ) -> None:
        """One blind-bid run: every team names its claims, then they are settled."""
        slots = max(self.a.rival_claims, len(moves) if w == 0 else self.a.my_claims)
        if slots == 0:
            return
        offers = self._offers(w, worlds, live, roster, free, cash, alive, moves, slots)
        self._settle(offers, live, roster, free, cash, alive, claimed if w == 0 and moves else None)

    def _offers(
        self,
        w: int,
        worlds: _Worlds,
        live: Ints,
        roster: Ints,
        free: Bools,
        cash: Floats,
        alive: Bools,
        moves: Sequence[Move],
        slots: int,
    ) -> _Offers:
        b, a, me = self.board, self.a, self.me
        k, teams = live.size, len(self.teams)
        cands = self._best_free(w, free[live])
        flat = roster[live].reshape(k * teams, self.cap)
        bars, keeps = self._view(w, flat)
        bars = bars.reshape(len(bars), k, teams, -1)
        richest = np.zeros(k)
        for t in range(teams):
            if t != me:
                richest = np.maximum(richest, np.where(alive[live, t], cash[live, t], 0.0))
        offers = _Offers(
            np.full((k, teams, slots), b.nobody, dtype=np.intp),
            np.full((k, teams, slots), -1.0),
            np.argsort(keeps.reshape(k, teams, self.cap), axis=2, kind="stable"),
            np.full(slots, -1, dtype=np.intp),
        )
        for t in range(teams):
            if t == me and w == 0:
                for j, move in enumerate(moves):
                    offers.target[:, t, j] = b.index[move.add]
                    offers.bid[:, t, j] = move.bid
                    if move.drop is not None:
                        offers.forced[j] = b.index[move.drop]
                continue
            gain = self._gains(w, bars[:, :, t], cands)
            gain = np.where(free[live[:, None], cands], gain, 0.0)
            money = cash[live, t]
            joins = alive[live, t]
            if t != me:
                gain = gain * worlds.taste[w][live[:, None], t, cands]
                joins = joins & (worlds.joins[w][live, t] < a.rival_bids_chance)
            count = a.my_claims if t == me else a.rival_claims
            for j, (player, value) in enumerate(self._picks(cands, gain, min(count, slots))):
                wants = joins & (value >= max(a.min_bid_gain, 1e-9))
                weekly = value / len(self.ahead[w])
                if t == me:
                    amount = self._my_bid(w, j, money, weekly, richest)
                else:
                    amount = self._rival_bid(w, j, money, weekly, worlds.share[w][live, t, j])
                offers.target[:, t, j] = np.where(wants, player, b.nobody)
                offers.bid[:, t, j] = np.where(wants, amount, -1.0)
        return offers

    def _picks(self, cands: Ints, gain: Floats, count: int) -> Iterator[tuple[Ints, Floats]]:
        """A team's first ``count`` choices in turn: who, and what he adds."""
        rows = np.arange(cands.shape[0])
        position = self.board.pos[cands]
        for _ in range(min(count, cands.shape[1])):
            best = gain.argmax(axis=1)
            yield cands[rows, best], gain[rows, best]
            # A second player at the same position is worth much less.
            gain = np.where(position == position[rows, best][:, None], 0.3 * gain, gain)
            gain[rows, best] = 0.0

    def _my_bid(self, w: int, turn: int, money: Floats, weekly: Floats, richest: Floats) -> Floats:
        """What I bid in a later run (this run's bids are the plan's)."""
        if w == self.expected.shape[0] - 1 and turn == 0:
            return money
        share = np.minimum(np.ceil(money * self.a.my_bid_share), richest + 1)
        return np.minimum(money, np.where(weekly >= self.a.my_share_gain, share, 1.0))

    def _rival_bid(self, w: int, turn: int, money: Floats, weekly: Floats, luck: Floats) -> Floats:
        low = self.a.rival_low_share
        fraction = low + (self.a.rival_high_share - low) * luck
        fraction *= np.minimum(1.0, weekly / self.a.rival_full_gain)
        if turn:
            fraction *= 0.5
        elif w == self.expected.shape[0] - 1:
            fraction = np.maximum(fraction, self.a.rival_high_share)
        return np.floor(money * fraction)

    def _settle(
        self,
        offers: _Offers,
        live: Ints,
        roster: Ints,
        free: Bools,
        cash: Floats,
        alive: Bools,
        claimed: Bools | None,
    ) -> None:
        """Highest bid first, ties to the better waiver rank, then the claim listed
        first. ``claimed``: where to note which of my named claims won."""
        k, teams, slots = offers.bid.shape
        rows = np.arange(k)
        bids = offers.bid.reshape(k, teams * slots)
        rank = np.broadcast_to(np.repeat(self.tiebreak, slots), bids.shape)
        listed = np.broadcast_to(np.tile(np.arange(slots), teams), bids.shape)
        order = np.lexsort((listed, rank, -bids), axis=1)
        used = np.zeros((k, teams), dtype=np.intp)
        for place in range(teams * slots):
            claim = order[:, place]
            t_of, turn = claim // slots, claim % slots
            player = offers.target[rows, t_of, turn]
            price = offers.bid[rows, t_of, turn]
            squad = roster[live, t_of]
            ok = (
                (player != self.board.nobody)
                & free[live, player]
                & (price >= 0)
                & (price <= cash[live, t_of])
                & alive[live, t_of]
                & (used[rows, t_of] < self.cap)
                & ~(squad == player[:, None]).any(axis=1)
            )
            if not ok.any():
                continue
            at, team, turn = rows[ok], t_of[ok], turn[ok]
            world = live[at]
            spot = offers.drops[at, team, used[at, team]]
            if claimed is not None:
                named = np.where(team == self.me, offers.forced[turn], -1)
                held = roster[world, team] == named[:, None]
                spot = np.where(held.any(axis=1), held.argmax(axis=1), spot)
                mine = team == self.me
                claimed[world[mine], turn[mine]] = True
            dropped = roster[world, team, spot]
            roster[world, team, spot] = player[ok]
            free[world, player[ok]] = False
            free[world, dropped] = True
            free[:, self.board.nobody] = False
            cash[world, team] -= price[ok]
            used[at, team] += 1

    def _pickups(
        self,
        w: int,
        worlds: _Worlds,
        live: Ints,
        roster: Ints,
        free: Bools,
        alive: Bools,
    ) -> None:
        """After the run, who sits is known: each team that looks adds the free agent
        who lifts this week's lineup most (by more than a point)."""
        b, a, me = self.board, self.a, self.me
        expected = self.expected[w]
        for t in range(len(self.teams)):
            chance = a.free_pickup_me if t == me else a.free_pickup_rival
            looks = live[(worlds.pickup[w][live, t] < chance) & alive[live, t]]
            if looks.size == 0:
                continue
            squad = roster[looks, t]
            playing = worlds.active[w][looks[:, None], squad]
            worth = np.where(playing, expected[squad], 0.0)
            starts, bar = self.lineups.seat(worth, b.pos[squad])
            now = np.where(free[looks] & worlds.active[w][looks], expected, 0.0)
            gain = now - np.minimum(bar[:, b.pos], 1e9)
            best = gain.argmax(axis=1)
            rows = np.arange(looks.size)
            take = gain[rows, best] > 1.0
            if not take.any():
                continue
            # Drop the least valuable over the weeks ahead among those not starting now.
            keep = self.ahead[w].sum(axis=0)[squad] + 1000.0 * starts
            keep[squad == b.nobody] = -1.0
            out = keep.argmin(axis=1)
            world, add, place = looks[take], best[take], out[take]
            dropped = roster[world, t, place]
            roster[world, t, place] = add
            free[world, add] = False
            free[world, dropped] = True
            free[:, b.nobody] = False


# ------------------------------------------------------------------ search


@dataclass(frozen=True)
class Settings:
    """How hard to look (not guesses about the league)."""

    worlds: int = 1000
    screen_worlds: int = 200
    """These four are what the test in docs/WAIVERS.md ran: change them and its result
    no longer describes what is shipped."""
    candidates: int = 4
    """Free players tried as the next claim."""
    finalists: int = 3
    """(player, bid) pairs played in all the worlds after the screen."""
    max_claims: int = 3
    check_assumptions: bool = True
    money_points: bool = True
    time_limit: float = 9.0
    """Seconds; the best plan found by then is returned."""
    seed: int = 1

    def __post_init__(self) -> None:
        if min(self.worlds, self.screen_worlds, self.candidates, self.finalists) < 1:
            raise ValueError("worlds, candidates and finalists must be at least 1")
        if self.max_claims < 0 or not self.time_limit > 0:
            raise ValueError("max_claims must be at least 0 and time_limit over 0")


def _validate(league: Elimination) -> None:
    if not 2 <= len(league.teams) <= MAX_TEAMS:
        raise ValueError(f"2 to {MAX_TEAMS} teams must be alive")
    if not 1 <= league.week <= league.final_week <= MAX_WEEKS:
        raise ValueError("weeks must run from this week to the final one, within the season")
    ids = [t.team_id for t in league.teams]
    if len(set(ids)) != len(ids) or league.my_team_id not in ids:
        raise ValueError("team ids must be distinct and include mine")
    held = [p for t in league.teams for p in t.players]
    if len(set(held)) != len(held):
        raise ValueError("a player is on two teams")
    if any(len(t.players) > league.roster_cap or t.budget < 0 for t in league.teams):
        raise ValueError("rosters must fit the cap and budgets can't be negative")
    if not league.seats:
        raise ValueError("no starting slots")


def _bid_levels(season: _Season, budget: int) -> list[int]:
    """$1, a few shares of my money, and just over what the richest, second richest and
    middle rival hold; levels within 3% of each other count once."""
    rivals = sorted((t.budget for i, t in enumerate(season.teams) if i != season.me), reverse=True)
    levels = {1, round(budget * 0.1), round(budget * 0.25), round(budget * 0.5), budget}
    levels |= {rivals[i] + 1 for i in (0, 1, len(rivals) // 2) if i < len(rivals)}
    kept: list[int] = []
    for level in sorted(x for x in levels if 0 < x <= budget):
        if not kept or level - kept[-1] > 0.03 * budget:
            kept.append(level)
    return kept or [0]


def _scaled(worlds: int, teams: int, weeks: int) -> int:
    share = min(1.0, FULL_WORLDS_UP_TO / (teams * weeks))
    return min(worlds, max(FEWEST_WORLDS, int(worlds * share)))


def _drop_for(season: _Season, roster: Sequence[str], add: str, cap: int) -> str | None:
    """The drop for ``add``: none with a free spot, else the one the roster misses least."""
    if len(roster) < cap:
        return None
    squad = np.array([[season.board.index[p] for p in (*roster, add)]], dtype=np.intp)
    _, keep = season._view(0, squad)
    keep[0, -1] = np.inf
    return roster[int(keep[0].argmin())]


def _interval(a: Bools, b: Bools) -> tuple[float, float]:
    """``mean(a - b)`` over paired worlds, and its 95% error."""
    diff = a.astype(float) - b.astype(float)
    spread = float(diff.std()) if diff.size > 1 else 0.0
    return float(diff.mean()), 1.96 * spread / math.sqrt(diff.size)


def _shortlist(season: _Season, count: int, wanted: Collection[str]) -> list[str]:
    """The free players who lift my lineups most, and the ``wanted`` ones."""
    board = season.board
    bars, _ = season._view(0, np.array([season.start[season.me]]))
    free = np.flatnonzero(season.start_free)
    gains = season._gains(0, bars, free[None, :])[0] if free.size else np.zeros(0)
    lift = {int(p): float(g) for p, g in zip(free, gains, strict=True) if g > 0}
    ranked = sorted(lift, key=lambda p: (-lift[p], board.ids[p]))
    names = [board.ids[p] for p in ranked[:count]]
    return names + sorted(p for p in wanted if p in board.index and p not in names)


@dataclass
class _Search:
    """Claims added one at a time while the chance to win rises."""

    season: _Season
    screen: _Worlds
    full: _Worlds
    cap: int
    shortlist: Sequence[str]
    finalists: int
    late: Callable[[], bool]
    moves: list[Move] = field(default_factory=list)
    notes: list[tuple[float, float, float]] = field(default_factory=list)
    complete: bool = True

    def run(self, max_claims: int) -> None:
        me = self.season.teams[self.season.me]
        roster, spent = list(me.players), 0
        current = self.season.run(self.full, self.moves)
        while len(self.moves) < max_claims and self.shortlist and self.complete:
            trials = self._trials(roster, me.budget - spent)
            best: tuple[float, float, Move, _Result] | None = None
            for move in trials[: self.finalists]:
                if self.late() and best is not None:
                    self.complete = False
                    break
                result = self.season.run(self.full, [*self.moves, move])
                change, error = _interval(result.won, current.won)
                if best is None or change > best[0]:
                    best = (change, error, move, result)
            # Any gain is taken: waiting for one over its error left good claims unmade
            # and lost titles on the tune seasons (docs/WAIVERS.md). The error is shown.
            if best is None or best[0] <= 0:
                return
            change, error, move, current = best
            self.moves.append(move)
            won = float(current.claims[:, len(self.moves) - 1].mean())
            self.notes.append((change, error, won))
            spent += move.bid
            if move.drop is not None:
                roster.remove(move.drop)
            roster.append(move.add)

    def _trials(self, roster: Sequence[str], budget: int) -> list[Move]:
        """Every next claim tried in the screen worlds, the best first (the cheaper bid
        when two read the same)."""
        trials: list[tuple[float, int, str, Move]] = []
        base = self.season.run(self.screen, self.moves).won.mean()
        for add in self.shortlist:
            if any(add == m.add for m in self.moves):
                continue
            drop = _drop_for(self.season, roster, add, self.cap)
            for bid in _bid_levels(self.season, budget):
                if self.late():
                    self.complete = False
                    break
                move = Move(add, drop, bid)
                got = self.season.run(self.screen, [*self.moves, move]).won.mean()
                trials.append((-float(got - base), bid, add, move))
            if not self.complete:
                break
        return [t[3] for t in sorted(trials, key=lambda t: t[:3])]


def plan(
    league: Elimination,
    knowledge: Outlook,
    *,
    assumptions: Assumptions | None = None,
    settings: Settings | None = None,
    wanted: Collection[str] = (),
    clock: Callable[[], float] = time.monotonic,
) -> SurvivalAdvice:
    """This run's claims for my team. ``wanted``: free players to try besides the best
    ones by lineup gain."""
    _validate(league)
    a = assumptions or Assumptions()
    s = settings or Settings()
    deadline = clock() + s.time_limit

    def late() -> bool:
        return clock() > deadline

    board = _board(league, knowledge)
    season = _Season(league, board, a)
    teams, weeks = len(season.teams), league.final_week - league.week + 1
    s = replace(
        s,
        worlds=_scaled(s.worlds, teams, weeks),
        screen_worlds=_scaled(s.screen_worlds, teams, weeks),
    )

    def draw(n: int, seed: int, guesses: Assumptions) -> _Worlds:
        return _draw(board, teams, n, guesses, league.final_week, seed)

    search = _Search(
        season,
        draw(s.screen_worlds, s.seed, a),
        draw(s.worlds, s.seed + 1, a),
        league.roster_cap,
        _shortlist(season, s.candidates, wanted),
        s.finalists,
        late,
    )
    search.run(s.max_claims)
    moves, complete = search.moves, search.complete

    # Judge the chosen plan in worlds it was not picked in (no winner's curse).
    fresh = draw(s.worlds, s.seed + 2, a)
    keep = season.run(fresh, [])
    chosen = season.run(fresh, moves) if moves else keep
    change, error = _interval(chosen.won, keep.won)
    checked: dict[str, float] = {}
    if moves and s.check_assumptions:
        for name, changes in ALTERNATIVES.items():
            if late():
                complete = False
                break
            other = replace(a, **changes)  # type: ignore[arg-type]
            alt = _Season(league, board, other)
            sample = draw(s.screen_worlds, s.seed, other)
            checked[name] = _interval(alt.run(sample, moves).won, alt.run(sample, []).won)[0]
    budget = season.teams[season.me].budget
    worth = {budget: float(keep.won.mean())}
    if s.money_points:
        for money in sorted({0, budget // 4, budget // 2}):
            if late():
                complete = False
                break
            worth[money] = float(season.run(fresh, [], money=money).won.mean())
    return SurvivalAdvice(
        claims=tuple(
            ClaimAdvice(m.add, m.drop, m.bid, c, e, won)
            for m, (c, e, won) in zip(moves, search.notes, strict=True)
        ),
        keep_win=float(keep.won.mean()),
        plan_win=float(chosen.won.mean()),
        change=change,
        error=error,
        out_this_week={
            t.team_id: float((chosen.out_first == i).mean()) for i, t in enumerate(season.teams)
        },
        money_worth=dict(sorted(worth.items())),
        too_close=bool(moves) and (change <= error or any(v < 0 for v in checked.values())),
        checked=checked,
        assumptions=asdict(a),
        worlds=s.worlds,
        complete=complete,
    )
