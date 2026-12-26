"""A season's games as the league really scored them, for pages that show results.

:meth:`~ontheclock.waivers.stats.SeasonStats.week_points` leaves out two things a league
can pay for (:func:`~ontheclock.adapters.sleeper.projections.unpaid_points`): a point for
a defense that allowed 14 to 20, and a player's stats as a defender. It stays as it is on
purpose: the advice was measured on those points, and must not move because a page's
history is put right. :class:`ShownStats` holds the real points beside them.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields

from ontheclock.adapters.sleeper.projections import SleeperStatRow, league_table, unpaid_points
from ontheclock.domain.models import ScoringSettings
from ontheclock.waivers.stats import SeasonStats


@dataclass(frozen=True)
class ShownStats(SeasonStats):
    corrected: tuple[Mapping[str, float], ...] = ()
    """Week ``w`` is ``corrected[w - 1]``: player id -> what he really scored, only for
    those whose :meth:`week_points` differ (about one player in a hundred)."""

    def shown_points(self, week: int) -> Mapping[str, float]:
        points = self.week_points(week)
        right = self.corrected[week - 1] if 1 <= week <= len(self.corrected) else {}
        return {**points, **right} if right else points


def shown_stats(
    stats: SeasonStats, weekly: Sequence[Sequence[SleeperStatRow]], scoring: ScoringSettings
) -> ShownStats:
    """``stats`` with the real points of ``weekly``, the rows it was built from."""
    table = league_table(scoring)
    corrected = tuple(
        _corrected(stats.week_points(number), rows, table)
        for number, rows in enumerate(weekly[: stats.weeks], start=1)
    )
    held = {one.name: getattr(stats, one.name) for one in fields(SeasonStats)}
    return ShownStats(**held, corrected=corrected)


def _corrected(
    points: Mapping[str, float], rows: Sequence[SleeperStatRow], table: Mapping[str, float]
) -> dict[str, float]:
    found: dict[str, float] = {}
    seen: set[str] = set()
    for row in rows:
        # A player listed twice was scored by his first row.
        if row.player_id in seen or row.player_id not in points:
            continue
        seen.add(row.player_id)
        if (unpaid := unpaid_points(row, table)) != 0.0:
            found[row.player_id] = points[row.player_id] + unpaid
    return found
