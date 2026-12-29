"""This week's lineup advice for one team (docs/LINEUP.md). Pure: no I/O.

Start from the lineup with the most projected points, show the chance it beats the
opponent's set lineup (in a guillotine league: the chance it isn't the week's lowest), lead
with holes in the set lineup, and suggest a riskier (or safer) player only when that really
raises the chance. The search is bounded: at most starters x bench single swaps.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import NamedTuple

import numpy as np
from scipy.optimize import linear_sum_assignment

from ontheclock.domain.enums import Position
from ontheclock.lineups.league import EMPTY, MAX_PLAYERS_SHOWN, LineupTeam, LineupWeek
from ontheclock.lineups.live import FEW_LEFT, Remaining, Side
from ontheclock.lineups.odds import Spread, doubtful_spread, player_spread, total, win_chance
from ontheclock.lineups.survive import Survival, capped, out_chances
from ontheclock.waivers.defenders import SITS_OUT
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.replay import best_lineup
from ontheclock.waivers.rules import IDP_SLOTS

MIN_GAIN = 0.005
"""A riskier or safer player is suggested only when it raises the win chance this much."""
MIN_POINTS = 0.05
"""A change from the set lineup worth fewer points than this is not suggested."""
CLOSE_CALLS = 4
WORTH_CHANGING = 1.0
"""Changes from the set lineup that promise fewer points than this all together are not
listed: in real 2025 leagues they gained nothing (docs/LINEUP.md)."""
SMALL_CHANGE = 0.5
"""Among changes that are worth making, one worth fewer points than this is a close call,
unless the others need it."""

CLOSE_CALL_COST = 3.0
"""A close call that costs more projected points than this is not shown: it isn't close.
A judgment about what "close" means, not a fitted number."""

DEFENDER_SEATS = frozenset(slot.value for slot in IDP_SLOTS)
"""Seats that take individual defensive players, which we don't rate (issue #1226)."""
UNRATED_NOTE = (
    "Your league starts defensive players. We don't rate them, so the projected points "
    "and win chance leave them out for both teams."
)

UNRATED_PLAYING_NOTE = (
    "Your league starts defensive players. Their points count once they play. Those still to "
    "play count as nothing in the projected points and win chance, for both teams."
)
"""The same once a starter on either side has kicked off: what a defender has scored is in
the score and everything built on it (issue #1656)."""

Chance = Callable[[Collection[str]], float]
"""The odds of a lineup (the players still movable; locked starters are counted in)."""


@dataclass(frozen=True)
class Swap:
    start: str | None
    sit: str | None
    """``None``: the slot was empty."""
    points: float
    odds: float | None
    moves: tuple[tuple[str, str], ...] = ()
    """Starters who must change slot to make room: (player, new slot)."""


@dataclass(frozen=True)
class Hole:
    slot: str
    player: str | None
    """``None``: nobody is set in the slot."""
    reason: str
    fix: Swap | None
    """``None``: nobody on the bench can fill it."""


@dataclass(frozen=True)
class Upside:
    swap: Swap
    kind: str
    """``more upside`` or ``safer``."""


@dataclass(frozen=True)
class Risk:
    """A living team's chance of going out this week."""

    team: str
    chance_out: float
    mine: bool
    team_id: str = ""
    points: float | None = None
    """Scored so far; ``None`` before the games, or when the set lineup or scores aren't
    known."""
    projected: float = 0.0
    """The expected final score: the mean the chance is worked out from."""
    left: int | None = None
    """Starters with some of their game still to come; ``None`` when not known for sure."""


@dataclass(frozen=True)
class Survive:
    """A guillotine league's week, for a team still in."""

    teams_left: int
    chance_set: float
    chance_best: float
    chance_if_they_fix: float | None = None
    """With the suggested lineup, if every rival with a hole fills it."""
    teams: tuple[Risk, ...] = ()
    """Highest risk first, mine with its set lineup."""
    last_week: bool = False


@dataclass(frozen=True)
class Scoreboard:
    """Where the week stands once games have started and their scores are in."""

    points: float
    opponent_points: float | None
    left: int
    """Players of the suggested lineup with some of their game left."""
    opponent_left: int | None
    rough: bool
    """A game is in progress, so what is left of it is an estimate."""
    unscored: bool = False
    """A starter's game began after the scores were read: those aren't counted."""
    ended: bool = False
    """A starter's game was on when the scores were read and is over now."""
    known: bool = True
    """Some counted score is real (a game began before the read)."""
    as_of: datetime | None = None
    """With ``unscored``: when the scores were read."""
    left_ids: tuple[str, ...] = ()
    """The players ``left`` counts, in lineup order."""
    opponent_left_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class Advice:
    starters_known: bool
    best: tuple[tuple[str, str | None], ...]
    """Slot and player of the suggested lineup, in the league's slot order."""
    points_set: float
    points_best: float
    opponent_points: float | None
    odds_set: float | None
    odds_best: float | None
    odds_if_they_fix: float | None
    holes: tuple[Hole, ...] = ()
    changes: tuple[Swap, ...] = ()
    upside: Upside | None = None
    close_calls: tuple[Swap, ...] = ()
    notes: tuple[str, ...] = field(default=())
    survive: Survive | None = None
    """Guillotine leagues only. There a swap's ``odds`` is the change in the chance to
    survive, and the win odds above are ``None``."""
    scoreboard: Scoreboard | None = None
    fine: bool = False
    """The set lineup is worth keeping: the best one adds too few points to act on, and
    its swaps are among the close calls."""
    after: tuple[tuple[str, str | None], ...] = ()
    """Slot and player of the lineup the page tells the manager to have: the set seats,
    with the hole fixes and the listed changes made (``best`` also has the swaps too small
    to list, seated afresh). Empty when there is no lineup to set."""


