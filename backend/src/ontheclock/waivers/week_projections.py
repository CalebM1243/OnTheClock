"""Sleeper's own projection for each week, as the live pages use it for the week being
played (``--week-projections``).

Sleeper's saved weekly projections hold no results: copies taken before kickoff match
what it serves later. They do know the inactives, so they are what was known at kickoff,
not on Wednesday. Lineups and the look before Sunday read them as they are. A claim
takes our own estimate instead for a player who reads 0 although his team plays and the
week's injury report did not rule him out, so it is not told Sunday's news early. Late
role news can still be in the number.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.backtest.scoring import week_points
from ontheclock.domain.models import ScoringSettings
from ontheclock.waivers.reports import SeasonReports

WEAK_SEASONS = {
    "2021": "Sleeper's 2021 weekly numbers are worse than other years' in weeks 8 to 15, "
    "and 6% of that season's inactive players still have one"
}
"""Seasons whose numbers are worse, with what to say about them."""
RULED_OUT = "Out"


@dataclass(frozen=True)
class ThisWeek:
    """One season's weekly projections in one league's scoring."""

    points: tuple[Mapping[str, float], ...]
    """Week ``w`` is ``points[w - 1]``: player id -> projected points."""
    ruled_out: tuple[frozenset[str], ...]
    """Week ``w`` is ``ruled_out[w - 1]``: players that week's injury report ruled out."""
    replaced: set[tuple[str, int]] = field(default_factory=set, compare=False)
    """``(player, week)`` where a claim took our own estimate instead of a 0. Shared by
    every scoring table of a run, to say how often it happened."""

    def number(self, player_id: str, week: int) -> float:
        """His projection for ``week``: 0 when the file doesn't list him."""
        if not 1 <= week <= len(self.points):
            raise ValueError(f"no weekly projections for week {week}")
        return self.points[week - 1].get(player_id, 0.0)

    def is_out(self, player_id: str, week: int) -> bool:
        return 1 <= week <= len(self.ruled_out) and player_id in self.ruled_out[week - 1]

    @classmethod
    def build(
        cls,
        weekly: Sequence[Sequence[SleeperStatRow]],
        scoring: ScoringSettings,
        reports: SeasonReports,
        replaced: set[tuple[str, int]] | None = None,
    ) -> ThisWeek:
        """``weekly``: week 1's projection rows first."""
        return cls(
            tuple(week_points(rows, ppr=0.0, scoring=scoring) for rows in weekly),
            tuple(
                frozenset(p for p, report in week.items() if report.status == RULED_OUT)
                for week in reports.reports
            ),
            set() if replaced is None else replaced,
        )


def describe(replaced: set[tuple[str, int]]) -> str:
    """What a run says about the numbers it read."""
    players = len({player for player, _ in replaced})
    return (
        "week projections: claims took our own estimate for "
        f"{len(replaced)} player-weeks ({players} players) reading 0 whose team played and "
        "who were not ruled out. Late role news can still be in Sleeper's number."
    )
