"""This week's lineup advice for one team (docs/LINEUP.md). Pure: no I/O.

Start from the lineup with the most projected points, show the chance it beats the
opponent's set lineup, lead with holes in the set lineup, and suggest a riskier (or
safer) player only when that really raises the chance. The search is bounded: at most
starters x bench single swaps.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

from ontheclock.domain.enums import Position
from ontheclock.lineups.league import EMPTY, MAX_PLAYERS_SHOWN, LineupTeam, LineupWeek
from ontheclock.lineups.odds import Spread, player_spread, total, win_chance
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.replay import best_lineup

MIN_GAIN = 0.005
"""A riskier or safer player is suggested only when it raises the win chance this much."""
MIN_POINTS = 0.05
"""A change from the set lineup worth fewer points than this is not suggested."""
CLOSE_CALLS = 4


@dataclass(frozen=True)
class Swap:
    start: str | None
    sit: str | None
    """``None``: the slot was empty."""
    points: float
    odds: float | None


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
        return max(player.this_week, 0.0)

    def spread(self, lineup: Collection[str]) -> Spread:
        return total(player_spread(self.positions.get(p), self.points(p)) for p in lineup)

    def best(self, active: Sequence[str]) -> set[str]:
        worth = {p: self.points(p) for p in active}
        return set(best_lineup(self.week.seats, active, self.positions, worth))

    def fits(self, lineup: Collection[str]) -> bool:
        """Whether every player of ``lineup`` can be seated at once."""
        ids = sorted(lineup)
        seated = best_lineup(self.week.seats, ids, self.positions, dict.fromkeys(ids, 1.0))
        return len(seated) == len(ids)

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
) -> tuple[list[str], list[tuple[str, str]]]:
    """Who the team starts, and its holes: (slot, player or ``0``) for each slot that is
    empty or holds somebody who scores nothing."""
    seats = roster.week.seats
    active = set(team.active)
    starters = list(dict.fromkeys(p for p in set_to if p != EMPTY and p in active))
    if team.in_slot_order and len(set_to) == len(seats):
        placed = [(seats[i].value, p) for i, p in enumerate(set_to)]
    else:
        placed = [(slot, p or EMPTY) for slot, p in roster.seating(starters)]
    holes = [
        (slot, p if p in active else EMPTY)
        for slot, p in placed
        if p not in active or roster.points(p) == 0.0
    ]
    return starters, holes


def _reason(player: LivePlayer | None) -> str:
    if player is None:
        return "empty"
    if player.chance == 0.0 and player.injury:
        return player.injury
    return "no game or no points projected"


class _Planner:
    """Turns the set lineup and the best one into holes and start/sit pairs."""

    def __init__(self, roster: _Roster, current: list[str], theirs: Spread | None) -> None:
        self.roster = roster
        self.current = current
        self.theirs = theirs

    def odds(self, lineup: Collection[str]) -> float | None:
        if self.theirs is None:
            return None
        return win_chance(self.roster.spread(lineup), self.theirs)

    def swap(self, lineup: Collection[str], start: str | None, sit: str | None) -> Swap:
        after = {p for p in lineup if p != sit} | ({start} if start else set())
        before, now = self.odds(lineup), self.odds(after)
        points = self.roster.spread(after).mean - self.roster.spread(lineup).mean
        return Swap(start, sit, points, None if before is None or now is None else now - before)

    def partner(self, sit: str | None, ins: Sequence[str]) -> str | None:
        """The player of ``ins`` (most points first) who best replaces ``sit``."""
        held = set(self.current) - {sit}
        position = None if sit is None else self.roster.positions.get(sit)
        legal = [p for p in ins if self.roster.fits(held | {p})]
        same = [p for p in legal if self.roster.positions.get(p) == position]
        return next(iter(same or legal or ins), None)


def _plan(
    planner: _Planner, holes: list[tuple[str, str]], best: set[str]
) -> tuple[list[Hole], list[Swap], set[str]]:
    roster = planner.roster
    ins = sorted(best - set(planner.current), key=lambda p: (-roster.points(p), p))
    lineup = set(best)
    found: list[Hole] = []
    for slot, player in holes:
        sit = None if player == EMPTY else player
        start = planner.partner(sit, ins)
        fix = None
        if start is not None:
            ins.remove(start)
            fix = planner.swap(planner.current, start, sit)
        found.append(Hole(slot, sit, _reason(roster.week.players.get(player)), fix))
    holed = {p for _, p in holes}
    outs = sorted(
        (p for p in planner.current if p not in best and p not in holed),
        key=lambda p: (roster.points(p), p),
    )
    changes: list[Swap] = []
    for sit in outs:
        start = planner.partner(sit, ins)
        if start is None:
            continue
        ins.remove(start)
        swap = planner.swap(planner.current, start, sit)
        kept = (lineup - {start}) | {sit}
        if swap.points < MIN_POINTS and roster.fits(kept):
            lineup = kept
        else:
            changes.append(swap)
    changes.sort(key=lambda s: (-s.points, s.start or ""))
    return found, changes, lineup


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
    more = roster.spread([best.start]).variance > roster.spread([best.sit]).variance
    return Upside(best, "more upside" if more else "safer")


def _close_calls(
    planner: _Planner, swaps: Sequence[tuple[str, str]], lineup: set[str], skip: Upside | None
) -> list[Swap]:
    """The swaps that cost the least (win chance, else points), one per incoming player."""
    skipped = None if skip is None else (skip.swap.start, skip.swap.sit)
    priced = [planner.swap(lineup, a, b) for a, b in swaps if (a, b) != skipped]
    priced.sort(key=lambda s: (-(s.odds if s.odds is not None else 0.0), -s.points, s.start, s.sit))
    chosen: dict[str, Swap] = {}
    for swap in priced:
        if swap.start is not None and swap.start not in chosen:
            chosen[swap.start] = swap
    return list(chosen.values())[:CLOSE_CALLS]


def advise(week: LineupWeek) -> Advice:
    roster = _Roster(week)
    notes: list[str] = []
    mine = week.mine
    active = sorted(dict.fromkeys(mine.active))[:MAX_PLAYERS_SHOWN]
    best = roster.best(active)
    if mine.starters is not None:
        current, holes = _set_lineup(roster, mine, mine.starters)
    else:
        current, holes = sorted(best), []
        notes.append(
            "Your set lineup wasn't sent, so only the best lineup is shown. "
            "Update the extension to compare them."
        )
    theirs, theirs_best = _opponent(week, roster, notes)
    planner = _Planner(roster, current, theirs)
    found, changes, lineup = _plan(planner, holes, best)
    swaps = _single_swaps(planner, lineup, active)
    upside = _upside(planner, swaps, lineup)
    return Advice(
        starters_known=mine.starters is not None,
        best=tuple(roster.seating(lineup)),
        points_set=roster.spread(current).mean,
        points_best=roster.spread(lineup).mean,
        opponent_points=None if theirs is None else theirs.mean,
        odds_set=planner.odds(current),
        odds_best=planner.odds(lineup),
        odds_if_they_fix=(
            None if theirs_best is None else win_chance(roster.spread(lineup), theirs_best)
        ),
        holes=tuple(found),
        changes=tuple(changes),
        upside=upside,
        close_calls=tuple(_close_calls(planner, swaps, lineup, upside)),
        notes=tuple(notes),
    )


def _opponent(
    week: LineupWeek, roster: _Roster, notes: list[str]
) -> tuple[Spread | None, Spread | None]:
    """The opponent's set lineup's score, and, when it has a hole, their best one's."""
    team = week.opponent
    if team is None or week.no_odds is not None:
        return None, None
    active = sorted(dict.fromkeys(team.active))[:MAX_PLAYERS_SHOWN]
    best = roster.best(active)
    if team.starters is None:
        notes.append(f"{team.label}'s set lineup wasn't sent: their best lineup is assumed.")
        return roster.spread(best), None
    current, holes = _set_lineup(roster, team, team.starters)
    spread = roster.spread(current)
    improved = roster.spread(best)
    if holes and improved.mean - spread.mean >= MIN_POINTS:
        return spread, improved
    return spread, None


__all__: Sequence[str] = ["Advice", "Hole", "Swap", "Upside", "advise"]
