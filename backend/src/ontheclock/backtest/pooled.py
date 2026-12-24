"""Pool snake replays of several seasons into the rows a published draft number needs.

One ``backtest run`` replays one season. A strategy's draft is judged over seasons, so
this reads the reports of several (``--out``) and gives, for one strategy against
another (default ``advice-planned`` against ``advice``):

* titles and playoffs: the mean share of schedules in which the seat won the title, or
  made the playoffs, with **equal weight for a season** (a season with more drafts
  counts no more);
* first and top-three places by the season's points, the same way;
* titles again **without the most helpful player**: in each season, the one player
  whose teams carry the most of the title gain is taken out, every seat that drafted
  him with the strategy leaves both sides, and the rest is pooled. If the gain is one
  breakout player's, it goes.

Only seats that replayed both strategies count. Seats with no head-to-head numbers
(no weekly stats) have no titles or playoffs and are left out of those rows.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from ontheclock.backtest.run import ADVICE, ADVICE_PLANNED, BacktestReport, SeatResult


@dataclass(frozen=True)
class Row:
    """One measure for the two strategies, pooled over seasons."""

    name: str
    strategy: float
    versus: float
    seasons: int

    @property
    def gain(self) -> float:
        return self.strategy - self.versus


@dataclass(frozen=True)
class Pooled:
    strategy: str
    versus: str
    seasons: tuple[str, ...]
    rows: tuple[Row, ...]
    removed: dict[str, str]
    """Season -> the player the "without" row took out (platform id)."""


def _both(report: BacktestReport, strategy: str, versus: str) -> list[SeatResult]:
    return [r for r in report.seats if strategy in r.points and versus in r.points]


def _mean(values: Sequence[float]) -> float:
    return float(np.mean(values))


def _pool(
    seasons: dict[str, list[SeatResult]],
    name: str,
    strategy: str,
    versus: str,
    measure: str,
    *,
    removed: dict[str, str] | None = None,
) -> Row | None:
    """Mean over seasons of (the strategy's mean, the other's mean) of ``measure``."""
    mine: list[float] = []
    other: list[float] = []
    used: list[str] = []
    for season, seats in seasons.items():
        if removed is not None and season in removed:
            gone = removed[season]
            seats = [s for s in seats if gone not in s.roster.get(strategy, ())]
        a, b = _values(seats, strategy, versus, measure)
        if not a:
            continue
        mine.append(_mean(a))
        other.append(_mean(b))
        used.append(season)
    if not mine:
        return None
    return Row(name, _mean(mine), _mean(other), len(used))


def _values(
    seats: Sequence[SeatResult], strategy: str, versus: str, measure: str
) -> tuple[list[float], list[float]]:
    a: list[float] = []
    b: list[float] = []
    for seat in seats:
        if measure in ("titles", "playoffs"):
            table = getattr(seat, measure)
            if strategy in table and versus in table:
                a.append(table[strategy])
                b.append(table[versus])
        else:
            limit = 1 if measure == "first" else 3
            a.append(float(seat.rank[strategy] <= limit))
            b.append(float(seat.rank[versus] <= limit))
    return a, b


def most_helpful(seats: Sequence[SeatResult], strategy: str, versus: str) -> str | None:
    """The player whose teams (drafted by ``strategy``) hold the most of its title gain
    over ``versus``; ``None`` when no seat gains or none has a roster."""
    by_player: dict[str, float] = defaultdict(float)
    for seat in seats:
        if strategy not in seat.titles or versus not in seat.titles:
            continue
        gain = seat.titles[strategy] - seat.titles[versus]
        for player in set(seat.roster.get(strategy, ())):
            by_player[player] += gain
    if not by_player:
        return None
    best = max(by_player.items(), key=lambda item: (item[1], item[0]))
    return best[0] if best[1] > 0 else None


def pool(
    reports: Sequence[BacktestReport], strategy: str = ADVICE_PLANNED, versus: str = ADVICE
) -> Pooled:
    """The pooled rows of ``strategy`` against ``versus`` over ``reports`` (one per
    season; two reports of one season are refused)."""
    seasons: dict[str, list[SeatResult]] = {}
    for report in reports:
        if report.season in seasons:
            raise ValueError(f"two reports for season {report.season}")
        seats = _both(report, strategy, versus)
        if seats:
            seasons[report.season] = seats
    if not seasons:
        raise ValueError(f"no report replayed both {strategy} and {versus}")
    removed = {
        season: player
        for season, seats in seasons.items()
        if (player := most_helpful(seats, strategy, versus)) is not None
    }
    wanted = (
        _pool(seasons, "titles", strategy, versus, "titles"),
        _pool(seasons, "playoffs", strategy, versus, "playoffs"),
        _pool(seasons, "first place by points", strategy, versus, "first"),
        _pool(seasons, "top three by points", strategy, versus, "top3"),
        _pool(
            seasons,
            "titles without the most helpful player",
            strategy,
            versus,
            "titles",
            removed=removed,
        ),
    )
    return Pooled(
        strategy,
        versus,
        tuple(seasons),
        tuple(row for row in wanted if row is not None),
        removed,
    )


def format_pooled(result: Pooled) -> str:
    lines = [
        f"{result.strategy} vs {result.versus}, seasons {', '.join(result.seasons)}"
        " (equal weight a season):"
    ]
    for row in result.rows:
        lines.append(
            f"  {row.name:<40} {row.strategy * 100:6.2f}%  {row.versus * 100:6.2f}%"
            f"  gain {row.gain * 100:+.2f} pts  ({row.seasons} seasons)"
        )
    if result.removed:
        lines.append(
            "  most helpful player taken out: "
            + ", ".join(f"{season} {player}" for season, player in result.removed.items())
        )
    return "\n".join(lines)
