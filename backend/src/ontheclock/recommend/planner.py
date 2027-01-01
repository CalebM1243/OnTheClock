"""The whole-draft planner: choose the pick by playing out the rest of the draft.

For a snake redraft, with our team on the clock:

1. the other teams are simulated to the end of the draft (:func:`room_to_the_end`, our
   seat taking nobody): for every run, the pick at which each player goes;
2. for each option (the best :data:`PER_POSITION` available at each position) and each
   run, take him, then play our later picks: the best gain in weekly lineup points now,
   less what the position will still offer a turn later. When we take a player, the team
   that would have had him takes the next of his position instead;
3. score each finished roster by its best lineup over drawn season-weeks, free agents
   included;
4. options about level with the best (:func:`_tie_width`) go to a starter, then to the
   least crowded bench.

The numbers and formulas are the ones that were tested (issue #682: about 3 points a
season over the live advice on 600 drafts; near ties and the last picks in January 2027 on
1,600 others), so change them only with a new test.

Positions are 0..5 = QB RB WR TE K DEF. A starting slot is a bit mask of the positions
it takes. Points are season points.

The inner loops are compiled by numba (:func:`warm` compiles them, or loads them from
the cache built into the image), and release the interpreter lock while they run. This
module imports numba, so import it only where a plan is about to be made.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
from numba import njit
from numpy.typing import NDArray

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.prediction import pickkernel
from ontheclock.prediction.simulate import NEVER_TAKEN

Floats = NDArray[np.float64]
Ints = NDArray[np.int64]
Bools = NDArray[np.bool_]

RUNS = 100
"""Simulated drafts of the other teams."""
POLICY_DRAWS = 24
"""Drawn weeks our later picks are chosen on."""
DRAWS_PER_RUN = 20
"""Drawn weeks each finished roster is scored on."""
FIRST_RUNS = 40
"""Every option is played on this many runs; the best ones on the rest."""
KEEP = 6
PER_POSITION = 3
WIRE_SHARE = 0.45
NEAR = 3.0
"""Options this close are shown as level, and the widest near tie (:func:`_tie_width`)."""
CLOSE = 1.0
"""The usual near tie. At 3 points a kicker or defense who would start beat a better bench
player rounds before he had to be taken."""
POOL_PER_POSITION = 70
"""The most available players of a position the planner looks at."""
SEASON_WEEKS = 17
NEVER = NEVER_TAKEN
_OWNED_FIRST = 1e4
_WIRE_PLAYERS = 12
"""The most free agents of a position a drawn week can use."""
_ROOM = 200
"""Places for one drawn week's players: our roster and the free agents."""
_MOST_SLOTS = 40

POSITIONS = (
    Position.QB,
    Position.RB,
    Position.WR,
    Position.TE,
    Position.K,
    Position.DEF,
)
_NUMBER = {position: n for n, position in enumerate(POSITIONS)}

# Season-weeks around a projection, fitted on 2020-2024: the spread of the weekly rate,
# the weekly swing (share of the rate, points), the chance to miss a week, and the games
# the projection counts for.
_RATE_SD = np.array([2.3, 2.9, 2.6, 1.6, 1.3, 1.6])
_SWING_SHARE = np.array([0.14, 0.38, 0.42, 0.45, 0.3, 0.3])
_SWING_POINTS = np.array([4.7, 2.4, 2.2, 1.9, 2.0, 4.0])
_MISSES = np.array([0.10, 0.12, 0.14, 0.14, 0.05, 0.0])
_PRIOR_GAMES = np.array([10, 4, 6, 8, 8, 8.0])
_WIRE_ACCESS = (0.23, 0.15, 0.15, 0.15, 1.0, 1.0)  # as TeamSettings


class PlanStopped(Exception):  # noqa: N818 - a stop, not a fault
    """The caller's ``stop`` said to stop: the plan is late or nobody wants it."""


@dataclass(frozen=True)
class PlanInputs:
    """What a plan is made from, apart from the simulated room."""

    board_ids: tuple[str, ...]
    """Player keys of the available players, points falling (at most
    :data:`POOL_PER_POSITION` of a position)."""
    board_pos: Ints
    board_pts: Floats
    own_pos: Ints
    own_pts: Floats
    """Our roster, points falling."""
    picks: Ints
    """Our pick numbers, the one on the clock first."""
    slots: tuple[int, ...]
    room: Ints
    """Per position, how many more we may draft (99: no limit)."""
    waiver: Floats