class _Roster:
    """A team's players with their projections and the seats they can fill."""

    def __init__(self, week: LineupWeek) -> None:
        self.week = week
        self.positions: dict[str, Position] = {
            p: pl.position for p, pl in week.players.items() if pl.position is not None
        }

    def points(self, player_id: str) -> float:
        player = self.week.players.get(player_id)
        if player is None or player.chance == 0.0:
            return 0.0
        return max(player.counted, 0.0)

    def started(self) -> frozenset[str]:
        return frozenset() if self.week.live is None else self.week.live.started

    def left(self, player_id: str) -> Spread:
        """What ``player_id`` has still to score this week."""
        known = self.week.players.get(player_id)
        position = self.positions.get(player_id)
        live = self.week.live
        if live is not None and (share := live.share.get(player_id)) is not None:
            # His game is on or over: the doubt about playing is settled.
            out = known is None or known.chance == 0.0
            spread = player_spread(position, 0.0 if known is None or out else known.this_week)
            spread = Spread(spread.mean * share, spread.variance * share)
        else:
            plays = 1.0 if known is None else known.plays
            spread = doubtful_spread(position, self.points(player_id), plays)
        return capped(spread) if self.week.knockout is not None else spread

    def banked(self, player_id: str) -> float:
        """What he has scored already."""
        live = self.week.live
        return 0.0 if live is None else live.points.get(player_id, 0.0)

    def score(self, player_id: str) -> Spread:
        left = self.left(player_id)
        return Spread(left.mean + self.banked(player_id), left.variance)

    def spread(self, lineup: Collection[str]) -> Spread:
        return total(self.score(p) for p in lineup)

    def side(self, lineup: Collection[str]) -> Side:
        live = self.week.live
        return Side(
            points=sum(self.banked(p) for p in lineup),
            left=tuple((self.positions.get(p), self.left(p)) for p in lineup),
            scores=live is not None and live.scores,
        )

    def locked(self, by_seat: Sequence[str]) -> dict[int, str]:
        """Seat -> the starter who stays in it once games have started: his own has, or he
        is a defender we don't rate. Nobody can be weighed against him, and what he has
        scored counts (issue #1537)."""
        started, seats = self.started(), self.week.seats
        if not started:
            return {}
        return {
            i: p
            for i, p in enumerate(by_seat)
            if p in started or (p != EMPTY and _unrated(self.week, seats[i].value, p))
        }

    def locked_best(self, active: Sequence[str], by_seat: Sequence[str]) -> list[str]:
        """The best lineup a team can still field: whoever has started stays in his
        seat, and the other seats take the best of those who haven't."""
        started = self.started()
        if not started:
            return sorted(self.best(active))
        kept = self.locked(by_seat)
        seats = tuple(s for i, s in enumerate(self.week.seats) if i not in kept)
        rest = _Roster(replace(self.week, seats=seats))
        return [*kept.values(), *sorted(rest.best([p for p in active if p not in started]))]

    def best(self, active: Sequence[str]) -> set[str]:
        worth = {p: self.points(p) for p in active}
        return set(best_lineup(self.week.seats, active, self.positions, worth))

    def fits(self, lineup: Collection[str]) -> bool:
        """Whether every player of ``lineup`` can be seated at once."""
        ids = sorted(lineup)
        seated = best_lineup(self.week.seats, ids, self.positions, dict.fromkeys(ids, 1.0))
        return len(seated) == len(ids)

    def eligible(self, player_id: str, seat: int) -> bool:
        return self.positions.get(player_id) in self.week.seats[seat].eligible

    def path(
        self, placed: Sequence[str | None], player: str, target: int | None
    ) -> tuple[int, list[tuple[str, int]]] | None:
        """How ``player`` gets into seat ``target`` (``None``: any empty one) of
        ``placed``, with the fewest moves: the seat he takes, and who else moves to which
        seat (in the order they can move); ``None`` when he can't."""
        seats = self.week.seats
        order = sorted(range(len(seats)), key=lambda i: (len(seats[i].eligible), i))
        came: dict[int, str] = {}
        queue = [player]
        for mover in queue:
            for i in order:
                if i in came or not self.eligible(mover, i):
                    continue
                came[i] = mover
                occupant = placed[i]
                if occupant is not None:
                    queue.append(occupant)
                elif target is None or i == target:
                    moves: list[tuple[str, int]] = []
                    seat = i
                    while came[seat] != player:
                        moves.append((came[seat], seat))
                        seat = placed.index(came[seat])
                    return seat, moves
        return None

    def place(
        self, placed: list[str | None], player: str, target: int | None = None
    ) -> tuple[tuple[str, str], ...] | None:
        """Seat ``player`` in ``placed`` (in ``target`` if he can get there), moving
        others as needed: the slot changes, (player, new slot); ``None`` (and nothing
        changed) when there is no room for him."""
        path = self.path(placed, player, target)
        if path is None and target is not None:
            path = self.path(placed, player, None)
        if path is None:
            return None
        landing, moves = path
        for mover, seat in moves:
            placed[placed.index(mover)] = None
            placed[seat] = mover
        placed[landing] = player
        return tuple((p, self.week.seats[i].value) for p, i in moves)

    def moves(
        self, placed: Sequence[str | None], start: str, sit: str | None
    ) -> tuple[tuple[str, str], ...]:
        """The slot changes needed to start ``start`` in place of ``sit``."""
        target = None if sit is None or sit not in placed else placed.index(sit)
        moves = self.place([None if p == sit else p for p in placed], start, target)
        if moves is None:  # only legal swaps are asked about
            raise RuntimeError(f"no seat for {start} in place of {sit}")
        return moves

    def seating(self, lineup: Collection[str]) -> list[tuple[str, str | None]]:
        """Each seat with who of ``lineup`` sits in it, the most seated at once, filling
        the narrowest slot a player fits first (so a flex takes who is left over)."""
        seats = self.week.seats
        order = sorted(range(len(seats)), key=lambda i: (len(seats[i].eligible), i))
        holder: dict[int, str] = {}

        def place(player: str, seen: set[int]) -> bool:
            for i in order:
                if i in seen or self.positions.get(player) not in seats[i].eligible:
                    continue
                seen.add(i)
                if i not in holder or place(holder[i], seen):
                    holder[i] = player
                    return True
            return False

        for player in sorted(lineup, key=lambda p: (-self.points(p), p)):
            place(player, set())
        return [(slot.value, holder.get(i)) for i, slot in enumerate(seats)]


