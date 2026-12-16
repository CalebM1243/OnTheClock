"""News alerts for the League page: a player on the roster whose injury status costs the
lineup points, or a free player being added fast who would help it.

Free data only: the injury status in Sleeper's weekly projections (or ESPN's snapshot)
and Sleeper's trending adds. An alert says what the news is worth in **rest-of-season
points** (the best lineup the roster can field, each remaining regular-season week,
with the player as he is now against the same roster with his status cleared) and
what to do about it. The page tells *new* news from old by comparing with what this
browser saw last time; the server keeps nothing per person.

What it can't see: depth-chart and role changes (Sleeper's projections carry no depth
chart), so those show only as a fast-rising add count.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

from ontheclock.waivers.helper import Helper
from ontheclock.waivers.live import LiveKnowledge, LiveMove, LivePlayer, Trend
from ontheclock.waivers.replay import SeatView, best_lineup

LAST_REGULAR_WEEK = 17
ALERTS_SHOWN = 8
"""Most alerts shown: the biggest by points at stake."""


class AlertKind(StrEnum):
    INJURY = "injury"
    RISING = "rising"


class AlertAction(StrEnum):
    SIT = "sit"
    """Ruled out (or out for a long time): bench him."""
    REPLACE = "replace"
    """Ruled out, and a free agent would raise the lineup: claim him."""
    WATCH = "watch"
    """Might play: check the inactives before kickoff."""
    CLAIM = "claim"
    """A free player rising fast who clears the helper's floor for a claim."""


@dataclass(frozen=True)
class LiveAlert:
    kind: AlertKind
    player: LivePlayer
    in_lineup: bool
    """Injury: he'd be in this week's best lineup if healthy (a starter lost); rising:
    always ``False``."""
    points_at_stake: float
    """Rest-of-season points the news costs (injury) or adds (rising); at least 0."""
    action: AlertAction
    replacement: LiveMove | None = None
    adds: int | None = None
    """Adds across Sleeper in the last day (rising only)."""


def injury_alerts(
    *,
    view: SeatView,
    players: Mapping[str, LivePlayer],
    moves: Sequence[LiveMove],
    helper: Helper,
) -> list[LiveAlert]:
    """One alert for each rostered player whose status keeps him from a full week."""
    weeks = max(1, LAST_REGULAR_WEEK + 1 - view.week)
    season = replace(
        helper, horizon=weeks, discount=1.0
    )  # rest of season, every week counting alike
    wide = replace(view, remaining=tuple(range(view.week, view.week + weeks)))
    base = season.roster_value(wide, view.roster)
    out: list[LiveAlert] = []
    for pid in sorted(view.roster):
        player = players.get(pid)
        if player is None or player.chance >= 1.0:
            continue
        cleared = _cleared(players, pid)
        healthy_view = replace(wide, knowledge=LiveKnowledge(view.week, cleared))
        stake = max(0.0, season.roster_value(healthy_view, view.roster) - base)
        out.append(_injury(player, _would_start(view, cleared, pid), stake, moves))
    return out


def _would_start(view: SeatView, cleared: Mapping[str, LivePlayer], pid: str) -> bool:
    worth = {p: LiveKnowledge(view.week, cleared).expected(p, view.week) for p in view.roster}
    return pid in best_lineup(view.seats, sorted(view.roster), view.positions, worth)


def _cleared(players: Mapping[str, LivePlayer], pid: str) -> dict[str, LivePlayer]:
    """The players with ``pid`` as if he were healthy: his projection undone for the
    chance of playing (Sleeper's weekly number already weighs a doubt)."""
    p = players[pid]
    this_week = p.this_week / p.chance if p.chance > 0 else max(p.this_week, p.per_game)
    return {**players, pid: replace(p, injury=None, this_week=this_week)}


def _injury(
    player: LivePlayer, in_lineup: bool, stake: float, moves: Sequence[LiveMove]
) -> LiveAlert:
    if player.chance > 0.0:
        return LiveAlert(AlertKind.INJURY, player, in_lineup, stake, AlertAction.WATCH)
    # A move for the same position is the fix; the helper has already ranked them.
    fix = next((m for m in moves if m.add.position == player.position), None)
    if in_lineup and fix is not None:
        return LiveAlert(AlertKind.INJURY, player, True, stake, AlertAction.REPLACE, fix)
    return LiveAlert(AlertKind.INJURY, player, in_lineup, stake, AlertAction.SIT)


def rising_alerts(trends: Sequence[Trend]) -> list[LiveAlert]:
    """A free player added fast across Sleeper who is worth a claim to this roster."""
    return [
        LiveAlert(
            AlertKind.RISING,
            t.player,
            False,
            max(0.0, t.gain),
            AlertAction.CLAIM,
            adds=t.adds,
        )
        for t in trends
        if t.worth_claim
    ]


def ranked(alerts: Sequence[LiveAlert]) -> tuple[LiveAlert, ...]:
    """The biggest ``ALERTS_SHOWN`` by points at stake (lineup players first on a tie)."""
    order = sorted(alerts, key=lambda a: (-a.points_at_stake, not a.in_lineup, a.player.player_id))
    return tuple(order[:ALERTS_SHOWN])