def slot_masks(roster: RosterRequirements) -> tuple[int, ...]:
    """One mask per starting slot, narrowest kind first (as the team model orders
    them). A slot that takes none of the six positions is left out."""
    ordered = sorted(
        (slot for slot, count in roster.slots.items() if slot.is_starter and count > 0),
        key=lambda slot: (len(slot.eligible), slot.value),
    )
    masks: list[int] = []
    for slot in ordered:
        mask = sum(1 << _NUMBER[p] for p in slot.eligible if p in _NUMBER)
        if mask:
            masks.extend([mask] * roster.slots[RosterSlot(slot)])
    return tuple(masks)


def make_inputs(
    *,
    roster: RosterRequirements,
    available: Sequence[tuple[str, Position | None, float]],
    mine: Sequence[tuple[Position | None, float]],
    picks: Sequence[int],
    room: Mapping[Position, int],
    waiver: Mapping[Position, float],
) -> PlanInputs:
    """The arrays of a plan. ``available``: (player key, position, adjusted points) of
    every player still on the board; ``mine``: (position, points) of our players."""
    board: list[tuple[str, int, float]] = []
    counts = [0] * len(POSITIONS)
    for key, position, points in sorted(available, key=lambda one: (-one[2], one[0])):
        if position is None or position not in _NUMBER:
            continue
        number = _NUMBER[position]
        if counts[number] < POOL_PER_POSITION:
            counts[number] += 1
            board.append((key, number, points))
    own = sorted(
        ((_NUMBER[p], points) for p, points in mine if p is not None and p in _NUMBER),
        key=lambda one: -one[1],
    )
    return PlanInputs(
        board_ids=tuple(key for key, _, _ in board),
        board_pos=np.array([number for _, number, _ in board], np.int64),
        board_pts=np.array([points for _, _, points in board], float),
        own_pos=np.array([number for number, _ in own], np.int64),
        own_pts=np.array([points for _, points in own], float),
        picks=np.array(picks, np.int64),
        slots=slot_masks(roster),
        room=np.array([room.get(p, 99) for p in POSITIONS], np.int64),
        waiver=np.array([waiver.get(p, 0.0) for p in POSITIONS], float),
    )


def taken_on_board(inputs: PlanInputs, player_ids: Sequence[str], taken: Ints) -> Ints:
    """``taken[run, player]`` of the simulated room (players in ``player_ids`` order,
    platform ids) rearranged to the board's order. A player the simulation doesn't
    know is never taken by it."""
    column = {player_id: n for n, player_id in enumerate(player_ids)}
    out = np.full((taken.shape[0], len(inputs.board_ids)), NEVER, np.int64)
    for j, key in enumerate(inputs.board_ids):
        n = column.get(key.split(":", 1)[-1])
        if n is not None:
            out[:, j] = taken[:, n]
    return out


def _beliefs(pos: Ints, pts: Floats, n: int, rng: np.random.Generator) -> Floats:
    """(n, players): what a manager believes each player is worth in a random week of a
    random season; 0 when he is out."""
    players = len(pos)
    mean = np.maximum(pts / SEASON_WEEKS, 0.05)
    sd = _RATE_SD[pos]
    rate = rng.gamma(mean**2 / sd**2, sd**2 / mean, (n, players))
    week = rng.integers(0, SEASON_WEEKS, n)[:, None]
    games = np.floor(week * (1 - _MISSES[pos]) * 0.95 + rng.random((n, players)))
    seen = rate + (_SWING_SHARE[pos] * rate + _SWING_POINTS[pos]) * rng.standard_normal(
        (n, players)
    ) / np.sqrt(np.maximum(games, 1))
    prior = _PRIOR_GAMES[pos]
    believed = np.maximum((prior * pts / SEASON_WEEKS + games * seen) / (prior + games), 0.0)
    playing = rng.random((n, players)) >= _MISSES[pos] + 1 / SEASON_WEEKS
    return np.asarray((believed * playing).astype(np.float32).astype(np.float64))


