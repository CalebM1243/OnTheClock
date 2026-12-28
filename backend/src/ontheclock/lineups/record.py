"""What the lineup advice told a person to do in one week of one league (issue #2142).

The answer worked out last before a swap's earlier kickoff counts. So a swap a later answer
drops is forgotten (it was withdrawn), unless the person has made it, and a swap whose
earlier game has started stays as it was. Every swap still standing is kept, made or not.
Nothing here says how the players then did: that is read when the week is final.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from ontheclock.lineups.advice import Advice, Swap
from ontheclock.lineups.league import LineupWeek

MAX_SWAPS = 30
"""Most swaps kept for one week of one league."""


@dataclass(frozen=True)
class Man:
    player_id: str
    name: str
    position: str | None
    team: str | None


@dataclass(frozen=True)
class Advised:
    start: Man
    sit: Man | None
    """``None``: the slot was empty."""
    points: float
    """The difference the advice expected."""
    out: bool
    """It replaces a starter who can't play (or fills an empty slot), not a close call."""
    closes: datetime | None
    """The earlier of the two kickoffs; ``None`` when neither has one."""

    @property
    def key(self) -> tuple[str, str]:
        return (self.start.player_id, "" if self.sit is None else self.sit.player_id)

    def made(self, starters: tuple[str, ...]) -> bool:
        sat = self.sit is None or self.sit.player_id not in starters
        return self.start.player_id in starters and sat


@dataclass(frozen=True)
class KeptWeek:
    team_id: str
    starters: tuple[str, ...]
    """The lineup as last seen: after the games, the final one."""
    swaps: tuple[Advised, ...] = ()
    scored: Mapping[str, float] = field(default_factory=dict)
    """What the players in ``swaps`` had scored when last seen (ESPN can't be asked later)."""
    seen: datetime | None = None


def _ids(advice_swap: Swap) -> tuple[str, str | None] | None:
    return None if advice_swap.start is None else (advice_swap.start, advice_swap.sit)


def advised(
    week: LineupWeek, advice: Advice, kickoffs: Mapping[str, datetime], now: datetime
) -> tuple[Advised, ...]:
    """The swaps ``advice`` tells the manager to make that can still be made at ``now``:
    the hole fixes and the listed changes. ``kickoffs``: every game of the week, by team."""
    fixed = [(hole.fix, True) for hole in advice.holes if hole.fix is not None]
    found: list[Advised] = []
    for swap, out in [*fixed, *((change, False) for change in advice.changes)]:
        ids = _ids(swap)
        if ids is None:
            continue
        men = [_man(week, player_id) for player_id in ids if player_id is not None]
        if any(_locked(week, man, kickoffs, now) for man in men):
            continue
        times = [t for man in men if (t := kickoffs.get(man.team or "")) is not None]
        found.append(
            Advised(
                start=men[0],
                sit=men[1] if len(men) > 1 else None,
                points=round(swap.points, 1),
                out=out,
                closes=min(times, default=None),
            )
        )
    return tuple(found)


def _man(week: LineupWeek, player_id: str) -> Man:
    known = week.players.get(player_id)
    if known is None:
        return Man(player_id, player_id, None, None)
    position = None if known.position is None else known.position.value
    return Man(player_id, known.name, position, known.team)


def _locked(week: LineupWeek, man: Man, kickoffs: Mapping[str, datetime], now: datetime) -> bool:
    kickoff = kickoffs.get(man.team or "")
    begun = kickoff is not None and kickoff <= now
    started = week.live is not None and man.player_id in week.live.started
    return begun or started or man.player_id in week.locked


def seen_week(
    kept: KeptWeek | None,
    week: LineupWeek,
    swaps: tuple[Advised, ...],
    kickoffs: Mapping[str, datetime],
    now: datetime,
) -> KeptWeek | None:
    """``kept`` brought up to what the answer of ``now`` says. ``None``: nothing to keep,
    as for a week first looked at after all its games had started."""
    starters = week.mine.starters
    if starters is None:
        return kept
    if kept is not None and kept.team_id != week.mine.team_id:
        kept = None  # another team of this league: not the same person's record
    if kept is None and not any(kickoff > now for kickoff in kickoffs.values()):
        return None
    merged = _merged(() if kept is None else kept.swaps, swaps, starters, now)
    named = {man.player_id for swap in merged for man in (swap.start, swap.sit) if man is not None}
    scored = {} if kept is None else dict(kept.scored)
    scored.update(week.scored or {})
    return KeptWeek(
        team_id=week.mine.team_id,
        starters=starters,
        swaps=merged,
        scored={player_id: scored[player_id] for player_id in named if player_id in scored},
        seen=now,
    )


def _merged(
    old: tuple[Advised, ...],
    new: tuple[Advised, ...],
    starters: tuple[str, ...],
    now: datetime,
) -> tuple[Advised, ...]:
    fresh = {swap.key: swap for swap in new}
    benched = {swap.sit.player_id for swap in new if swap.sit is not None}
    brought_back = {swap.start.player_id for swap in new}
    keep: dict[tuple[str, str], Advised] = {}
    for swap in old:
        if swap.closes is not None and swap.closes <= now:
            keep[swap.key] = swap
        elif swap.key in fresh:
            keep[swap.key] = fresh[swap.key]
        elif swap.made(starters) and not (
            swap.start.player_id in benched
            or (swap.sit is not None and swap.sit.player_id in brought_back)
        ):
            keep[swap.key] = swap
    for key, swap in fresh.items():
        keep.setdefault(key, swap)
    return tuple(keep.values())[:MAX_SWAPS]
