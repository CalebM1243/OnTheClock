"""Injured reserve slots: who may sit in one, and what happens when he may not any more.
Shared by the live page (:mod:`ontheclock.waivers.live`, ``service``) and the backtest
(:mod:`ontheclock.waivers.replay`)."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.waivers.reports import SeasonReports, Status

if TYPE_CHECKING:
    from ontheclock.waivers.replay import SeatView

IR_ALWAYS = frozenset({"ir", "pup"})
"""Sleeper statuses (lower case) every league lets sit in an IR slot."""
IR_BY_SETTING: Mapping[str, str] = {
    "out": "reserve_allow_out",
    "doubtful": "reserve_allow_doubtful",
    "sus": "reserve_allow_sus",
    "na": "reserve_allow_na",
    "cov": "reserve_allow_cov",
    "dnr": "reserve_allow_dnr",
}
"""The other statuses, each allowed by the league setting named."""
NEVER_IR = frozenset({"", "questionable"})


def ir_allowed(status: str | None, settings: Mapping[str, float]) -> bool | None:
    """Whether a player with this Sleeper injury status may sit in the league's IR
    slots; ``None`` for a status we don't know, or one whose setting the league doesn't
    send (nothing is said about him)."""
    key = (status or "").strip().lower()
    if key in IR_ALWAYS:
        return True
    if key in IR_BY_SETTING:
        allow = settings.get(IR_BY_SETTING[key])
        return None if allow is None else allow == 1
    return False if key in NEVER_IR else None


def reserve_spots(season: LeagueSeason) -> int:
    """The league's IR slots. Sleeper counts them in the settings, not among the roster
    positions."""
    listed = season.roster_positions.count("IR")
    return max(listed, int(season.settings.get("reserve_slots", 0)))


def official_status(reports: SeasonReports, player_id: str, week: int) -> str:
    """His status in week ``week``'s roster and injury report, as the Sleeper word
    :func:`ir_allowed` reads. A team on its bye files no report, so the week before
    stands. nflverse lists suspended players with the reserve ones or not at all."""
    while week > 1 and reports.on_bye(player_id, week, week):
        week -= 1
    status = reports.roster(player_id, week)
    if status is Status.RESERVE:
        return "ir"
    report = reports.report(player_id, week)
    return report.status.lower() if status is Status.ON and report is not None else ""


def may_reserve(
    reports: SeasonReports, player_id: str, week: int, settings: Mapping[str, float]
) -> bool:
    """Whether week ``week``'s official status lets him sit in an IR slot (``week`` 0:
    nothing is known yet, so no)."""
    if week < 1:
        return False
    return ir_allowed(official_status(reports, player_id, week), settings) is True


@dataclass(frozen=True)
class Activation:
    """One player leaving IR, and what makes room for him on a full roster."""

    player: str
    drop: str | None = None
    to_ir: str | None = None
    no_room: bool = False


def activate(
    view: SeatView,
    returning: Sequence[str],
    stash: Sequence[str],
    open_ir: int,
    sits: Callable[[str], bool],
    cheapest_drop: Callable[[SeatView, set[str]], str | None],
) -> tuple[SeatView, tuple[Activation, ...]]:
    """The view once every player who must leave IR has, and what that takes. Each
    one frees his slot. Room on a full roster comes from moving someone to IR if
    anyone may go, else from the drop that costs least. The returned view's ``stash``
    is who may still go to the slots left open. ``sits``: whether a player can't
    score this week (nobody in IR does, so only those are moved there)."""
    roster = set(view.roster)
    free_slots = max(0, open_ir)
    order = sorted(p for p in stash if p not in view.locked and sits(p))
    back: set[str] = set()
    out = []
    for pid in sorted(returning):
        free_slots += 1
        drop = to_ir = None
        full = len(roster) >= view.roster_cap
        if full:
            to_ir = next((p for p in order if p in roster), None)
            if to_ir is None:
                # Never one just told to come out; it may be the player himself.
                drop = cheapest_drop(view, (roster - back) | {pid})
        back.add(pid)
        roster.add(pid)
        if to_ir is not None:
            # In IR he is like the others there: the team's, but out of the lineup.
            roster.discard(to_ir)
            free_slots -= 1
        if drop is not None:
            roster.discard(drop)
        out.append(Activation(pid, drop, to_ir, full and drop is None and to_ir is None))
    waiting = tuple(p for p in order if p in roster)[:free_slots]
    return replace(view, roster=frozenset(roster), stash=waiting), tuple(out)