# ------------------------------------------------------------------ compiled kernels


@njit(cache=True, nogil=True)
def _fill(b: Any, ps: Any, n: int, slots: Any, occ: Any, key: Any) -> float:
    """Best lineup, players in order of key; occ[slot] = roster place or -1. Returns its
    points."""
    ns = len(slots)
    occ[:] = -1
    o = np.empty(n, np.int64)
    for i in range(n):
        x = key[i]
        j = i - 1
        while j >= 0 and key[o[j]] < x:
            o[j + 1] = o[j]
            j -= 1
        o[j + 1] = i
    left = ns
    total = 0.0
    for a in range(n):
        i = o[a]
        if key[i] <= 0 or left == 0:
            break
        for s in range(ns):
            if occ[s] < 0 and (slots[s] >> ps[i]) & 1:
                occ[s] = i
                left -= 1
                total += b[i]
                break
    return total


@njit(cache=True, nogil=True)
def _pushed_out(b: Any, ps: Any, key: Any, slots: Any, occ: Any, tk: Any, tb: Any) -> None:
    """Per position: key and points of the starter a newcomer would push out (through
    chains of moves; 0 for an empty slot)."""
    ns = len(slots)
    for p in range(6):
        reach = 0
        can = 1 << p
        grew = True
        while grew:
            grew = False
            for s in range(ns):
                if not (reach >> s) & 1 and slots[s] & can:
                    reach |= 1 << s
                    grew = True
                    if occ[s] >= 0:
                        can |= 1 << ps[occ[s]]
        k = 1e18
        v = 0.0
        for s in range(ns):
            if (reach >> s) & 1:
                if occ[s] < 0:
                    k = 0.0
                    v = 0.0
                    break
                if key[occ[s]] < k:
                    k = key[occ[s]]
                    v = b[occ[s]]
        tk[p] = k
        tb[p] = v


@njit(cache=True, nogil=True)
def _free_agents(bel: Any, free: Any, need: Any) -> Any:
    """Per draw and position: the best free agents that week, as many as slots that take
    the position."""
    draws = bel.shape[0]
    out = np.full((draws, 6, 12), -1, np.int64)
    for d in range(draws):
        for a in range(6):
            n = 0
            for _ in range(min(need[a], 12)):
                best = -1
                bv = 0.0
                for f in free[a]:
                    if f < 0:
                        break
                    if bel[d, f] <= bv:
                        continue
                    dup = False
                    for h in range(n):
                        if out[d, a, h] == f:
                            dup = True
                    if not dup:
                        best = f
                        bv = bel[d, f]
                if best < 0:
                    break
                out[d, a, n] = best
                n += 1
    return out


@njit(cache=True, nogil=True)
def _week(
    d: int,
    bel: Any,
    compete: Any,
    wire: Any,
    team: Any,
    nt: int,
    pos: Any,
    b: Any,
    ps: Any,
    key: Any,
) -> int:
    """The players available for one drawn week. In a WIRE_SHARE of the draws free agents
    compete for a spot, else they only fill holes. A second kicker or defense adds nothing
    (the wire has one every week)."""
    n = 0
    kickers = 0
    defenses = 0
    for i in range(nt):
        if pos[team[i]] == 4:
            kickers += 1
            if kickers > 1:
                continue
        if pos[team[i]] == 5:
            defenses += 1
            if defenses > 1:
                continue
        x = bel[d, team[i]]
        b[n] = x
        ps[n] = pos[team[i]]
        key[n] = x if compete[d] or x <= 0 or ps[n] >= 4 else x + _OWNED_FIRST
        n += 1
    for a in range(6):
        for f in wire[d, a]:
            if f < 0:
                break
            dup = False
            for i in range(nt):
                if team[i] == f:
                    dup = True
            if dup:
                continue
            b[n] = bel[d, f]
            ps[n] = a
            key[n] = b[n]
            n += 1
    return n


