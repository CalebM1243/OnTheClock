"""What really happened in a season: the answer key a backtest scores against.

The only module that reads the projected season's own results. Nothing here is passed to
a projector; the harness uses it after the projections are made.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from ontheclock.projection.asof import PlayerWeek, SeasonStore

SCORINGS = ("ppr", "half", "std")


@dataclass(frozen=True)
class SeasonLine:
    player_id: str
    season: int
    position: str
    team: str
    games: int
    """Regular-season games with a stat line (a game with no recorded stat is missed)."""
    ppr: float
    std: float

    @property
    def half(self) -> float:
        return (self.ppr + self.std) / 2

    def points(self, scoring: str) -> float:
        if scoring == "ppr":
            return self.ppr
        if scoring == "std":
            return self.std
        if scoring == "half":
            return self.half
        raise ValueError(f"unknown scoring {scoring!r}; use one of {SCORINGS}")


def season_lines(
    weeks: tuple[PlayerWeek, ...] | list[PlayerWeek],
) -> dict[tuple[str, int], SeasonLine]:
    """One line per (player, season): games played and points in each scoring."""
    games: defaultdict[tuple[str, int], int] = defaultdict(int)
    ppr: defaultdict[tuple[str, int], float] = defaultdict(float)
    std: defaultdict[tuple[str, int], float] = defaultdict(float)
    last: dict[tuple[str, int], PlayerWeek] = {}
    for w in weeks:
        key = (w.player_id, w.season)
        games[key] += 1
        ppr[key] += w.stats.get("fantasy_points_ppr", 0.0)
        std[key] += w.stats.get("fantasy_points", 0.0)
        if key not in last or w.week > last[key].week:
            last[key] = w
    return {
        key: SeasonLine(key[0], key[1], w.position, w.team, games[key], ppr[key], std[key])
        for key, w in last.items()
    }


def actuals(store: SeasonStore, season: int) -> dict[str, SeasonLine]:
    """The real season lines for ``season``, keyed by player id. Harness use only."""
    lines = season_lines(store.weeks(season))
    return {pid: line for (pid, _), line in lines.items()}
