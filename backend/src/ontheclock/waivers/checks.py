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
    timed_on_roster: int = 0
    """Claims placed by time that are on the team's roster in the week they were placed
    before."""
    fallback_on_roster: tuple[int, int] = (0, 0)
    """The same for claims with no usable time, placed with offset 0 and with offset 1."""
    by_time: int = 0
    """Claims placed by the time their run ran (the rest took the filed week plus the
    offset)."""

    def __add__(self, other: LegCheck) -> LegCheck:
        first, second = self.fallback_on_roster, other.fallback_on_roster
        return LegCheck(
            self.claims + other.claims,
            self.same_week + other.same_week,
            self.next_week + other.next_week,
            self.timed_on_roster + other.timed_on_roster,
            (first[0] + second[0], first[1] + second[1]),
            self.by_time + other.by_time,
        )

    @property
    def best_offset(self) -> int:
        return 0 if self.same_week >= self.next_week else 1

    @property
    def placed_on_roster(self) -> int:
        """Claims on the roster in the week they are placed in, a claim with no time
        placed with :attr:`best_offset`."""
        return self.timed_on_roster + self.fallback_on_roster[self.best_offset]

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
    fallback = [0, 0]
    for season in seasons:
        rosters = {(t.roster_id, w.week): set(t.players) for w in season.weeks for t in w.teams}
        for week in season.weeks:
            for move in week.transactions:
                if move.type is not TransactionType.WAIVER:
                    continue
                if move.status is not TransactionStatus.COMPLETE:
                    continue
                where = [place(int(season.season), move, offset) for offset in (0, 1)]
                timed += len(move.adds) * where[0].by_time
                for player, team in move.adds.items():
                    claims += 1
                    for offset, placed in enumerate(where):
                        if player in rosters.get((team, placed.week), ()):
                            if placed.by_time:
                                right += offset == 0
                            else:
                                fallback[offset] += 1
                    if player in rosters.get((team, move.week), ()):
                        same += 1
                    elif player in rosters.get((team, move.week + 1), ()):
                        later += 1
    return LegCheck(claims, same, later, right, (fallback[0], fallback[1]), timed)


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