@njit(cache=True, nogil=True)
def _drop(
    team: Any,
    n: int,
    pos: Any,
    pts: Any,
    own_slots: Any,
    waiver: Any,
    how_many: int,
) -> int:
    """A slot left empty is filled from the wire and costs a roster spot: let the least
    useful spare players go."""
    for _ in range(how_many):
        w = -1
        wv = 1e18
        for i in range(n):
            p = pos[team[i]]
            better = 0
            for h in range(n):
                if pos[team[h]] == p and (
                    pts[team[h]] > pts[team[i]] or (pts[team[h]] == pts[team[i]] and h < i)
                ):
                    better += 1
            if better >= own_slots[p] and pts[team[i]] - waiver[p] < wv:
                wv = pts[team[i]] - waiver[p]
                w = i
        if w < 0:
            break
        for i in range(w, n - 1):
            team[i] = team[i + 1]
        n -= 1
    return n


@njit(cache=True, nogil=True)
def _shift(t: Any, pos: Any, size: int, j: int) -> None:
    """We took j. The team that would have had him takes the next of his position
    instead, and so on down the line."""
    p = pos[j]
    cur = t[j]
    while cur < NEVER:
        nx = -1
        nt = NEVER + 1
        free = -1
        for i in range(size):
            if pos[i] != p or i == j or t[i] <= cur:
                continue
            if t[i] == NEVER:
                if free < 0:
                    free = i
            elif t[i] < nt:
                nt = t[i]
                nx = i
        if nx < 0:
            if free >= 0:
                t[free] = cur
            break
        t[nx] = cur
        cur = nt
    t[j] = NEVER


@njit(cache=True, nogil=True)
def _owed(must: Any, cnt: Any) -> int:
    """How many picks are still owed to starting slots that only one position fills."""
    owed = 0
    for p in range(6):
        owed += max(0, must[p] - cnt[p])
    return owed


@njit(cache=True, nogil=True)
def _best_left(t: Any, pos: Any, size: int, mine: Any, pick_no: int, rm: Any) -> Any:
    """Per position we may still draft: the best player there at ``pick_no`` (-1: none)."""
    best = np.full(6, -1, np.int64)
    seen = 0
    for i in range(size):
        p = pos[i]
        if (seen >> p) & 1 or mine[i] or t[i] <= pick_no:
            continue
        seen |= 1 << p
        if rm[p] > 0:
            best[p] = i
        if seen == 63:
            break
    return best


@njit(cache=True, nogil=True)
def _keeps(best: Any, pts: Any, offers: Any, picks: Any, k: int) -> Any:
    """Per position, the share of its best player's points the position still offers a
    turn after our ``k``-th pick (0 at the last turn)."""
    turns = len(picks)
    keeps = np.ones(6)
    nk = k + 1  # after a back-to-back pair, not the pair's second pick
    if nk < turns and picks[nk] == picks[k] + 1:
        nk += 1
    for p in range(6):
        if best[p] >= 0:
            x = pts[best[p]]
            keeps[p] = (
                max(0.0, x - max(0.0, offers[k, p] - offers[nk, p])) / max(x, 1.0)
                if nk < turns
                else 0.0
            )
    return keeps


@njit(cache=True, nogil=True)
def _gains(
    best: Any,
    keeps: Any,
    team: Any,
    n: int,
    pos: Any,
    slots: Any,
    pb: Any,
    pc: Any,
    pw: Any,
) -> Any:
    """Per position: the gain in weekly lineup points of its best player now, less the
    gain of what will still be there a turn later, over the policy weeks."""
    b = np.zeros(_ROOM)
    ps = np.zeros(_ROOM, np.int64)
    key = np.zeros(_ROOM)
    occ = np.zeros(len(slots), np.int64)
    tk = np.zeros(6)
    tb = np.zeros(6)
    now = np.zeros(6)
    later = np.zeros(6)
    for d in range(pb.shape[0]):
        m = _week(d, pb, pc, pw, team, n, pos, b, ps, key)
        _fill(b, ps, m, slots, occ, key)
        _pushed_out(b, ps, key, slots, occ, tk, tb)
        for p in range(6):
            i = best[p]
            if i < 0:
                continue
            x = pb[d, i]
            if x <= 0:
                continue
            first = 0.0 if pc[d] or p >= 4 else _OWNED_FIRST
            if x + first > tk[p]:
                now[p] += x - tb[p]
            x *= keeps[p]
            if x + first > tk[p] and x > 0:
                later[p] += x - tb[p]
    return now - later


