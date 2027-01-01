"""The most to bid in an auction, worked out from a plan for the whole roster and budget.

A player is worth bidding on up to the price at which owning him still leads to as good
a final roster as passing on him (the usual answer for sequential auctions under a
budget: Boutilier et al., IJCAI 1999; Greenwald and Boyan, 2004).

**The plan.** For every whole amount of spare money, the best final roster the team can
still buy. A player is planned to cost what the room is likely to pay for him, times one
plus the headroom a real buyer has over it (:data:`HEADROOM`), less the $1 every spot
costs anyway. Players already held are on the roster for nothing. A starter counts his
points over the waiver level; a bench player counts his points over it times the chance
he is needed, plus his chance to break out. Each position's table
(``[starters][bench][money]``) is exact, players taken best first; the tables are then
folded together over the spots and flex places used, quarterbacks last because a
superflex place is worth less to anyone else.

**The bid** is $1 plus the most ``x`` for which the plan with him on the roster, one spot
and ``x`` less money, is at least as good as the plan without him: $0 if owning him for
$1 does not beat passing.

**Uncertain prices.** The bid is averaged over :data:`DRAWS` sets of prices spread around
the likely ones as much as real rooms spread (:data:`PRICE_SPREAD`), seeded from the
player and the spots left, so the same board always gives the same bids.

The plan covers the usual positions, a RB/WR/TE flex and a superflex. For any other
lineup, a roster too deep to plan, or a plan with no pair of price draws done in
:data:`TIME_LIMIT`, :func:`plan_bids` returns ``None`` and the advice falls back to its
price of a point.

**Where it runs.** The plan is many small array operations, each of which gives up the
interpreter lock, so beside other busy threads it can take many times as long. A server
therefore runs it in a process of its own (:mod:`ontheclock.recommend.plan_process`);
everything else runs it here (:func:`set_runner`).
"""

from __future__ import annotations

import math
import time
import zlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.recommend.team import Asset, TeamModel, chance_needed
from ontheclock.valuation.replacement import ReplacementLevels, expected_over

HEADROOM: tuple[tuple[float, float], ...] = (
    (40.0, 0.18),
    (20.0, 0.23),
    (10.0, 0.42),
    (5.0, 0.88),
    (3.0, 1.11),
    (0.0, 0.82),
)
"""How far over his price the real buyer of a player is taken to have been willing to
go, by price band: (lowest price in the band, headroom), the price counted in a
12-team, $200 room (:data:`REFERENCE_MONEY`). Measured from how much the same
player's price varies between rooms (1,123 Sleeper redraft auctions of 2024, a season
no replay uses): the price is the second-highest bidder's limit, so the spread of one
player's price between rooms (:data:`PRICE_SPREAD`) says how far the winner's limit
tends to sit above it: these are the medians for 8 bidders (4 to 12 change them by a
few points). Rooms also differ in scoring and week, so the spread between rooms
overstates the spread within one; cheap players spread most because many go for $1 in
one room and several dollars in another."""
REFERENCE_MONEY = 12 * 200
"""The room money the price bands of :data:`HEADROOM` and :data:`PRICE_SPREAD` are
counted in."""
PRICE_SPREAD: tuple[tuple[float, float], ...] = (
    (40.0, 0.19),
    (20.0, 0.23),
    (10.0, 0.39),
    (5.0, 0.70),
    (3.0, 0.83),
    (0.0, 0.66),
)
"""The spread (standard deviation of the log) of one player's price between rooms, room
heat removed, by price band as :data:`HEADROOM` counts it."""

DRAWS = 8
"""Sets of prices the bid is averaged over, in mirrored pairs."""
GRID = 120
"""The most steps the spare money is counted in (never finer than $1)."""
CANDIDATES = 45
"""Players of a position, best by points first, the plan can buy."""
MAX_SPOTS = 30
"""A roster with more spots than this left to fill is not planned."""
TIME_LIMIT = 3.0
"""Seconds of planning after which the price draws done so far are used (a sheet takes
well under one second)."""
BAR = 1.1
"""A bench player's breakout is counted over this much of the replacement level."""

