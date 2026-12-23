"""Whether a league's lineup needs a phone alert for one kickoff, and its words
(docs/ALERTS.md). Pure: no I/O.

The answer is the Lineup tab's own (:func:`~ontheclock.lineups.advice.advise`), so the
two can't disagree. An alert is for what locks at the kickoff:

* a starter who is out, on a bye or projects nothing, or an empty seat that a player
  locking now can fill;
* from :data:`SWAPS_FROM_MINUTES` before, when the inactive lists are out: open changes
  with the man to start or to sit playing now, worth :data:`MIN_POINTS` or more together.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from ontheclock.alerts_push.store import Told
from ontheclock.lineups.advice import Advice, Hole, Swap
from ontheclock.lineups.league import LineupWeek

FIRST_MINUTES = 80
LAST_MINUTES = 10
SWAPS_FROM_MINUTES = 45
MIN_POINTS = 1.0
MAX_ALERTS = 2
"""For one league and kickoff."""
UNCHECKED_MINUTES = 20
"""A lineup not read by this long before its kickoff is reported as not checked."""
SWAP = "swap:"
"""Prefix of the entries of :attr:`Told.out` that name a swap already sent, so the same
swap isn't pushed again for the next kickoff (a 4:05 and a 4:25 PM game, say)."""
_INJURY = {"ir": "on IR", "out": "out", "doubtful": "doubtful", "questionable": "questionable"}


def swap_key(swap: Swap) -> str:
    return f"{SWAP}{swap.start}>{swap.sit}"


def swaps_told(told: Told) -> frozenset[str]:
    """The swaps already sent for the kickoff ``told`` is for."""
    return frozenset(key for key in told.out if key.startswith(SWAP))


@dataclass(frozen=True)
class Alert:
    lines: tuple[str, ...]
    told: Told
    """What to remember once it is sent."""


class _Week:
    def __init__(self, week: LineupWeek, kickoffs: Mapping[str, datetime]) -> None:
        self.week = week
        self.kickoffs = kickoffs

    def name(self, player_id: str) -> str:
        known = self.week.players.get(player_id)
        return player_id if known is None else known.name

    def kickoff(self, player_id: str | None) -> datetime | None:
        known = None if player_id is None else self.week.players.get(player_id)
        return None if known is None or known.team is None else self.kickoffs.get(known.team)

    def trouble(self, hole: Hole) -> str:
        if hole.player is None:
            return f"Your {hole.slot.replace('_', ' ')} spot is empty."
        name = self.name(hole.player)
        status = _INJURY.get(hole.reason.strip().lower())
        if status is not None:
            return f"{name} is {status}."
        if self.kickoff(hole.player) is None:
            return f"{name} has no game this week."
        known = self.week.players.get(hole.player)
        if known is not None and known.sleeper_number and known.status == "questionable":
            return f"{name} is questionable: ESPN projects 0, Sleeper {known.sleeper_number:.1f}."
        if known is not None and known.chance == 0.0 and known.injury:
            return f"{name} can't play ({known.injury})."
        return f"{name} isn't projected to score."

    def swap(self, swap: Swap) -> str:
        start = self.name(swap.start or "")
        over = "" if swap.sit is None else f" over {self.name(swap.sit)}"
        return f"Start {start}{over} (+{swap.points:.1f})."


def alert_for(
    week: LineupWeek,
    advice: Advice,
    kickoffs: Mapping[str, datetime],
    kickoff: datetime,
    minutes: float,
    told: Told,
    sent: frozenset[str] = frozenset(),
) -> Alert | None:
    """The alert due now for ``kickoff``, ``minutes`` away, or ``None``. ``week`` is the
    one ``advice`` came from; ``kickoffs`` this week's, by team. ``sent``: swaps already
    sent for any other kickoff (:func:`swaps_told`), which are not sent again."""
    if told.count >= MAX_ALERTS or week.out:
        return None
    look = _Week(week, kickoffs)
    out: dict[str, str] = {}
    later: list[Swap] = []
    for hole in advice.holes:
        start = None if hole.fix is None else hole.fix.start
        fix_now = look.kickoff(start) == kickoff
        own = look.kickoff(hole.player)
        if own == kickoff or (own is None and fix_now):
            line = look.trouble(hole)
            if hole.fix is None or start is None:
                line += " No one on your bench can fill in."
            else:
                line += f" Start {look.name(start)} (+{hole.fix.points:.1f})."
            out[hole.player or f"empty:{hole.slot}"] = line
        elif fix_now and hole.fix is not None:
            # The starter plays later, but the man to take his place locks now.
            later.append(hole.fix)
    seen = sent | swaps_told(told)
    swaps = [
        s
        for s in (*later, *advice.changes)
        if kickoff in (look.kickoff(s.start), look.kickoff(s.sit)) and swap_key(s) not in seen
    ]
    open_ = minutes <= SWAPS_FROM_MINUTES and sum(s.points for s in swaps) >= MIN_POINTS - 1e-9
    new = set(out) - told.out
    if not new and not (open_ and told.count == 0):
        return None
    lines = [out[key] for key in out if key in new or told.count == 0]
    if open_:
        lines += [look.swap(s) for s in swaps]
    named = {swap_key(s) for s in swaps} if open_ else set()
    return Alert(tuple(lines), Told(told.count + 1, told.out | set(out) | named, True))