@njit(cache=True, nogil=True)
def _choose(best: Any, gains: Any, must: Any, cnt: Any, turns_left: int, owed: int) -> int:
    """The player to take: the largest gain, and an owed position once every turn left
    is owed (-1: nobody can be taken)."""
    j = -1
    bv = -1e18
    for p in range(6):
        if best[p] >= 0:
            v = gains[p]
            if turns_left <= owed and cnt[p] >= must[p]:
                v = 0.1 * v - 1e6
            if v > bv:
                bv = v
                j = best[p]
    return j


@njit(cache=True, nogil=True)
def _season(
    r: int,
    team: Any,
    n: int,
    pos: Any,
    slots: Any,
    eb: Any,
    ec: Any,
    ew: Any,
) -> float:
    """Season points of a finished roster over run ``r``'s drawn weeks."""
    b = np.zeros(_ROOM)
    ps = np.zeros(_ROOM, np.int64)
    key = np.zeros(_ROOM)
    occ = np.zeros(len(slots), np.int64)
    total = 0.0
    for d in range(r * DRAWS_PER_RUN, (r + 1) * DRAWS_PER_RUN):
        m = _week(d, eb, ec, ew, team, n, pos, b, ps, key)
        total += _fill(b, ps, m, slots, occ, key)
    return total * SEASON_WEEKS / DRAWS_PER_RUN


@njit(cache=True, nogil=True)
def _play_out(
    own: Any,
    pos: Any,
    pts: Any,
    size: int,
    taken0: Any,
    picks: Any,
    option: int,
    slots: Any,
    room: Any,
    offers: Any,
    waiver: Any,
    own_slots: Any,
    pb: Any,
    pc: Any,
    pw: Any,
    eb: Any,
    ec: Any,
    ew: Any,
) -> Any:
    """Per run: season points of the roster finished after taking ``option``, and whom we
    took at each of our picks (-1: nobody). offers[k, position]: mean points of the best
    one left at our k-th pick."""
    runs = taken0.shape[0]
    turns = len(picks)
    no = len(own)
    out = np.zeros(runs)
    path = np.full((runs, turns), -1, np.int64)
    must = own_slots.copy()  # QB, TE, K, DEF slots are owed a pick
    must[1] = 0
    must[2] = 0
    t = np.empty(size, np.int64)
    for r in range(runs):
        t[:] = taken0[r]
        team = np.zeros(no + turns, np.int64)
        team[:no] = own
        n = no
        mine = np.zeros(size, np.bool_)
        rm = room.copy()
        j = option
        cnt = np.zeros(6, np.int64)
        for i in own:
            cnt[pos[i]] += 1
        for k in range(turns):
            if k > 0:
                best = _best_left(t, pos, size, mine, picks[k], rm)
                keeps = _keeps(best, pts, offers, picks, k)
                gains = _gains(best, keeps, team, n, pos, slots, pb, pc, pw)
                j = _choose(best, gains, must, cnt, turns - k, _owed(must, cnt))
                if j < 0:
                    continue
            _shift(t, pos, size, j)
            path[r, k] = j
            team[n] = j
            n += 1
            mine[j] = True
            rm[pos[j]] -= 1
            cnt[pos[j]] += 1
        owed = _owed(must, cnt)
        if owed > 0:
            n = _drop(team, n, pos, pts, own_slots, waiver, owed)
        out[r] = _season(r, team, n, pos, slots, eb, ec, ew)
    return out, path


# ----------------------------------------------------------------------------- ranking


def _offers_by_turn(pos: Ints, pts: Floats, taken: Ints, picks: Ints) -> Floats:
    """(our picks, positions): the mean points of the best one left at each."""
    out = np.zeros((len(picks), 6))
    for k, pick_no in enumerate(picks):
        for p in range(6):
            i = np.flatnonzero(pos == p)
            if len(i):
                there = taken[:, i] > pick_no
                out[k, p] = np.where(there.any(1), pts[i][there.argmax(1)], pts[i].min()).mean()
    return out