_POSITIONS = (Position.RB, Position.WR, Position.TE, Position.K, Position.DEF, Position.QB)
"""The order of the tables: quarterback last (see the module docstring)."""
_QB = 5
_FLEX = frozenset({Position.RB, Position.WR, Position.TE})
_SUPERFLEX = _FLEX | {Position.QB}
_BENCH_ROOM = (4, 4, 1, 0, 0, 1)
"""Backups of each position the plan may buy (a superflex league: two quarterbacks)."""
_MOST_STARTERS = 8


def bench_room(roster: RosterRequirements) -> int:
    """The most backups the plan has a use for on a team of ``roster``."""
    return sum(_BENCH_ROOM) + (1 if roster.count(RosterSlot.SUPER_FLEX) else 0)


_NONE = -np.inf

Table = NDArray[np.float32]


def headroom(price: float) -> float:
    """The measured headroom (:data:`HEADROOM`) of a player sold for ``price`` in a
    room of :data:`REFERENCE_MONEY`."""
    return next(room for low, room in HEADROOM if price >= low)


def _spread(price: float) -> float:
    return next(spread for low, spread in PRICE_SPREAD if price >= low)


@dataclass(frozen=True)
class Shape:
    """A lineup as the plan reads it: starting places of each position (in the plan's
    order), RB/WR/TE flex places and superflex places."""

    base: tuple[int, ...]
    flex: int
    superflex: int


def lineup_shape(roster: RosterRequirements) -> Shape | None:
    """``roster``'s lineup for the plan, or ``None`` when it has a starting slot the
    plan does not cover (a flex for some of RB, WR and TE only, or a defensive
    player)."""
    base = [0] * len(_POSITIONS)
    flex = superflex = 0
    for slot, count in roster.slots.items():
        if slot is RosterSlot.BENCH or not slot.is_starter or count <= 0:
            continue
        if len(slot.eligible) == 1 and (position := next(iter(slot.eligible))) in _POSITIONS:
            base[_POSITIONS.index(position)] += count
        elif slot.eligible == _FLEX:
            flex += count
        elif slot.eligible == _SUPERFLEX:
            superflex += count
        else:
            return None
    return Shape(tuple(base), flex, superflex)


@dataclass
class _Position:
    """One position's candidates, best first, held players among them."""

    index: int
    base: int
    starters: int
    """The most of the position that can start."""
    bench: int
    """The most of it on the bench: the plan's room, or more where it takes that to keep
    all those held and one more."""
    ids: list[str]
    held: list[bool]
    value: Table
    """``[player, starters]``: what he counts for as the n-th starter (n from 1)."""
    backup: Table
    """``[player, depth]``: what he counts for as a bench player (depth from 0)."""
    price: NDArray[np.float64]
    """The room's likely price of each (1 for a held one)."""


class _Plan:
    """Everything that does not change from one set of prices to the next."""

    def __init__(
        self,
        shape: Shape,
        model: TeamModel,
        levels: ReplacementLevels,
        mine: Sequence[Asset],
        available: Sequence[Asset],
        prices: Mapping[str, float],
        spots: int,
        money: int,
    ) -> None:
        self.shape = shape
        self.spots = spots
        self.unit = max(1.0, money / GRID)
        self.money = round(money / self.unit)
        self.extra = shape.flex + shape.superflex
        waiver = [levels.waiver_of(p) for p in _POSITIONS]
        flex_waiver = max(waiver[:3])
        super_waiver = max(flex_waiver, waiver[_QB]) if shape.superflex else 0.0
        self.superflex_cost = max(0.0, super_waiver - flex_waiver) if shape.superflex else 0.0
        """What a back, receiver or tight end loses by starting in the superflex."""
        self.positions: list[_Position] = []
        for index, position in enumerate(_POSITIONS):
            held = [a for a in mine if a.position is position]
            unsold = sorted(
                (a for a in available if a.position is position),
                key=lambda a: (-a.points, a.player_id),
            )[:CANDIDATES]
            players = sorted(
                [(a, True) for a in held] + [(a, False) for a in unsold],
                key=lambda one: (-one[0].points, not one[1], one[0].player_id),
            )
            takes_extra = self.extra if index < 3 else (shape.superflex if index == _QB else 0)
            starters = min(_MOST_STARTERS, shape.base[index] + takes_extra)
            room = _BENCH_ROOM[index] + (1 if index == _QB and shape.superflex else 0)
            # One place past what it takes to keep those held, so that a player who starts
            # ahead of one of them can still be bought. Past the room a backup is worth 0.
            bench = max(room, len(held) - starters + 1)
            over = super_waiver if index == _QB else flex_waiver
            floor = np.array(
                [waiver[index] if s <= shape.base[index] else over for s in range(1, starters + 1)],
                np.float32,
            )
            points = np.array([a.points for a, _ in players], np.float32)
            self.positions.append(
                _Position(
                    index=index,
                    base=shape.base[index],
                    starters=starters,
                    bench=bench,
                    ids=[a.player_id for a, _ in players],
                    held=[own for _, own in players],
                    value=points[:, None] - floor[None, :],
                    backup=_backups(
                        model, levels, position, [a.points for a, _ in players], bench, room
                    ),
                    price=np.array(
                        [1.0 if own else prices.get(a.player_id, 1.0) for a, own in players]
                    ),
                )
            )


