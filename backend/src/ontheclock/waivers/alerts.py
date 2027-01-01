"""News alerts for the League page: a player on the roster whose injury status costs the
lineup points, or a free player being added fast who would help it.

Free data only: the injury status in Sleeper's weekly projections (or ESPN's snapshot)
and Sleeper's trending adds. An alert says what the news is worth in **rest-of-season
points** (the best lineup the roster can field, each remaining regular-season week,
with the player as he is now against the same roster with his status cleared) and
what to do about it. The page tells *new* news from old by comparing with what this
browser saw last time; the server keeps nothing per person.

The regular season ends where the league says (Sleeper's ``playoff_week_start``
less one; ESPN's regular-season length when the extension sends it), else after week
14 (both platforms' default). In the playoffs only this week counts.

What it can't see: depth-chart and role changes (Sleeper's projections carry no depth
chart), so those show only as a fast-rising add count.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import cast

from ontheclock.waivers.helper import Helper
from ontheclock.waivers.live import LiveMove, LiveOutlook, LivePlayer, Trend
from ontheclock.waivers.replay import SeatView, best_lineup

DEFAULT_LAST_REGULAR_WEEK = 14
"""Sleeper's default ``playoff_week_start`` is 15; ESPN's default regular season is 14
weeks too."""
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
    PLAYED = "played"
    """His game this week has started: only the weeks after it count, and there is
    nothing to bench or check."""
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
    """Points over ``weeks`` the news costs (injury) or adds (rising); at least 0."""
    action: AlertAction
    weeks: int = 1
    """How many weeks the stake counts: this week through the league's last
    regular-season week (this week alone in the playoffs), for both kinds, so the two
    rank on one scale."""
    replacement: LiveMove | None = None
    adds: int | None = None
    """Adds across Sleeper in the last day (rising only)."""
    over_limit: int | None = None
    """Rising: the league's limit at his position, when claiming him would go over it."""
    in_set_lineup: bool | None = None
    """Injury: whether he is in the lineup the person has set (ESPN's slots, Sleeper's
    starters); ``None`` when that isn't known."""
    started: bool = False
    """Injury: his game this week has started."""


def injury_alerts(
    *,
    view: SeatView,
    players: Mapping[str, LivePlayer],
    moves: Sequence[LiveMove],
    helper: Helper,
    last_week: int = DEFAULT_LAST_REGULAR_WEEK,
    started: frozenset[str] = frozenset(),
    set_lineup: frozenset[str] | None = None,
) -> list[LiveAlert]:
    """One alert for each rostered player whose status keeps him from a full week.
    ``last_week``: the league's last regular-season week. ``started``: whose game this
    week has started (no alert when only this week counts, else only for the weeks
    after); ``set_lineup``: who the person has in the lineup (``None``: not known)."""
    season, wide, weeks = _season(view, helper, last_week)
    base = season.roster_value(wide, view.roster)
    out: list[LiveAlert] = []
    for pid in sorted(view.roster):
        player = players.get(pid)
        if player is None or player.chance >= 1.0:
            continue
        played = pid in started
        if played and weeks == 1:
            continue
        outlook = cast(LiveOutlook, view.knowledge)
        cleared = _cleared(players, pid, outlook.per_game(pid, view.week), view.week)
        healthy = outlook.healthy(cleared, pid)
        healthy_view = replace(wide, knowledge=healthy)
        stake = max(0.0, season.roster_value(healthy_view, view.roster) - base)
        if played and stake < 0.05:
            continue
        in_set = None if set_lineup is None else pid in set_lineup
        alert = _injury(player, _would_start(view, healthy, pid), stake, moves, weeks)
        if played:
            alert = replace(alert, action=AlertAction.PLAYED, replacement=None, started=True)
        out.append(replace(alert, in_set_lineup=in_set))
    return out


def _season(view: SeatView, helper: Helper, last_week: int) -> tuple[Helper, SeatView, int]:
    """The helper and view for the stake: every week left counting alike."""
    weeks = stake_weeks(view.week, last_week)
    season = replace(helper, horizon=weeks, discount=1.0)
    return season, replace(view, remaining=tuple(range(view.week, view.week + weeks))), weeks