@dataclass(frozen=True)
class Ranking:
    """The options of a pick, scored."""

    options: Ints
    """Board indexes."""
    scores: Floats
    """Season points per option; the pick is the highest. The winner of a near tie is
    lifted to one point above the best; an option not played out to the end (or ruled
    out for an open starting slot) is at -1e9."""
    best_played: float
    """The highest score before the near ties were settled."""
    paths: Mapping[int, Ints] = field(default_factory=dict)
    """Per option played on every run (by board index): (runs, our picks) board indexes
    of whom we took at each pick, the option first; -1 where nobody could be taken.
    Nothing is scored from it."""


@dataclass(frozen=True)
class NextTurn:
    """What we took at one later pick, counted over the runs."""

    pick_no: int
    runs: int
    position: Position
    """The one taken most."""
    times: int
    """In how many of the runs it was that position."""
    players: tuple[tuple[int, int], ...]
    """Its players taken most: (board index, in how many runs), the most first."""


def next_turns(
    inputs: PlanInputs, ranking: Ranking, option: int, *, turns: int = 2, names: int = 2
) -> tuple[NextTurn, ...]:
    """The next ``turns`` picks after taking board player ``option``. Empty when he was
    not played on every run. A pick at which no run took anybody is left out."""
    path = ranking.paths.get(option)
    if path is None:
        return ()
    out: list[NextTurn] = []
    for k in range(1, min(turns + 1, path.shape[1])):
        taken = path[:, k]
        taken = taken[taken >= 0]
        if not len(taken):
            continue
        by_position = np.bincount(inputs.board_pos[taken], minlength=len(POSITIONS))
        most = int(by_position.argmax())
        who, times = np.unique(taken[inputs.board_pos[taken] == most], return_counts=True)
        first = np.argsort(-times, kind="stable")[:names]
        out.append(
            NextTurn(
                pick_no=int(inputs.picks[k]),
                runs=len(path),
                position=POSITIONS[most],
                times=int(by_position[most]),
                players=tuple((int(who[n]), int(times[n])) for n in first),
            )
        )
    return tuple(out)


def _score(
    play: Callable[[int, int, Ints], Floats], positions: Ints, options: Ints, runs: int
) -> Floats:
    """Every option played on the first runs; the best ones, and the best of each
    position, on the rest. The others are at -1e9."""
    head = min(FIRST_RUNS, runs)
    first = play(0, head, options)
    score = first.mean(1)
    if runs <= head:
        return np.asarray(score)
    top = set(np.argsort(-score)[:KEEP].tolist())
    for p in range(6):
        i = np.flatnonzero(positions == p)
        if len(i):
            top.add(int(i[np.argmax(score[i])]))
    chosen = np.array(sorted(top))
    rest = play(head, runs, options[chosen])
    score = np.full(len(options), -1e9)
    score[chosen] = np.concatenate([first[chosen], rest], 1).mean(1)
    return score


@dataclass(frozen=True)
class _Stage:
    """The drawn weeks and the room every option of one pick is played on."""

    slots: Ints
    own_slots: Ints
    play: Callable[[int, int, int], tuple[Floats, Ints]]
    """(first run, end run, option): season points per run, and whom we took."""