def _backups(
    model: TeamModel,
    levels: ReplacementLevels,
    position: Position,
    points: Sequence[float],
    bench: int,
    room: int,
) -> Table:
    """``[player, depth]``: each player's worth as the first, second, ... backup of
    ``bench``, 0 from the plan's ``room`` on."""
    worth = np.zeros((len(points), bench), np.float32)
    if position in (Position.K, Position.DEF) or not bench:
        return worth
    out = model.expected_out(position)
    needed = [chance_needed(out, depth) for depth in range(bench)]
    scarce = model.scarce(position)
    for n, mean in enumerate(points):
        over = max(0.0, mean - levels.waiver_of(position))
        spread = levels.spread.get(position, 0.0) * abs(mean)
        breakout = (
            model.settings.breakout_capture
            * scarce
            * expected_over(mean, spread, levels.of(position) * BAR)
        )
        for depth in range(min(bench, room)):
            share = 1.0 if depth < 2 else 0.5 if depth < 3 else 0.25
            worth[n, depth] = needed[depth] * over * scarce + breakout * share
    return worth


# ------------------------------------------------------------------ the tables


def _take(table: Table, pos: _Position, player: int, cost: int) -> Table:
    """A position's table ``[starters, bench, money]`` once ``player`` has been offered
    to it. A held player costs nothing and cannot be left off."""
    if pos.held[player]:
        cost = 0
        new = np.full_like(table, _NONE)
    else:
        new = table.copy()
    size = table.shape[2]
    if cost >= size:
        return new
    left = size - cost
    if pos.starters:
        np.maximum(
            new[1:, 0, cost:],
            table[:-1, 0, :left] + pos.value[player][:, None],
            out=new[1:, 0, cost:],
        )
    if pos.bench:
        np.maximum(
            new[:, 1:, cost:],
            table[:, :-1, :left] + pos.backup[player][None, :, None],
            out=new[:, 1:, cost:],
        )
    return new


def _take_back(rest: Table, pos: _Position, player: int, cost: int, held: bool) -> Table:
    """The same step run from the end: ``rest[s, b, m]`` is the best still to come for a
    roster that has ``s`` starters and ``b`` backups of the position and ``m`` money."""
    if held:
        cost = 0
        new = np.full_like(rest, _NONE)
    else:
        new = rest.copy()
    size = rest.shape[2]
    if cost >= size:
        return new
    left = size - cost
    if pos.starters:
        np.maximum(
            new[:-1, 0, cost:],
            rest[1:, 0, :left] + pos.value[player][:, None],
            out=new[:-1, 0, cost:],
        )
    if pos.bench:
        np.maximum(
            new[:, :-1, cost:],
            rest[:, 1:, :left] + pos.backup[player][None, :, None],
            out=new[:, :-1, cost:],
        )
    return new