def _set_lineup(
    roster: _Roster, team: LineupTeam, set_to: tuple[str, ...]
) -> tuple[list[str], list[str], list[tuple[int, str]]]:
    """Who the team starts, the same by seat (``0``: empty), and its holes: (seat, player
    or ``0``) for each seat that is empty or holds somebody who scores nothing."""
    seats = roster.week.seats
    active = set(team.active)
    starters = list(dict.fromkeys(p for p in set_to if p != EMPTY and p in active))
    if team.in_slot_order and len(set_to) == len(seats):
        placed = [(seats[i].value, p) for i, p in enumerate(set_to)]
    else:
        placed = [(slot, p or EMPTY) for slot, p in roster.seating(starters)]
    by_seat = [p if p in active else EMPTY for _, p in placed]
    by_seat = [EMPTY if p in by_seat[:i] else p for i, p in enumerate(by_seat)]
    holes = [
        (i, p)
        for i, p in enumerate(by_seat)
        if p == EMPTY or (roster.points(p) == 0.0 and not _unrated(roster.week, seats[i].value, p))
    ]
    return starters, by_seat, holes


def set_seats(week: LineupWeek) -> list[tuple[str, str | None]] | None:
    """Who I have set in each seat (``None``: nobody), read and not advised. ``None`` when
    there is no set lineup to show: it wasn't sent, my team is out, or it is best ball.
    Seats of one name are alike and platforms order them differently, so the higher
    projection stands first."""
    if week.out or week.best_ball or week.mine.starters is None:
        return None
    full = _Roster(week)
    _, held, _ = _set_lineup(full, week.mine, week.mine.starters)
    for name in set(week.seats):
        same = [i for i, seat in enumerate(week.seats) if seat == name]
        ranked = sorted((held[i] for i in same), key=lambda p: (p == EMPTY, -full.points(p), p))
        for i, p in zip(same, ranked, strict=True):
            held[i] = p
    return [
        (seat.value, None if p == EMPTY else p) for seat, p in zip(week.seats, held, strict=True)
    ]


def _unrated(week: LineupWeek, slot: str, player: str) -> bool:
    """A defender we know nothing about, set in a defender seat: not a hole."""
    return slot in DEFENDER_SEATS and player not in week.players


def out_defenders(week: LineupWeek) -> list[tuple[str, str, str]]:
    """(seat, player, why) for each defender the team starts who can't play (issue #1655):
    Out, on IR, PUP or suspended, or on a bye. We don't rate defenders, so there is no one to
    name in his place, and nothing of the advice's numbers reads this. A game under way is
    left alone: nothing can be changed."""
    started = week.locked if week.live is None else week.live.started
    set_to = week.mine.starters
    if week.out or week.best_ball or set_to is None:
        return []
    found: list[tuple[str, str, str]] = []
    for seat, player_id in enumerate(set_to):
        defender = week.defenders.get(player_id)
        if defender is None or player_id in week.players or player_id in started:
            continue
        if defender.bye_week == week.week:
            reason = "on a bye"
        elif defender.injury in SITS_OUT:
            reason = defender.injury
        else:
            continue
        in_order = week.mine.in_slot_order and len(set_to) == len(week.seats)
        slot = week.seats[seat].value if in_order else defender.position or "IDP_FLEX"
        found.append((slot, player_id, reason))
    return found


_DEFENDER_GROUPS = {
    "DE": "DL",
    "DT": "DL",
    "NT": "DL",
    "ILB": "LB",
    "MLB": "LB",
    "OLB": "LB",
    "CB": "DB",
    "S": "DB",
    "SS": "DB",
    "FS": "DB",
}
BENCH_DEFENDERS_NAMED = 2


def defender_gaps(week: LineupWeek) -> list[tuple[str, str, str, tuple[str, ...]]]:
    """(seat, player, why, bench) for the alerts (issue #1688): :func:`out_defenders`, and
    in a league whose defenders we don't rate each empty defender seat (player ``""``, why
    ``"empty"``). ``bench``: the person's defenders who could sit there and play this week,
    at most :data:`BENCH_DEFENDERS_NAMED`, in no order of merit: we have none."""
    set_to = week.mine.starters
    if week.out or week.best_ball or set_to is None:
        return []
    gaps = out_defenders(week)
    if doesnt_rate_defenders(week) and len(set_to) == len(week.seats):
        gaps += [
            (slot.value, "", "empty")
            for slot, player_id in zip(week.seats, set_to, strict=True)
            if player_id in ("", EMPTY) and slot.value in DEFENDER_SEATS
        ]
    started = week.locked if week.live is None else week.live.started
    free = [
        (player_id, _DEFENDER_GROUPS.get(d.position or "", d.position))
        for player_id in week.mine.active
        if (d := week.defenders.get(player_id)) is not None
        and player_id not in set_to
        and player_id not in started
        and d.injury not in SITS_OUT
        and d.bye_week != week.week
    ]
    return [
        (slot, player_id, why, tuple(p for p, group in free if slot in (group, "IDP_FLEX")))
        for slot, player_id, why in gaps
    ]


def _kicked_off(week: LineupWeek) -> bool:
    """Whether a starter on either side has had his game begin."""
    live = week.live
    if live is None:
        return False
    teams = [week.mine] if week.opponent is None else [week.mine, week.opponent]
    starters = {p for t in teams for p in t.starters or ()}
    return bool(starters & (live.started | live.share.keys() | live.finished))


def doesnt_rate_defenders(week: LineupWeek) -> bool:
    """The league starts defensive players and none are rated here (ESPN sends its own)."""
    return any(s.value in DEFENDER_SEATS for s in week.seats) and not any(
        p.position is not None and p.position.value in DEFENDER_SEATS | {"IDP_FLEX"}
        for p in week.players.values()
    )


def _reason(player: LivePlayer | None) -> str:
    if player is None:
        return "empty"
    if player.chance == 0.0 and player.injury:
        return player.injury
    return "no game or no points projected"


