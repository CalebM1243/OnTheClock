"""Which real managers are the competitive ones: followed every week and prepared.

Read from what a manager **did**, never from how the season went (no wins, points,
standings or playoffs: picking winners would bias the comparison). Only the weeks up to
:data:`WEEKS` count, before most teams are knocked out and stop caring.

* **Dead starts**: starting slots left empty, or filled by a player known before
  kickoff not to play (no game that week, on a reserve list, or listed Out or Doubtful
  on the week's injury report).
* **Move weeks**: weeks with a waiver claim (won or lost), a free agent add or a drop.
* **Early kicker or defence**: one drafted before the last few rounds.

The cuts were written down before any result was split by them. ("strictest" asked for
20 adds over a whole season at first: 13 is the same rate over 11 weeks.)
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import LeagueSeason, TransactionStatus, TransactionType
from ontheclock.waivers.reports import SeasonReports, Status

WEEKS = 11


@dataclass(frozen=True)
class Cut:
    name: str
    dead_starts: int
    """At most this many."""
    move_weeks: int
    """At least this many of :data:`WEEKS` (scaled down when fewer weeks count)."""
    late_rounds: int | None = None
    """No kicker or defence before the last this many rounds (``None``: no rule)."""
    adds: int = 0
    """Completed adds over the weeks counted, at least."""


LOOSER = Cut("looser", 2, 7, 5)
COMPETITIVE = Cut("competitive", 0, 9, 4)
STRICTER = Cut("strictest", 0, 10, 4, 13)
CUTS = (COMPETITIVE, LOOSER, STRICTER)


def behaviour(
    season: LeagueSeason,
    seat: int,
    reports: SeasonReports,
    positions: Mapping[str, Position],
    regular_weeks: int,
) -> dict[str, Any]:
    """The signals for one team."""
    last = min(WEEKS, regular_weeks)
    dead = 0
    moved: set[int] = set()
    for week in season.weeks:
        if week.week > last:
            continue
        for team in week.teams:
            if team.roster_id == seat:
                dead += sum(_dead(p, week.week, reports) for p in team.starters)
        for move in week.transactions:
            if move.type is not TransactionType.TRADE and seat in move.roster_ids:
                moved.add(week.week)
    early: int | None = None
    if season.draft is not None:
        rounds = season.draft.rounds
        from_end = [
            rounds - p.round + 1
            for p in season.draft.picks
            if p.roster_id == seat and positions.get(p.player_id) in (Position.K, Position.DEF)
        ]
        early = max(from_end, default=0)
    return {
        "dead_starts": dead,
        "move_weeks": len(moved),
        "weeks": last,
        "first_kdef_from_end": early,
        "adds": adds_by_team(season, last).get(seat, 0),
    }


def _dead(player: str, week: int, reports: SeasonReports) -> bool:
    if player == "0":
        return True
    if reports.on_bye(player, week, week) or reports.roster(player, week) is Status.RESERVE:
        return True
    listed = reports.report(player, week)
    return listed is not None and listed.status in ("Out", "Doubtful")


def adds_by_team(season: LeagueSeason, last: int) -> dict[int, int]:
    """Players each team added (claims won and free agents) through week ``last``."""
    out: dict[int, int] = {}
    for week in season.weeks:
        if week.week > last:
            continue
        for move in week.transactions:
            if move.status is TransactionStatus.COMPLETE and move.type is not TransactionType.TRADE:
                for team in move.adds.values():
                    out[team] = out.get(team, 0) + 1
    return out


def is_in(signals: Mapping[str, Any], cut: Cut) -> bool:
    if signals["dead_starts"] > cut.dead_starts:
        return False
    if signals["move_weeks"] < cut.move_weeks * signals["weeks"] // WEEKS:
        return False
    if signals["adds"] < cut.adds:
        return False
    early = signals["first_kdef_from_end"]
    return cut.late_rounds is None or (early is not None and early <= cut.late_rounds)
