"""Checks of the crawled data the replay relies on, printed with every backtest.

* :func:`leg_offset_check`: which week's games a waiver run comes before. Sleeper files
  each transaction under a week (``leg``); if a claim won under week ``L`` shows on the
  team's roster in week ``L``'s lineup data, the run came before week ``L``'s games
  (offset 0); if only from week ``L + 1``, the offset is 1.
  Claims with a time are placed by it instead (:mod:`ontheclock.waivers.claim_week`); the
  offset is only for claims with none, and the check reports how many were which way.
* :func:`scoring_check`: how often the replay's points (from the weekly stats in the
  league's scoring table) match the platform's own points for the same player and week.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from ontheclock.inseason.seasons import LeagueSeason, TransactionStatus, TransactionType
from ontheclock.waivers.claim_week import place
from ontheclock.waivers.stats import SeasonStats

SCORING_TOLERANCE = 0.05


@dataclass(frozen=True)
class LegCheck:
    claims: int
    same_week: int
    next_week: int
    placed_on_roster: int = 0
    """Claims on the team's roster in the week their run was placed before."""
    by_time: int = 0
    """Claims placed by the time their run ran (the rest took the filed week plus the
    offset)."""

    @property
    def best_offset(self) -> int:
        return 0 if self.same_week >= self.next_week else 1

    def summary(self) -> str:
        if not self.claims:
            return "waiver runs: no won claims to check"
        return (
            f"waiver runs: of {self.claims} won claims, {self.same_week / self.claims:.0%} "
            f"are on the roster the week they are filed under, {self.next_week / self.claims:.0%}"
            f" only the week after; {self.placed_on_roster / self.claims:.0%} are on it the week"
            f" they are placed in (offset {self.best_offset} used for a claim with no time;"
            f" {self.by_time} of {self.claims} claims placed by time, {self.claims - self.by_time}"
            " by that offset)"
        )


def leg_offset_check(seasons: Iterable[LeagueSeason]) -> LegCheck:
    claims = same = later = timed = right = 0
    for season in seasons:
        rosters = {(t.roster_id, w.week): set(t.players) for w in season.weeks for t in w.teams}
        for week in season.weeks:
            for move in week.transactions:
                if move.type is not TransactionType.WAIVER:
                    continue
                if move.status is not TransactionStatus.COMPLETE:
                    continue
                where = place(int(season.season), move, 0)
                timed += len(move.adds) * where.by_time
                for player, team in move.adds.items():
                    claims += 1
                    right += player in rosters.get((team, where.week), ())
                    if player in rosters.get((team, move.week), ()):
                        same += 1
                    elif player in rosters.get((team, move.week + 1), ()):
                        later += 1
    return LegCheck(claims, same, later, right, timed)


@dataclass(frozen=True)
class ScoringCheck:
    compared: int
    matched: int

    def __add__(self, other: ScoringCheck) -> ScoringCheck:
        return ScoringCheck(self.compared + other.compared, self.matched + other.matched)

    def summary(self) -> str:
        if not self.compared:
            return "scoring: nothing to compare"
        return (
            f"scoring: replay points match the platform's for {self.matched / self.compared:.1%}"
            f" of {self.compared} player-weeks (within {SCORING_TOLERANCE})"
        )


def scoring_check(season: LeagueSeason, stats: SeasonStats) -> ScoringCheck:
    compared = matched = 0
    for week in season.weeks:
        ours = stats.week_points(week.week)
        for team in week.teams:
            for player, theirs in team.player_points.items():
                if player in ours:
                    compared += 1
                    matched += abs(ours[player] - theirs) <= SCORING_TOLERANCE
    return ScoringCheck(compared, matched)