class _Planner:
    """Turns the set lineup and the best one into holes and start/sit pairs."""

    def __init__(self, roster: _Roster, current: list[str], chance: Chance | None) -> None:
        self.roster = roster
        self.current = current
        self.chance = chance
        """A lineup's chance to win the matchup or survive the week; ``None``: no odds."""

    def odds(self, lineup: Collection[str]) -> float | None:
        if self.chance is None:
            return None
        return self.chance(lineup)

    def swap(self, lineup: Collection[str], start: str | None, sit: str | None) -> Swap:
        after = {p for p in lineup if p != sit} | ({start} if start else set())
        before, now = self.odds(lineup), self.odds(after)
        points = self.roster.spread(after).mean - self.roster.spread(lineup).mean
        return Swap(start, sit, points, None if before is None or now is None else now - before)

    def fills(self, placed: Sequence[str | None], ins: Sequence[str]) -> list[str]:
        """Which bench players go into empty seats: as many as fit without anybody
        sitting, those who go straight into one first."""
        roster = self.roster
        free = [i for i, p in enumerate(placed) if p is None]
        direct = {p: any(roster.eligible(p, i) for i in free) for p in ins}
        trial = list(placed)
        return [
            p
            for p in sorted(ins, key=lambda p: (not direct[p], -roster.points(p), p))
            if roster.place(trial, p) is not None
        ]

    def fill_steps(
        self, fixed: list[str | None], holes: Sequence[int], fills: Sequence[str]
    ) -> list[tuple[int, str, tuple[tuple[str, str], ...]]]:
        """(hole seat filled, player, slot changes), one step at a time on ``fixed``
        (changed in place), the fewest moves first."""
        roster = self.roster
        left, open_seats = list(fills), list(holes)
        steps: list[tuple[int, str, tuple[tuple[str, str], ...]]] = []
        while left:
            options = [
                (len(path[1]), seat, order, player)
                for order, player in enumerate(left)
                for seat in open_seats
                if (path := roster.path(fixed, player, seat)) is not None
            ]
            if not options:  # the fills all fit together
                raise RuntimeError(f"no seat for {left}")
            _, seat, _, player = min(options)
            steps.append((seat, player, roster.place(fixed, player, seat) or ()))
            left.remove(player)
            open_seats.remove(seat)
        return steps

    def pairs(
        self, fixed: Sequence[str | None], outs: Sequence[str], ins: Sequence[str]
    ) -> list[tuple[str, str]]:
        """(start, sit) one to one, only pairs that can be seated once the one sitting
        leaves ``fixed``. Ones that don't lose points and keep
        the position come first."""
        roster = self.roster
        if not outs or not ins:
            return []
        cost = np.full((len(ins), len(outs)), 10_000.0)
        for row, start in enumerate(ins):
            for col, sit in enumerate(outs):
                freed = [None if p == sit else p for p in fixed]
                if roster.path(freed, start, None) is None:
                    continue
                worse = roster.points(start) < roster.points(sit)
                moved = roster.positions.get(start) != roster.positions.get(sit)
                cost[row, col] = 100.0 * worse + 10.0 * moved
        rows, cols = linear_sum_assignment(cost)
        return [
            (ins[int(r)], outs[int(c)])
            for r, c in zip(rows, cols, strict=True)
            if cost[r, c] < 10_000.0
        ]


def _plan(
    planner: _Planner,
    by_seat: Sequence[str],
    holes: list[tuple[int, str]],
    best: set[str],
) -> tuple[list[Hole], list[Swap], set[str]]:
    roster = planner.roster
    seats = roster.week.seats
    empty = [i for i, _ in holes]
    # Who scores stays in the seat he is set in (the platform allows him there).
    placed = [None if i in empty else p for i, p in enumerate(by_seat)]
    held = {p for p in placed if p is not None}
    ins = sorted(best - set(planner.current), key=lambda p: (-roster.points(p), p))
    fills = planner.fills(placed, ins)
    fixed = list(placed)  # the lineup once the fixes are made
    players_in = dict(holes)

    def hole(seat: int, fix: Swap | None) -> Hole:
        player = players_in[seat]
        return Hole(
            seats[seat].value,
            None if player == EMPTY else player,
            _reason(roster.week.players.get(player)),
            fix,
        )

    found: list[Hole] = []
    for seat, start, moves in planner.fill_steps(fixed, empty, fills):
        sit = None if players_in[seat] == EMPTY else players_in[seat]
        found.append(hole(seat, replace(planner.swap(planner.current, start, sit), moves=moves)))
        empty.remove(seat)
    found += [hole(seat, None) for seat in empty]
    rest = [p for p in ins if p not in fills]
    outs = sorted(held - best, key=lambda p: (roster.points(p), p))
    lineup = set(best)
    changes: list[Swap] = []
    for start, sit in planner.pairs(fixed, outs, rest):
        swap = planner.swap(planner.current, start, sit)
        kept = (lineup - {start}) | {sit}
        # Once games have started, more points can mean a lower chance: keep the player.
        live = roster.week.live is not None and roster.week.live.scores
        worse = live and swap.odds is not None and swap.odds <= -MIN_GAIN
        if (swap.points < MIN_POINTS or worse) and roster.fits(kept):
            lineup = kept
        else:
            changes.append(replace(swap, moves=roster.moves(fixed, start, sit)))
    changes.sort(key=lambda s: (-s.points, s.start or ""))
    return found, changes, lineup


def _set_aside(
    planner: _Planner, holes: bool, changes: list[Swap], lineup: set[str]
) -> tuple[list[Swap], list[Swap], set[str]]:
    """``changes`` split into those to list and those too small to act on, and the lineup
    the team has once it has made the listed ones (and filled its holes).

    Under :data:`WORTH_CHANGING` in all, with no hole, the set lineup stays. Otherwise a
    change under :data:`SMALL_CHANGE` is set aside when the rest can be seated without
    it, so changes that depend on one another stay together."""
    if not changes:
        return changes, [], lineup
    roster = planner.roster
    gain = roster.spread(lineup).mean - roster.spread(planner.current).mean
    # Rounded: sums of projections land a hair either side of a limit.
    stays = set(planner.current)
    # A set lineup that can't be seated as sent is never called fine.
    if not holes and round(gain, 6) < WORTH_CHANGING and roster.fits(stays):
        return [], changes, stays
    after = set(lineup)
    small: list[Swap] = []
    for swap in reversed(changes):  # the smallest first
        if round(swap.points, 6) >= SMALL_CHANGE:
            continue
        kept = (after - {swap.start}) | {swap.sit}
        without = {p for p in kept if p is not None}
        if roster.fits(without):
            after = without
            small.append(swap)
    listed = [s for s in changes if s not in small]
    if not listed and not holes:
        # Together they are worth making: don't hide every one of them.
        return changes, [], lineup
    return listed, small, after