def _forward(plan: _Plan, pos: _Position, costs: Sequence[int]) -> list[Table]:
    """The table before each player and after the last."""
    table = np.full((pos.starters + 1, pos.bench + 1, plan.money + 1), _NONE, np.float32)
    table[0, 0] = 0.0
    tables = [table]
    for player in range(len(pos.ids)):
        tables.append(_take(tables[-1], pos, player, costs[player]))
    return tables


def _by_use(plan: _Plan, pos: _Position, table: Table) -> Table:
    """A position's final table as ``[flex or superflex places, spots, money]`` used."""
    held = sum(pos.held)
    extra = max(0, pos.starters - pos.base)
    most = min(plan.spots, pos.starters + pos.bench)
    used = np.full((extra + 1, most + 1, plan.money + 1), _NONE, np.float32)
    for starters in range(pos.starters + 1):
        for bench in range(pos.bench + 1):
            spots = max(0, starters + bench - held)
            if spots <= most:
                into = used[max(0, starters - pos.base), spots]
                np.maximum(into, table[starters, bench], out=into)
    return used


class _OutOfTimeError(Exception):
    pass


def _check(deadline: float) -> None:
    if time.monotonic() > deadline:
        raise _OutOfTimeError


def _fold(rooms: Table, used: Table, deadline: float = math.inf) -> Table:
    """``rooms`` (``[spots, places, money]``, what the positions folded so far make) with
    one more position's ``used`` folded in: every split of spots, places and money."""
    _check(deadline)
    spots, places, size = rooms.shape
    out = np.full_like(rooms, _NONE)
    for extra in range(min(used.shape[0], places)):
        for taken in range(min(used.shape[1], spots)):
            line = used[extra, taken]
            if line[-1] == _NONE:
                continue
            # Only the amounts of money that buy something more.
            steps = np.flatnonzero(line > np.concatenate(([_NONE], line[:-1])))
            base = rooms[: spots - taken, : places - extra]
            for money, worth in zip(steps.tolist(), line[steps].tolist(), strict=True):
                into = out[taken:, extra:, money:]
                np.maximum(into, base[:, :, : size - money] + worth, out=into)
    return out


def _quarterbacks(plan: _Plan, rooms: Table, used: Table, deadline: float) -> list[Table]:
    """``rooms`` with the quarterbacks folded in, kept apart by how many of them start
    in the superflex."""
    return [_fold(rooms, used[extra : extra + 1], deadline) for extra in range(used.shape[0])]


def _close(plan: _Plan, by_quarterback: Sequence[Table], own: int) -> Table:
    """``[spots, money]``: the best of everyone else, for a position that itself takes
    ``own`` flex or superflex places, using at most that many spots."""
    best = np.full((plan.spots + 1, plan.money + 1), _NONE, np.float32)
    for quarterbacks, rooms in enumerate(by_quarterback):
        for places in range(plan.extra - own - quarterbacks + 1):
            beyond = max(0, places + own - plan.shape.flex)
            np.maximum(best, rooms[:, places] - beyond * plan.superflex_cost, out=best)
    return np.maximum.accumulate(best, axis=0)


def _others(
    plan: _Plan, used: Sequence[Table], deadline: float = math.inf
) -> dict[int, list[Table]]:
    """For each position, the best of all the others: ``[own places][spots, money]``."""
    empty = np.full((plan.spots + 1, plan.extra + 1, plan.money + 1), _NONE, np.float32)
    empty[0, 0] = 0.0

    def fold(rooms: Table, more: Table) -> Table:
        return _fold(rooms, more, deadline)

    backs, receivers, ends = used[0], used[1], used[2]
    kickers = fold(fold(empty, used[3]), used[4])
    with_backs = fold(kickers, backs)
    with_receivers = fold(with_backs, receivers)
    closed = {
        0: _quarterbacks(plan, fold(fold(kickers, receivers), ends), used[_QB], deadline),
        1: _quarterbacks(plan, fold(with_backs, ends), used[_QB], deadline),
        2: _quarterbacks(plan, with_receivers, used[_QB], deadline),
    }
    skill = fold(with_receivers, ends)
    out = {
        index: [_close(plan, rooms, own) for own in range(used[index].shape[0])]
        for index, rooms in closed.items()
    }
    out[_QB] = []
    for own in range(used[_QB].shape[0]):
        best = np.full((plan.spots + 1, plan.money + 1), _NONE, np.float32)
        for places in range(plan.extra - own + 1):
            beyond = max(0, places - plan.shape.flex)
            np.maximum(best, skill[:, places] - beyond * plan.superflex_cost, out=best)
        out[_QB].append(np.maximum.accumulate(best, axis=0))
    for index, position_others in ((3, (0, 1, 2, 4)), (4, (0, 1, 2, 3))):
        if not all(plan.positions[index].held) and any(plan.positions[index].ids):
            rooms = empty
            for other in position_others:
                rooms = fold(rooms, used[other])
            out[index] = [_close(plan, _quarterbacks(plan, rooms, used[_QB], deadline), 0)]
    return out


