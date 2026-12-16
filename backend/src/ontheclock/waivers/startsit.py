"""Weekly start/sit advice: the best lineup a roster can field this week, what to change
in the lineup already set, and how close each call is.

Everything is judged by one number per player: his expected points this week
(:meth:`~ontheclock.waivers.live.LiveKnowledge.expected`: Sleeper's or ESPN's own
projection in the league's scoring, with a player ruled out counted as nothing). The
same lineup search as the waiver helper and the backtest picks the starters, so flex
and superflex seats are filled by whoever is best across positions.

**Changes.** When the lineup already set is no more than :data:`TIE_POINTS` worse than
the best one it is kept: a swap worth a few hundredths of a point is noise, and
advising it would be churn. Otherwise the players to start and sit are listed.

A change adding less than :data:`CONFIDENT_GAIN` is still shown, but as a small one:
on past seasons, following such changes lost points to managers' own lineups.

**Close calls.** For each starter, the points the lineup loses if he sits (the whole
lineup is searched again without him, so a flex shuffle is counted) and who would
start instead. A margin under :data:`CLOSE_POINTS` is a close call: projections are
a few points wrong in a single week, so those are coin flips and the page says so.

Read-only: nothing here, or on the page, ever sets a lineup. Kickoff times are not in
the data, so a player whose game is over is not told apart from one still to play.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers.replay import EMPTY_SLOT, best_lineup

TIE_POINTS = 0.05
"""A best lineup this much better than the set one is not worth a change."""
CONFIDENT_GAIN = 8.0
"""A change of lineup worth at least this much is advised plainly; below it the page
says the gain is small. Tuned on the start/sit backtest's tune leagues (docs/WAIVERS.md):
following the advice only past 8 points was the best floor tried (0 to 12), and even
then it beat real managers' own lineups by too little to be sure."""
CLOSE_POINTS = 2.0
"""A start worth less than this over the next man is a close call."""
MAX_ROSTER = 80


@dataclass(frozen=True)
class Call:
    """One starter and what sitting him would cost."""

    player: str
    margin: float
    """Points the lineup loses without him (never below 0)."""
    instead: str | None
    """Who comes into the lineup if he sits (after a flex shuffle, not always into his
    own seat); ``None`` when nobody can (the seat goes empty)."""

    @property
    def close(self) -> bool:
        return self.margin < CLOSE_POINTS


@dataclass(frozen=True)
class StartSit:
    starters: tuple[str, ...]
    """The advised lineup, best first. The set lineup itself when it is as good."""
    total: float
    set_lineup: tuple[str, ...] | None
    """Who is starting now (empty seats and players off the roster left out), or
    ``None`` when the platform didn't say."""
    set_total: float | None
    start: tuple[str, ...]
    """Players to move into the lineup (empty when no set lineup is known)."""
    sit: tuple[str, ...]
    """Players to take out."""
    calls: tuple[Call, ...]
    """Every starter, closest call first."""

    @property
    def gain(self) -> float:
        return 0.0 if self.set_total is None else max(0.0, self.total - self.set_total)

    @property
    def confident(self) -> bool:
        """Whether the changes add enough to follow without a second look."""
        return self.gain >= CONFIDENT_GAIN


def start_sit(
    seats: Sequence[RosterSlot],
    roster: Collection[str],
    positions: Mapping[str, Position],
    worth: Mapping[str, float],
    set_lineup: Sequence[str] | None = None,
    keep_within: float = TIE_POINTS,
) -> StartSit:
    """``worth``: each player's expected points this week; ``set_lineup``: the player
    ids in the lineup now (``"0"`` for an empty seat), or ``None`` if not known."""
    if len(roster) > MAX_ROSTER:
        raise ValueError(f"at most {MAX_ROSTER} players")
    players = sorted(roster)
    best = best_lineup(seats, players, positions, worth)
    best_total = _points(best, worth)
    held = _held(set_lineup, players)
    set_total = None if held is None else _points(held, worth)
    chosen = best
    if (
        held is not None
        and set_total is not None
        and best_total - set_total <= keep_within
        and _seatable(seats, held, positions)
    ):
        chosen = held
    total = _points(chosen, worth)
    ordered = tuple(sorted(chosen, key=lambda p: (-worth.get(p, 0.0), p)))
    start: tuple[str, ...] = ()
    sit: tuple[str, ...] = ()
    if held is not None:
        start = tuple(sorted(set(chosen) - set(held), key=lambda p: (-worth.get(p, 0.0), p)))
        sit = tuple(sorted(set(held) - set(chosen), key=lambda p: (worth.get(p, 0.0), p)))
    calls = tuple(
        sorted(
            (_call(seats, players, positions, worth, chosen, total, p) for p in chosen),
            key=lambda c: (c.margin, c.player),
        )
    )
    return StartSit(
        ordered, total, None if held is None else tuple(held), set_total, start, sit, calls
    )


def _held(set_lineup: Sequence[str] | None, roster: Sequence[str]) -> list[str] | None:
    if set_lineup is None:
        return None
    on_roster = set(roster)
    return [p for p in dict.fromkeys(set_lineup) if p != EMPTY_SLOT and p in on_roster]


def _points(players: Collection[str], worth: Mapping[str, float]) -> float:
    return sum(max(worth.get(p, 0.0), 0.0) for p in players)


def _seatable(
    seats: Sequence[RosterSlot], players: Sequence[str], positions: Mapping[str, Position]
) -> bool:
    """Whether every one of ``players`` can start together in ``seats`` (the lineup
    set is a legal one: nobody on IR or of a position with no seat)."""
    return len(best_lineup(seats, players, positions, dict.fromkeys(players, 1.0))) == len(players)


def _call(
    seats: Sequence[RosterSlot],
    roster: Sequence[str],
    positions: Mapping[str, Position],
    worth: Mapping[str, float],
    chosen: Sequence[str],
    total: float,
    player: str,
) -> Call:
    rest = [p for p in roster if p != player]
    without = best_lineup(seats, rest, positions, worth)
    instead = sorted(set(without) - set(chosen), key=lambda p: (-worth.get(p, 0.0), p))
    margin = max(0.0, total - _points(without, worth))
    return Call(player, margin, instead[0] if instead else None)