def _after_seats(
    roster: _Roster,
    by_seat: Sequence[str],
    after: set[str],
    found: Sequence[Hole],
    listed: Sequence[Swap],
) -> list[str | None]:
    """Who sits in each of ``roster``'s seats once the fixes and the listed changes are
    made: everybody who stays keeps the seat he is set in, and each player brought in
    takes the seat of the one he replaces (or the nearest he can reach)."""
    placed: list[str | None] = [p if p in after else None for p in by_seat]
    index = {p: i for i, p in enumerate(by_seat) if p != EMPTY}
    seats = roster.week.seats
    wants: list[tuple[str, int | None]] = []
    for hole in found:
        if hole.fix is None or hole.fix.start is None:
            continue
        if hole.player is not None:
            target = index.get(hole.player)
        else:
            target = next(
                (i for i, p in enumerate(by_seat) if p == EMPTY and seats[i].value == hole.slot),
                None,
            )
        wants.append((hole.fix.start, target))
    wants += [(s.start, index.get(s.sit or "")) for s in listed if s.start is not None]
    wants += [(p, None) for p in sorted(after)]
    for player, target in wants:
        if player in after and player not in placed:
            roster.place(placed, player, target)
    return placed


def _single_swaps(
    planner: _Planner, lineup: set[str], active: Sequence[str]
) -> list[tuple[str, str]]:
    """Every legal (start, sit) swap into ``lineup`` with players who score."""
    roster = planner.roster
    bench = [p for p in active if p not in lineup and roster.points(p) > 0.0]
    out: list[tuple[str, str]] = []
    for start in sorted(bench):
        for sit in sorted(lineup):
            same = roster.positions.get(start) == roster.positions.get(sit)
            if same or roster.fits((lineup - {sit}) | {start}):
                out.append((start, sit))
    return out


def _upside(planner: _Planner, swaps: Sequence[tuple[str, str]], lineup: set[str]) -> Upside | None:
    roster = planner.roster
    best: Swap | None = None
    for start, sit in swaps:
        if roster.points(start) > roster.points(sit):
            continue
        swap = planner.swap(lineup, start, sit)
        if swap.odds is None or swap.odds < MIN_GAIN:
            continue
        if best is None or best.odds is None or swap.odds > best.odds:
            best = swap
    if best is None or best.start is None or best.sit is None:
        return None
    if roster.week.live is None or not roster.week.live.scores:
        more = roster.spread([best.start]).variance > roster.spread([best.sit]).variance
    else:
        # With so little left, the shape of a score matters more than its variance: a
        # player who projects lower and still helps the team behind is the upside.
        more = (planner.odds(lineup) or 0.0) < 0.5
    return Upside(best, "more upside" if more else "safer")


def _close_calls(
    planner: _Planner, swaps: Sequence[tuple[str, str]], lineup: set[str], skip: Upside | None
) -> list[Swap]:
    """The swaps that cost the least (win chance, else points), one per incoming player."""
    skipped = None if skip is None else (skip.swap.start, skip.swap.sit)
    priced = [planner.swap(lineup, a, b) for a, b in swaps if (a, b) != skipped]
    priced = [s for s in priced if -s.points <= CLOSE_CALL_COST]
    priced.sort(key=lambda s: (-(s.odds if s.odds is not None else 0.0), -s.points, s.start, s.sit))
    chosen: dict[str, Swap] = {}
    for swap in priced:
        if swap.start is not None and swap.start not in chosen:
            chosen[swap.start] = swap
    return list(chosen.values())[:CLOSE_CALLS]


def _matchup_chance(
    full: _Roster, locked: Sequence[str], current: Sequence[str], theirs: Sequence[str]
) -> Chance:
    """My chance to outscore ``theirs``: a bell curve, or each player's own curve when
    few are left."""
    live = full.week.live
    left = sum(full.left(p).mean > 0.0 for p in (*locked, *current, *theirs))
    if live is None or not live.scores or left >= FEW_LEFT:
        opponent = full.spread(theirs)
        return lambda lineup: win_chance(full.spread([*locked, *lineup]), opponent)
    exact = Remaining()

    def curves(lineup: Collection[str]) -> list[tuple[Position | None, Spread]]:
        return [(full.positions.get(p), full.left(p)) for p in sorted(lineup)]

    def banked(lineup: Collection[str]) -> float:
        return sum(full.banked(p) for p in sorted(lineup))

    against, their_points = curves(theirs), banked(theirs)

    def chance(lineup: Collection[str]) -> float:
        mine = [*locked, *lineup]
        return exact.chance(curves(mine), against, banked(mine) - their_points)

    return chance


@dataclass(frozen=True)
class _Mine:
    """My side of the week: what can still be changed, and who is locked in."""

    roster: _Roster
    """The seats and rules for the players still movable."""
    current: list[str]
    by_seat: list[str]
    holes: list[tuple[int, str]]
    active: list[str]
    best: set[str]
    locked: Mapping[int, str]
    """Seat -> the starter who stays (:meth:`_Roster.locked`)."""


def _mine(full: _Roster, notes: list[str]) -> _Mine:
    week, started = full.week, full.started()
    team = week.mine
    active = sorted(dict.fromkeys(team.active))[:MAX_PLAYERS_SHOWN]
    locked: dict[int, str] = {}
    roster = full
    if started:
        if team.starters is not None:
            _, placed, _ = _set_lineup(full, team, team.starters)
            locked = full.locked(placed)
            seats = tuple(s for i, s in enumerate(week.seats) if i not in locked)
            roster = _Roster(replace(week, seats=seats))
            still = tuple(p for i, p in enumerate(placed) if i not in locked)
            team = replace(team, starters=still, in_slot_order=True)
        active = [p for p in active if p not in started]
    best = roster.best(active)
    if team.starters is not None:
        current, by_seat, holes = _set_lineup(
            roster, replace(team, active=tuple(active)), team.starters
        )
        return _Mine(roster, current, by_seat, holes, active, best, locked)
    if not team.in_slot_order:  # only ESPN's read comes through the extension
        notes.append(
            "Your set lineup wasn't sent, so only the best lineup is shown. "
            "Update the extension to compare them."
        )
    by_seat = [p or EMPTY for _, p in roster.seating(best)]
    return _Mine(roster, sorted(best), by_seat, [], active, best, locked)