def _ends(plan: _Plan, pos: _Position, others: Sequence[Table]) -> Table:
    """``[starters, bench, money]``: the best of everyone else for each way the position
    can end. A player being priced is one of those starters or backups, so his spot is
    counted with them."""
    held = sum(pos.held)
    end = np.full((pos.starters + 1, pos.bench + 1, plan.money + 1), _NONE, np.float32)
    for starters in range(pos.starters + 1):
        own = max(0, starters - pos.base)
        if own >= len(others):
            continue
        for bench in range(pos.bench + 1):
            left = plan.spots - max(0, starters + bench - held)
            if left >= 0:
                end[starters, bench] = others[own][left]
    return end


def _join(before: Table, after: Table, money: int) -> float:
    """The best over every split of ``money`` between the two halves of a position."""
    return float((before[:, :, : money + 1] + after[:, :, money::-1]).max())


def _position_bids(
    plan: _Plan, pos: _Position, costs: Sequence[int], tables: list[Table], others: list[Table]
) -> NDArray[np.float64]:
    """The most to bid on each unsold player of one position at one set of prices."""
    bids = np.zeros(len(pos.ids))
    count = len(pos.ids)
    after: list[Table] = [np.empty(0, np.float32)] * (count + 1)
    """After player n: what is still to come."""
    after[count] = _ends(plan, pos, others)
    for player in range(count - 1, -1, -1):
        after[player] = _take_back(after[player + 1], pos, player, costs[player], pos.held[player])
    top = plan.money
    for player in range(count):
        if pos.held[player]:
            continue
        without = _join(tables[player], after[player + 1], top)
        with_him = _take_back(after[player + 1], pos, player, 0, held=True)
        best = _join(tables[player], with_him, top)
        if best <= without + 1e-3:
            continue
        # The least money that, with him, still does as well as without him.
        low, high, value, under = -1, top, best, _NONE
        while high - low > 1:
            middle = (low + high) // 2
            got = _join(tables[player], with_him, middle)
            if got >= without:
                high, value = middle, got
            else:
                low, under = middle, got
        least = float(high)
        if value > under > _NONE:
            least = high - 1 + float((without - under) / (value - under))
        bids[player] = 1.0 + (top - least) * plan.unit
    return bids


def _costs(plan: _Plan, pos: _Position, factor: NDArray[np.float64]) -> list[int]:
    """What each player is planned to cost, in steps of money over the $1 of a spot."""
    over = np.maximum(pos.price * factor - 1.0, 0.0)
    cost = np.floor(over / plan.unit + 0.5).astype(int)
    return [0 if held else int(c) for c, held in zip(cost, pos.held, strict=True)]


def _draw(
    plan: _Plan, factors: Sequence[NDArray[np.float64]], deadline: float = math.inf
) -> list[NDArray[np.float64]]:
    """The bids of every candidate, by position, at one set of prices."""
    costs = [_costs(plan, pos, f) for pos, f in zip(plan.positions, factors, strict=True)]
    tables = []
    for pos, cost in zip(plan.positions, costs, strict=True):
        _check(deadline)
        tables.append(_forward(plan, pos, cost))
    used = [_by_use(plan, pos, t[-1]) for pos, t in zip(plan.positions, tables, strict=True)]
    others = _others(plan, used, deadline)
    bids = []
    for i, pos in enumerate(plan.positions):
        _check(deadline)
        bids.append(
            _position_bids(plan, pos, costs[i], tables[i], others[i])
            if i in others
            else np.zeros(len(pos.ids))
        )
    return bids


