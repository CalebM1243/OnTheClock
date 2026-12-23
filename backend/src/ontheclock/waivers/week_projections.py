"""Sleeper's own projection for each week, as the live pages use it for the week being
played (``--week-projections``).

Sleeper's saved weekly projections hold no results: copies taken before kickoff match
what it serves later. But each is the number as it stood at kickoff: it knows the
inactives and the injury news of the days before. So lineups read it as it is, and claims
(Wednesday and the second look) do not read it at all: they take our own estimate. The
live page shows a midweek number, which we have no copy of and which knows more than our
estimate, so the truth lies between that and ``--claims-read-kickoff``, which lets claims
read the kickoff number (too kind: a backup's number already shows Friday's news).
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
    claims_read: bool = False
    """Claims read the kickoff number too (the upper bound, see the module's note)."""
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
        *,
        claims_read: bool = False,
    ) -> ThisWeek:
        """``weekly``: week 1's projection rows first."""
        return cls(
            tuple(week_points(rows, ppr=0.0, scoring=scoring) for rows in weekly),
            tuple(
                frozenset(p for p, report in week.items() if report.status == RULED_OUT)
                for week in reports.reports
            ),
            claims_read,
            set() if replaced is None else replaced,
        )


def describe(replaced: set[tuple[str, int]], *, claims_read: bool) -> str:
    """What a run says about the numbers it read."""
    if not claims_read:
        return (
            "week projections: lineups read Sleeper's kickoff number; claims took our own "
            "estimate. The live page's midweek number knows more, so this is the low side."
        )
    players = len({player for player, _ in replaced})
    return (
        "week projections: claims read Sleeper's KICKOFF number, which knows later news "
        "(too kind to us). They took our own estimate for "
        f"{len(replaced)} player-weeks ({players} players) reading 0 whose team played and "
        "who were not ruled out."
    )