def _unknown_score(full: _Roster, team: LineupTeam) -> bool:
    """Whether a team's score can't be told: games of theirs have started and which of
    them it is playing wasn't sent."""
    return team.starters is None and not full.started().isdisjoint(team.active)


class _Rival(NamedTuple):
    team: LineupTeam
    now: Spread
    """Its score as set (its best lineup when not sent)."""
    later: Spread
    """Its score once it fills any hole."""
    lineup: list[str]


@dataclass(frozen=True)
class _Against:
    """Whom the week is played against, and the odds that gives."""

    chance: Chance | None = None
    theirs: list[str] | None = None
    theirs_best: list[str] | None = None
    survival: Survival | None = None
    rivals: tuple[_Rival, ...] = ()


def _against(full: _Roster, mine: _Mine, notes: list[str]) -> _Against:
    week = full.week
    kept = list(mine.locked.values())
    if full.started() and week.mine.starters is None:
        # Who of mine is already playing isn't known, so neither is my score.
        notes.append("Some games have started, so there are no odds without your lineup.")
        return _Against()
    teams = week.knockout.rivals if week.knockout is not None else ()
    if week.opponent is not None and week.no_odds is None:
        teams = (week.opponent,)
    if any(_unknown_score(full, t) for t in teams):
        notes.append(
            "Some games have started and another team's lineup wasn't sent, so there are no odds."
        )
        return _Against()
    if week.knockout is not None:
        rivals = _rivals(full, week.knockout.rivals, notes)
        survival = Survival([rival.now for rival in rivals])

        def survive(lineup: Collection[str]) -> float:
            return survival.chance(full.spread([*kept, *lineup]))

        return _Against(survive, survival=survival, rivals=tuple(rivals))
    theirs, theirs_best = _opponent(week, full, notes)
    if theirs is None:
        return _Against()
    chance = _matchup_chance(full, kept, mine.current, theirs)
    return _Against(chance, theirs, theirs_best)


BEST_BALL_NOTE = "Best ball: Sleeper counts your best lineup by itself, so there is nothing to set."


def _best_set(week: LineupWeek) -> LineupWeek:
    """``week`` with both teams set to their best lineup: what a best ball league scores."""
    roster = _Roster(week)

    def best(team: LineupTeam) -> LineupTeam:
        active = sorted(dict.fromkeys(team.active))[:MAX_PLAYERS_SHOWN]
        worth = {p: max(roster.score(p).mean, 0.0) for p in active}
        chosen = best_lineup(week.seats, active, roster.positions, worth)
        seated = tuple(p or EMPTY for _, p in roster.seating(chosen))
        return replace(team, starters=seated, in_slot_order=True)

    return replace(
        week,
        best_ball=False,
        mine=best(week.mine),
        opponent=None if week.opponent is None else best(week.opponent),
    )


FILLED = 1000.0
"""Added to each score so a seat is filled even by a player below zero, as the platform does."""


def scored_best(week: LineupWeek, team: LineupTeam) -> float:
    """A best ball team's points so far: those of the best lineup of what has been
    scored, which need not be the one expected to end up best."""
    live = week.live
    if live is None:
        return 0.0
    roster = _Roster(week)
    # A defender we don't rate can't be weighed: the platform's own pick stands.
    kept = {
        i: p
        for i, (seat, p) in enumerate(zip(week.seats, team.starters or (), strict=False))
        if p in live.share and _unrated(week, seat.value, p)
    }
    seats = tuple(s for i, s in enumerate(week.seats) if i not in kept)
    played = sorted(p for p in set(team.active) if p in live.share)[:MAX_PLAYERS_SHOWN]
    worth = {p: roster.banked(p) + FILLED for p in played}
    chosen = best_lineup(seats, played, roster.positions, worth)
    return sum(roster.banked(p) for p in [*kept.values(), *sorted(chosen)])


def _best_ball_board(week: LineupWeek, board: Scoreboard) -> Scoreboard:
    """``board`` of the lineups expected to end up best, with best ball's points so far.
    Anyone on a roster can still count, so it isn't over while one of them has to play."""
    live, roster = week.live, _Roster(week)
    if live is None:  # there is a scoreboard only once games have started
        return board

    def left(team: LineupTeam, expected: tuple[str, ...]) -> tuple[str, ...]:
        return expected or tuple(
            p for p in sorted(set(team.active)) if p in live.pending and roster.left(p).mean
        )

    teams = [week.mine, *([] if week.opponent is None else [week.opponent])]
    active = {p for t in teams for p in t.active}
    other = week.opponent
    mine = left(week.mine, board.left_ids)
    theirs = (
        None
        if other is None or board.opponent_left is None
        else left(other, board.opponent_left_ids)
    )
    return replace(
        board,
        points=scored_best(week, week.mine),
        opponent_points=None if other is None else scored_best(week, other),
        left=len(mine),
        left_ids=mine,
        opponent_left=None if theirs is None else len(theirs),
        opponent_left_ids=theirs or (),
        rough=any(0.0 < live.share.get(p, 1.0) < 1.0 for p in active),
        known=any(p in live.share for p in active),
    )


def _best_ball_survive(week: LineupWeek, survive: Survive) -> Survive:
    rivals = () if week.knockout is None else week.knockout.rivals
    teams = {t.team_id: t for t in (week.mine, *rivals)}
    return replace(
        survive,
        teams=tuple(
            r if r.points is None else replace(r, points=scored_best(week, teams[r.team_id]))
            for r in survive.teams
        ),
    )