def stake_weeks(week: int, last_week: int) -> int:
    """Weeks from ``week`` through ``last_week``; 1 once past it (a playoff week)."""
    return max(1, last_week + 1 - week)


def _would_start(view: SeatView, healthy: LiveOutlook, pid: str) -> bool:
    if pid in view.locked:
        return True
    worth = {p: healthy.expected(p, view.week) for p in view.roster}
    able = sorted(view.roster - set(view.locked))
    return pid in best_lineup(view.open_seats(), able, view.positions, worth)


def _cleared(
    players: Mapping[str, LivePlayer], pid: str, per_game: float, week: int | None = None
) -> dict[str, LivePlayer]:
    """The players with ``pid`` as if he were healthy. A Questionable player's number
    from either platform is a healthy one (``unmarked``) and stays; one that isn't (the
    stand-in's) is undone for the chance of playing. One who can't play (chance 0: ruled
    out, or Doubtful) is worth the larger of this week's number and ``per_game``, and so
    is one a platform has at 0 (ESPN does for some Questionable players, issue #810)."""
    p = players[pid]
    if week is not None and p.bye_week == week:
        # No game this week: healthy, he still scores nothing.
        return {**players, pid: replace(p, injury=None, this_week=0.0, share=1.0, plays=1.0)}
    if p.chance == 0.0 or not p.this_week:
        this_week = max(p.this_week, per_game)
    else:
        this_week = p.this_week if p.unmarked else p.this_week / p.chance
    return {**players, pid: replace(p, injury=None, this_week=this_week, share=1.0, plays=1.0)}


def _injury(
    player: LivePlayer, in_lineup: bool, stake: float, moves: Sequence[LiveMove], weeks: int
) -> LiveAlert:
    if player.chance > 0.0:
        return LiveAlert(AlertKind.INJURY, player, in_lineup, stake, AlertAction.WATCH, weeks)
    alert = LiveAlert(AlertKind.INJURY, player, in_lineup, stake, AlertAction.SIT, weeks)
    return _with_fix(alert, moves)


def _with_fix(alert: LiveAlert, moves: Sequence[LiveMove]) -> LiveAlert:
    """The alert of a player who is ruled out, with what ``moves`` do about it: a move for
    the same position is the fix; they are ranked already."""
    fix = next((m for m in moves if m.add.position == alert.player.position), None)
    if alert.in_lineup and fix is not None:
        return replace(alert, action=AlertAction.REPLACE, replacement=fix)
    return replace(alert, action=AlertAction.SIT, replacement=None)


def following(alerts: Sequence[LiveAlert], moves: Sequence[LiveMove]) -> tuple[LiveAlert, ...]:
    """``alerts`` on a page that shows other ``moves`` than those they were made with (a
    guillotine league's bids), so that both name the same pickup and the same way to make
    room."""
    ruled_out = (AlertAction.SIT, AlertAction.REPLACE)
    return tuple(_with_fix(a, moves) if a.action in ruled_out else a for a in alerts)


def rising_alerts(
    *,
    view: SeatView,
    trends: Sequence[Trend],
    helper: Helper,
    last_week: int = DEFAULT_LAST_REGULAR_WEEK,
) -> list[LiveAlert]:
    """A free player added fast across Sleeper whose move clears the helper's claim
    floor. His stake is what adding him (with the best drop) brings over the same weeks
    as an injury's, so the two rank on one scale."""
    if not view.roster:  # a team with no players yet (before its draft) has nothing to claim for
        return []
    season, wide, weeks = _season(view, helper, last_week)
    out = []
    for t in trends:
        if not t.worth_claim:
            continue
        gain, _ = season.add_value(wide, t.player.player_id)
        out.append(
            LiveAlert(
                AlertKind.RISING,
                t.player,
                False,
                max(0.0, gain),
                AlertAction.CLAIM,
                weeks,
                adds=t.adds,
                over_limit=t.over_limit,
            )
        )
    return out


def ranked(alerts: Sequence[LiveAlert]) -> tuple[LiveAlert, ...]:
    """The biggest ``ALERTS_SHOWN`` by points at stake (lineup players first on a tie)."""
    order = sorted(alerts, key=lambda a: (-a.points_at_stake, not a.in_lineup, a.player.player_id))
    return tuple(order[:ALERTS_SHOWN])