@dataclass
class Job:
    """One sheet's planning, ready to be run here or sent to another process."""

    plan: _Plan
    base: list[NDArray[np.float64]]
    """What each player's likely price is multiplied by, per position."""
    spread: list[NDArray[np.float64]]
    noise: list[NDArray[np.float64]]
    """``[player, pair]``: the standard normal draws."""
    time_limit: float


def average_bids(job: Job) -> list[NDArray[np.float64]] | None:
    """Every candidate's bid, by position, averaged over the pairs of price draws done
    within ``job.time_limit`` seconds; ``None`` if not one was."""
    deadline = time.monotonic() + job.time_limit
    total = [np.zeros(len(pos.ids)) for pos in job.plan.positions]
    pairs = job.noise[0].shape[1]
    done = 0
    try:
        while done < pairs:
            both = [
                _draw(
                    job.plan,
                    [
                        b * np.exp(sign * s * z[:, done] - s * s / 2)
                        for b, s, z in zip(job.base, job.spread, job.noise, strict=True)
                    ],
                    deadline,
                )
                for sign in (1.0, -1.0)
            ]
            for bids in both:
                for sum_, more in zip(total, bids, strict=True):
                    sum_ += more
            done += 1
    except _OutOfTimeError:
        pass
    return [sum_ / (2 * done) for sum_ in total] if done else None


Runner = Callable[[Job], list[NDArray[np.float64]] | None]
_runner: Runner = average_bids


def set_runner(runner: Runner) -> Runner:
    """Run every sheet's planning with ``runner`` from now on; returns the one before."""
    global _runner
    before, _runner = _runner, runner
    return before


def plan_bids(
    model: TeamModel,
    levels: ReplacementLevels,
    mine: Sequence[Asset],
    available: Sequence[Asset],
    prices: Mapping[str, float],
    *,
    roster: RosterRequirements,
    spots: int,
    money: int,
    budget_room: int,
) -> dict[str, float] | None:
    """The most to bid on each player of ``available`` the plan can buy (the best
    :data:`CANDIDATES` of each position), in dollars, by player id; anyone not listed is
    worth no bid. ``mine``: the players held. ``prices``: the room's likely price of
    each. ``spots``: open roster spots; ``money``: the spare money above $1 for each.
    ``budget_room``: every team's whole budget added up, which sets the price bands.

    ``None`` when the plan does not cover the league (see :func:`lineup_shape`), with
    more than :data:`MAX_SPOTS` to fill, or with no pair of price draws done within
    :data:`TIME_LIMIT` seconds."""
    shape = lineup_shape(roster)
    if shape is None or not 0 < spots <= MAX_SPOTS or money < 0 or budget_room <= 0:
        return None
    plan = _Plan(shape, model, levels, mine, available, prices, spots, money)
    scale = REFERENCE_MONEY / budget_room
    spread, noise, base = [], [], []
    for pos in plan.positions:
        reference = pos.price * scale
        base.append(np.array([1.0 + headroom(p) for p in reference]))
        spread.append(np.array([_spread(p) for p in reference]))
        noise.append(
            np.array(
                [
                    np.random.default_rng((zlib.crc32(key.encode()), spots)).standard_normal(
                        DRAWS // 2
                    )
                    for key in pos.ids
                ]
            ).reshape(len(pos.ids), DRAWS // 2)
        )
    bids = _runner(Job(plan, base, spread, noise, TIME_LIMIT))
    if bids is None:
        return None
    return {
        key: float(bid)
        for pos, by_position in zip(plan.positions, bids, strict=True)
        for key, bid, held in zip(pos.ids, by_position, pos.held, strict=True)
        if not held and math.isfinite(bid)
    }