def _best_ball(week: LineupWeek) -> Advice:
    advice = advise(_best_set(week))
    board, survive = advice.scoreboard, advice.survive
    return replace(
        advice,
        scoreboard=None if board is None else _best_ball_board(week, board),
        survive=None if survive is None else _best_ball_survive(week, survive),
        holes=(),
        changes=(),
        upside=None,
        close_calls=(),
        fine=False,
        points_best=advice.points_set,
        odds_best=advice.odds_set,
        odds_if_they_fix=None,
        notes=(*advice.notes, BEST_BALL_NOTE),
        after=advice.best,
    )


def advise(week: LineupWeek) -> Advice:
    if week.out:
        return Advice(True, (), 0.0, 0.0, None, None, None, None)
    if week.best_ball:
        return _best_ball(week)
    full = _Roster(week)
    notes: list[str] = []
    if week.live is not None and week.live.note is not None:
        notes.append(week.live.note)
    mine = _mine(full, notes)
    # The Waivers tab counts him as coming back; here he can't start until he has.
    notes.extend(
        f"{week.players[p].name} is in an IR slot but is projected to play. He is left out "
        "of these lineups until you move him off IR."
        for p in week.mine.ir[:MAX_PLAYERS_SHOWN]
        if full.points(p) > 0 and p not in full.started()
    )
    if doesnt_rate_defenders(week):
        notes.append(UNRATED_PLAYING_NOTE if _kicked_off(week) else UNRATED_NOTE)
    against = _against(full, mine, notes)
    roster, current, locked = mine.roster, mine.current, mine.locked
    planner = _Planner(roster, current, against.chance)
    found, changes, lineup = _plan(planner, mine.by_seat, mine.holes, mine.best)
    listed, small, after = _set_aside(planner, bool(found), changes, lineup)
    # Upside and close calls are about the lineup the team will have, not the best one.
    swaps = _single_swaps(planner, after, mine.active)
    # Never tell the manager to bring back a player the listed changes just benched.
    benched = {s.sit for s in listed if s.sit is not None}
    benched |= {h.fix.sit for h in found if h.fix is not None and h.fix.sit is not None}
    swaps = [(a, b) for a, b in swaps if a not in benched]
    upside = _upside(planner, swaps, after)
    seating = [p for _, p in roster.seating(after)]

    def shown(swap: Swap) -> Swap:
        return replace(swap, moves=roster.moves(seating, swap.start or "", swap.sit))

    calls = [shown(c) for c in _close_calls(planner, swaps, after, upside)]
    if small:
        # The swaps set aside lead the close calls, as worked out from the set lineup.
        first = sorted(small, key=lambda s: (-s.points, s.start or ""))
        starting = {s.start for s in first}
        rest = [c for c in calls if c.start not in starting]
        calls = [*first, *rest][: max(CLOSE_CALLS, len(first))]
    if upside is not None:
        upside = replace(upside, swap=shown(upside.swap))
    now_in, then_in = [*locked.values(), *current], [*locked.values(), *lineup]
    survive = None
    if against.survival is not None:
        survive = _survive(full, against.survival, against.rivals, now_in, full.spread(then_in))
    wins = None if week.knockout is not None else planner
    theirs, known = against.theirs, week.mine.starters is not None
    open_seats = iter(roster.seating(lineup))
    open_after = iter(_after_seats(roster, mine.by_seat, after, found, listed))
    return Advice(
        starters_known=known,
        best=tuple(
            (seat.value, locked[i]) if i in locked else next(open_seats)
            for i, seat in enumerate(week.seats)
        ),
        points_set=full.spread(now_in).mean,
        points_best=full.spread(then_in).mean,
        opponent_points=None if theirs is None else full.spread(theirs).mean,
        odds_set=None if wins is None else wins.odds(current),
        odds_best=None if wins is None else wins.odds(lineup),
        odds_if_they_fix=(
            None
            if against.theirs_best is None
            else win_chance(full.spread(then_in), full.spread(against.theirs_best))
        ),
        holes=tuple(found),
        changes=tuple(listed),
        upside=upside,
        close_calls=tuple(calls),
        notes=tuple(notes),
        survive=survive,
        scoreboard=_scoreboard(full, then_in, theirs) if known else None,
        fine=bool(small) and not listed and not found,
        after=tuple(
            (seat.value, locked[i]) if i in locked else (seat.value, next(open_after))
            for i, seat in enumerate(week.seats)
        ),
    )


def _scoreboard(
    full: _Roster, mine: Sequence[str], theirs: Sequence[str] | None
) -> Scoreboard | None:
    live = full.week.live
    # Best ball locks no one (``started`` is empty), so scores show by ``share``.
    if live is None or not live.scores or not (live.started or live.share):
        return None

    def left(lineup: Sequence[str]) -> tuple[str, ...]:
        return tuple(
            p
            for p in lineup
            if p not in live.finished
            and (full.left(p).mean > 0.0 or (p in live.pending and p not in full.week.players))
        )

    mine_left = left(mine)
    theirs_left = () if theirs is None else left(theirs)
    both = [*mine, *(theirs or ())]
    return Scoreboard(
        points=sum(full.banked(p) for p in mine),
        opponent_points=None if theirs is None else sum(full.banked(p) for p in theirs),
        left=len(mine_left),
        left_ids=mine_left,
        opponent_left=None if theirs is None else len(theirs_left),
        opponent_left_ids=theirs_left,
        rough=any(0.0 < live.share.get(p, 1.0) < 1.0 for p in both),
        unscored=bool(live.unscored),
        ended=bool(live.ended),
        known=any(p in live.share for p in both),
        as_of=live.as_of,
    )


def _rivals(roster: _Roster, teams: Sequence[LineupTeam], notes: list[str]) -> list[_Rival]:
    out: list[_Rival] = []
    unsent = 0
    for team in teams:
        active = sorted(dict.fromkeys(team.active))[:MAX_PLAYERS_SHOWN]
        if team.starters is None:
            unsent += 1
            assumed = roster.locked_best(active, ())
            best = roster.spread(assumed)
            out.append(_Rival(team, best, best, assumed))
            continue
        current, by_seat, holes = _set_lineup(roster, team, team.starters)
        spread = roster.spread(current)
        best = roster.spread(roster.locked_best(active, by_seat))
        fixes = bool(holes) and best.mean - spread.mean >= MIN_POINTS
        out.append(_Rival(team, spread, best if fixes else spread, current))
    if unsent:
        who = "1 team's set lineup" if unsent == 1 else f"{unsent} teams' set lineups"
        notes.append(f"{who} wasn't sent: the best lineup is assumed.")
    return out


