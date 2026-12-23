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
from dataclasses import dataclass, field

from ontheclock.domain.enums import Position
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


CORE_POSITIONS = (Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF)
"""The positions the in-season test's scoring check judges (docs/IN_SEASON_TEST_2026.md)."""
IDP_POSITIONS = (Position.DL, Position.LB, Position.DB)
POSITION_FLOOR = 0.90
"""A core position under this share is named in the report."""


@dataclass(frozen=True)
class ScoringCheck:
    compared: int
    matched: int
    """Every position together (what ``sleeper`` commands print)."""
    by_position: dict[str, tuple[int, int]] = field(default_factory=dict)
    """Position -> (compared, matched), when the check was made with positions."""
    idp_leagues: int = 0
    """Leagues with an individual defensive player in the comparison."""

    def __add__(self, other: ScoringCheck) -> ScoringCheck:
        merged = dict(self.by_position)
        for name, (compared, matched) in other.by_position.items():
            before = merged.get(name, (0, 0))
            merged[name] = (before[0] + compared, before[1] + matched)
        return ScoringCheck(
            self.compared + other.compared,
            self.matched + other.matched,
            merged,
            self.idp_leagues + other.idp_leagues,
        )

    def core(self) -> tuple[int, int]:
        """(compared, matched) over QB, RB, WR, TE, K and DEF only: what the verdict
        counts. Without positions (an older caller), everything."""
        if not self.by_position:
            return self.compared, self.matched
        found = [self.by_position.get(p.value, (0, 0)) for p in CORE_POSITIONS]
        return sum(c for c, _ in found), sum(m for _, m in found)

    def core_share(self) -> float:
        compared, matched = self.core()
        return matched / compared if compared else 0.0

    def idp(self) -> tuple[int, int]:
        found = [self.by_position.get(p.value, (0, 0)) for p in IDP_POSITIONS]
        return sum(c for c, _ in found), sum(m for _, m in found)

    def summary(self) -> str:
        if not self.compared:
            return "scoring: nothing to compare"
        return (
            f"scoring: replay points match the platform's for {self.matched / self.compared:.1%}"
            f" of {self.compared} player-weeks (within {SCORING_TOLERANCE})"
        )

    def verdict_lines(self) -> list[str]:
        """The core positions' share (the verdict's), each position apart, and the
        individual defensive players outside it."""
        compared, matched = self.core()
        if not compared:
            return ["scoring: nothing to compare"]
        names = ", ".join(p.value for p in CORE_POSITIONS)
        lines = [
            f"scoring: replay points match the platform's for {matched / compared:.1%} of "
            f"{compared} player-weeks of {names} (within {SCORING_TOLERANCE})"
        ]
        for position in CORE_POSITIONS:
            seen, hit = self.by_position.get(position.value, (0, 0))
            if not seen:
                continue
            line = f"  {position.value}: {hit / seen:.1%} of {seen} player-weeks"
            if hit / seen < POSITION_FLOOR:
                line += " -- under 90%: explain in #247 before the seal is opened"
            lines.append(line)
        seen, hit = self.idp()
        if seen:
            lines.append(
                f"  individual defensive players (outside the verdict): {hit / seen:.1%} of "
                f"{seen} player-weeks in {self.idp_leagues} leagues"
            )
        return lines


def scoring_check(season: LeagueSeason, stats: SeasonStats) -> ScoringCheck:
    compared = matched = 0
    by_position: dict[str, list[int]] = {}
    for week in season.weeks:
        ours = stats.week_points(week.week)
        for team in week.teams:
            for player, theirs in team.player_points.items():
                if player in ours:
                    hit = abs(ours[player] - theirs) <= SCORING_TOLERANCE
                    compared += 1
                    matched += hit
                    position = stats.positions.get(player)
                    if position is not None:
                        count = by_position.setdefault(position.value, [0, 0])
                        count[0] += 1
                        count[1] += hit
    found = {name: (c, m) for name, (c, m) in by_position.items()}
    idp = any(found.get(p.value, (0, 0))[0] for p in IDP_POSITIONS)
    return ScoringCheck(compared, matched, found, int(idp))