def _stage(
    inputs: PlanInputs, taken: Ints, rng: np.random.Generator, stop: Callable[[], bool] | None
) -> _Stage:
    board_pos, board_pts = inputs.board_pos, inputs.board_pts
    own_pos, own_pts = inputs.own_pos, inputs.own_pts
    picks, room = inputs.picks, inputs.room
    count, runs = len(board_pos), taken.shape[0]
    slots = np.asarray(inputs.slots, np.int64)
    # The kernels don't check bounds: refuse what would run past them.
    if taken.shape[1] != count or runs < 1 or len(picks) < 1:
        raise ValueError("the simulated room doesn't match the board")
    if len(slots) < 1 or len(slots) > _MOST_SLOTS:
        raise ValueError("the lineup has no starting slot, or too many")
    if len(own_pos) + len(picks) + len(POSITIONS) * _WIRE_PLAYERS > _ROOM:
        raise ValueError("the roster is too large to plan")
    own_slots = np.array([sum(int(s) == 1 << p for s in slots) for p in range(6)], np.int64)
    pos = np.concatenate([board_pos, own_pos]).astype(np.int64)
    pts = np.concatenate([board_pts, own_pts]).astype(float)
    own = np.arange(count, len(pos))
    undrafted = (taken < NEVER).mean(0) < 0.5
    free = np.full((6, 14), -1, np.int64)
    for p in range(6):
        i = np.flatnonzero(undrafted & (board_pos == p))[:14]
        free[p, : len(i)] = i
    need = np.array([sum((int(s) >> p) & 1 for s in slots) for p in range(6)], np.int64)

    def check() -> None:
        if stop is not None and stop():
            raise PlanStopped

    def weeks(n: int) -> tuple[Floats, Bools, Ints]:
        believed = _beliefs(pos, pts, n, rng)
        compete = rng.random(n) < WIRE_SHARE
        return believed, compete, _free_agents(believed, free, need)

    check()
    policy = weeks(POLICY_DRAWS)
    final = weeks(DRAWS_PER_RUN * runs)
    offers = _offers_by_turn(board_pos, board_pts, taken, picks)

    def play(lo: int, hi: int, option: int) -> tuple[Floats, Ints]:
        check()  # one option at a time: a late plan stops between
        rows = slice(lo * DRAWS_PER_RUN, hi * DRAWS_PER_RUN)
        points, path = _play_out(
            own,
            pos,
            pts,
            count,
            taken[lo:hi],
            picks,
            option,
            slots,
            room,
            offers,
            inputs.waiver,
            own_slots,
            *policy,
            *[x[rows] for x in final],
        )
        return points, path

    return _Stage(slots, own_slots, play)


def rank(
    inputs: PlanInputs,
    taken: Ints,
    rng: np.random.Generator,
    stop: Callable[[], bool] | None = None,
) -> Ranking:
    """Score every option of the pick on the clock. ``taken[run, board player]``: the
    pick at which the others take each. ``stop`` is asked before each option is played;
    once it says so, :class:`PlanStopped` is raised."""
    board_pos, room, runs = inputs.board_pos, inputs.room, taken.shape[0]
    stage = _stage(inputs, taken, rng, stop)
    options = np.array(
        [j for p in range(6) if room[p] > 0 for j in np.flatnonzero(board_pos == p)[:PER_POSITION]],
        np.int64,
    )
    options.sort()
    if not len(options):
        return Ranking(options, np.zeros(0), 0.0)
    played: dict[int, list[Ints]] = {}

    def play(lo: int, hi: int, which: Ints) -> Floats:
        out = np.zeros((len(which), hi - lo))
        for n, option in enumerate(which):
            out[n], path = stage.play(lo, hi, option)
            played.setdefault(int(option), []).append(path)
        return out

    score = _score(play, board_pos[options], options, runs)
    whole = {option: np.concatenate(parts) for option, parts in played.items()}
    paths = {option: path for option, path in whole.items() if len(path) == runs}
    return replace(_settled(inputs, options, score, stage.slots, stage.own_slots), paths=paths)


def play_options(
    inputs: PlanInputs,
    taken: Ints,
    rng: np.random.Generator,
    options: Sequence[int],
    stop: Callable[[], bool] | None = None,
) -> dict[int, tuple[Floats, Ints]]:
    """Each of ``options`` (board indexes) played on every run of the same room and the
    same drawn weeks: the finished rosters' season points per run, and whom we took at
    each of our picks (:attr:`Ranking.paths`). Nothing is ranked. ``stop`` as in
    :func:`rank`."""
    stage = _stage(inputs, taken, rng, stop)
    return {option: stage.play(0, taken.shape[0], option) for option in options}