def _risk(
    roster: _Roster,
    team: LineupTeam,
    lineup: Sequence[str],
    spread: Spread,
    chance_out: float,
    mine: bool,
) -> Risk:
    """Where a living team stands: the numbers its chance is worked out from."""
    live = roster.week.live
    points = left = None
    scored = roster.week.scored or {}
    # A starter whose game has begun but whose score wasn't sent (a rival's Sleeper matchup
    # can be missing) is counted as 0: no score is better than one that is too low.
    unsent = live is not None and any(p in live.share and p not in scored for p in lineup)
    games_on = live is not None and bool(live.started or live.share)
    if live is not None and live.scores and games_on and team.starters is not None and not unsent:
        points = sum(roster.banked(p) for p in sorted(lineup))
        # A score missing or cut short, or a starter we know nothing about (a defensive
        # player), leaves open who is still to play.
        short = (live.unscored | live.ended).intersection(lineup)
        knockout = roster.week.knockout
        known = all(p == EMPTY or p in roster.week.players for p in team.starters)
        if known and knockout is not None and knockout.all_known and not short:
            left = sum(p in live.pending for p in lineup)
    return Risk(team.label, chance_out, mine, team.team_id, points, spread.mean, left)


def _survive(
    roster: _Roster,
    survival: Survival,
    rivals: Sequence[_Rival],
    set_in: Sequence[str],
    suggested: Spread,
) -> Survive:
    week = roster.week
    set_to = roster.spread(set_in)
    spreads = [set_to, *(rival.now for rival in rivals)]
    mine = survival.chance(set_to)
    chances = [1.0 - mine, *out_chances(spreads)[1:]]
    standing = [
        _risk(roster, week.mine, set_in, set_to, chances[0], True),
        *(
            _risk(roster, rival.team, rival.lineup, rival.now, chance, False)
            for rival, chance in zip(rivals, chances[1:], strict=True)
        ),
    ]
    teams = sorted(standing, key=lambda r: (-r.chance_out, not r.mine, r.team))
    fixed = None
    if any(rival.now != rival.later for rival in rivals):
        fixed = Survival([rival.later for rival in rivals]).chance(suggested)
    return Survive(
        teams_left=len(standing),
        chance_set=mine,
        chance_best=survival.chance(suggested),
        chance_if_they_fix=fixed,
        teams=tuple(teams),
        last_week=week.knockout is not None and week.knockout.last_week,
    )


def _opponent(
    week: LineupWeek, roster: _Roster, notes: list[str]
) -> tuple[list[str] | None, list[str] | None]:
    """The opponent's set lineup, and, when it has a hole, their best one."""
    team = week.opponent
    if team is None or week.no_odds is not None:
        return None, None
    active = sorted(dict.fromkeys(team.active))[:MAX_PLAYERS_SHOWN]
    if team.starters is None:
        notes.append(f"{team.label}'s set lineup wasn't sent: their best lineup is assumed.")
        return roster.locked_best(active, ()), None
    current, by_seat, holes = _set_lineup(roster, team, team.starters)
    improved = roster.locked_best(active, by_seat)
    if holes and roster.spread(improved).mean - roster.spread(current).mean >= MIN_POINTS:
        return current, improved
    return current, None


__all__: Sequence[str] = [
    "Advice",
    "Hole",
    "Risk",
    "Scoreboard",
    "SetPoints",
    "Survive",
    "Swap",
    "Upside",
    "advise",
    "lineup_worth",
    "set_lineup_points",
]


@dataclass(frozen=True)
class SetPoints:
    """The lineup a team has set for the week, as the Lineup tab reads it."""

    mean: float
    """Points the set lineup is expected to score."""
    filled: float
    """The same with every hole filled from the bench."""
    holes: tuple[str, ...]
    """Each empty or scoreless spot, in words (``no K set``, ``Name (Out)``)."""
    side: Side
    """The set lineup: what it has scored, and what each player has left."""
    filled_side: Side
    """The same with every hole filled from the bench."""


def set_lineup_points(week: LineupWeek) -> SetPoints:
    """What ``week.mine``'s set lineup is expected to score: the same numbers the Lineup
    tab shows for a team's set lineup, and what filling its holes would add."""
    if week.best_ball:
        week = _best_set(week)
    full = _Roster(week)
    mine = _mine(full, [])
    lineup = [*mine.locked.values(), *mine.current]
    holes = []
    fills: list[str] = []
    taken = set(lineup)
    for seat, player in mine.holes:
        slot = week.seats[seat].value
        known = None if player == EMPTY else week.players.get(player)
        holes.append(f"no {slot} set" if known is None else f"{known.name} ({_reason(known)})")
        bench = [p for p in mine.active if p not in taken and full.eligible(p, seat)]
        best = max(bench, key=lambda p: (full.points(p), p), default=None)
        if best is not None and full.points(best) > 0.0:
            fills.append(best)
            taken.add(best)
    side, filled_side = full.side(lineup), full.side([*lineup, *fills])
    return SetPoints(
        mean=side.total().mean,
        filled=filled_side.total().mean,
        holes=tuple(holes),
        side=side,
        filled_side=filled_side,
    )


def lineup_worth(week: LineupWeek, worth: Mapping[str, float]) -> float:
    """The most ``week.mine``'s players can score in a lineup, given each one's expected
    points in ``worth`` (players left out of it count for nothing)."""
    full = _Roster(week)
    # A player on reserve can be moved into the lineup before a later week.
    team = week.mine
    active = sorted(dict.fromkeys([*team.active, *team.ir]))[: 2 * MAX_PLAYERS_SHOWN]
    chosen = best_lineup(week.seats, active, full.positions, {p: worth.get(p, 0.0) for p in active})
    return float(sum(worth.get(p, 0.0) for p in chosen))