def _settled(
    inputs: PlanInputs, options: Ints, score: Floats, slots: Ints, own_slots: Ints
) -> Ranking:
    """The scores with the open starting slots of the last picks, and then the near
    ties, settled."""
    board_pos, picks = inputs.board_pos, inputs.picks
    have = np.bincount(inputs.own_pos, minlength=6)
    # last picks: once every pick left is owed to an open QB, TE, K or DEF starting slot,
    # one of those is filled whatever it costs on paper
    short = [max(0, own_slots[p] - have[p]) if p in (0, 3, 4, 5) else 0 for p in range(6)]
    if len(picks) <= sum(short):
        fills = np.array([short[board_pos[j]] > 0 for j in options])
        if fills.any() and score[fills].max() > -1e8:
            score = np.where(fills, score, -1e9)
    # near ties: a starter first, then the least crowded bench, then the score
    flex = sorted((int(s) for s in slots if s & (s - 1)), key=lambda s: s.bit_count())
    must = len(picks) <= sum(max(0, own_slots[p] - have[p]) for p in range(6))
    best = score.max()
    near = NEAR if must else _tie_width(inputs, int(options[score.argmax()]), flex, own_slots)
    standing: list[tuple[int, float, float]] = []
    for a, j in enumerate(options):
        if score[a] < best - near or score[a] < -1e8:
            standing.append((-1, 0, 0))
            continue
        starts, crowded = _place(inputs, int(j), flex, own_slots)
        standing.append((2 if must and starts else 1, 0.0 if starts else -crowded, score[a]))
    winner = max(range(len(options)), key=lambda a: standing[a])
    score = score.copy()
    score[winner] = best + 1
    return Ranking(options, score, float(best))


def _tie_width(inputs: PlanInputs, leader: int, flex: list[int], own_slots: Ints) -> float:
    """How near the best option (board player ``leader``) another must score to be settled
    by the benches. Wider when he would be one more spare quarterback or tight end behind
    a spare we have: without that, teams collect them for a point."""
    p = int(inputs.board_pos[leader])
    if p not in (_NUMBER[Position.QB], _NUMBER[Position.TE]):
        return CLOSE
    spares = int((inputs.own_pos == p).sum()) - int(own_slots[p])
    if spares < 1 or _place(inputs, leader, flex, own_slots)[0]:
        return CLOSE
    return NEAR


def _place(inputs: PlanInputs, j: int, flex: list[int], own_slots: Ints) -> tuple[bool, float]:
    """Whether board player ``j`` would start for us, and if not how crowded his
    position's bench would be."""
    team = sorted(
        [(-x, 0, int(q)) for x, q in zip(inputs.own_pts, inputs.own_pos, strict=True)]
        + [(-inputs.board_pts[j], 1, int(inputs.board_pos[j]))]
    )
    left = list(own_slots)
    bench = []
    for t in team:
        if left[t[2]] > 0:
            left[t[2]] -= 1
        else:
            bench.append(t)
    for s in flex:
        for t in bench:
            if (s >> t[2]) & 1:
                bench.remove(t)
                break
    p = int(inputs.board_pos[j])
    behind = sum(t[2] == p for t in bench) - 1
    starts = not any(t[1] for t in bench)
    # starters at the position: its own slots, or its share of the flex slots when it
    # has none
    starters = (own_slots[p] or sum(((s >> p) & 1) / s.bit_count() for s in flex)) * (
        1 - _WIRE_ACCESS[p]
    )
    crowded = 1e9 if starters <= 0 else 0.0 if behind <= 0 else (behind + 1) / starters
    return starts, crowded


def warm() -> bool:
    """Compile the kernels, or load them from the cache, on a tiny made-up pick (in the
    image build, and at the server's start, so that no draft waits for the compiler).
    The pick odds' compiled loop (:mod:`ontheclock.prediction.pickkernel`) is loaded
    here too, so numba is imported only where the planner runs. True if all the
    compiled code came from the cache."""
    board_pos = np.repeat(np.arange(6), 3).astype(np.int64)
    inputs = PlanInputs(
        board_ids=tuple(f"sleeper:{n}" for n in range(len(board_pos))),
        board_pos=board_pos,
        board_pts=np.tile([200.0, 150.0, 100.0], 6),
        own_pos=np.array([1], np.int64),
        own_pts=np.array([180.0]),
        picks=np.array([5, 8], np.int64),
        slots=(1, 2, 4, 8, 16, 32, 14),
        room=np.full(6, 99, np.int64),
        waiver=np.zeros(6),
    )
    taken = np.full((2, len(board_pos)), NEVER, np.int64)
    taken[:, ::2] = 6
    rank(inputs, taken, np.random.default_rng(0))
    odds_cached = pickkernel.enable()
    return _planner_from_cache() and odds_cached


def _planner_from_cache() -> bool:
    """Whether the planner's own compiled loop was read from the cache."""
    return sum(_play_out.stats.cache_hits.values()) > 0
