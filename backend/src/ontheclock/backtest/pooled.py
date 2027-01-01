"""Pool snake replays of several seasons into the rows a published draft number needs.

One ``backtest run`` replays one season. A strategy's draft is judged over seasons, so
this reads the reports of several (``--out``) and gives, for one strategy against
another (default ``advice-planned`` against ``advice``; the published numbers compare
with the real manager: ``--versus actual``):

* titles and playoffs: the mean share of schedules in which the seat won the title, or
  made the playoffs, with **equal weight for a season** (a season with more drafts
  counts no more);
* first and top-three places by the season's points, the same way;
* titles again **without the most helpful player** (a stress test, not a number to
  publish). In each season, for every player either side drafted, the mean title gain
  over the seats left once every seat that either side drafted him in is dropped; the
  player who leaves the lowest gain comes out, among players who leave at least half
  the seats (a late pick or a kicker on most teams can't be chosen that way). Both
  sides of a seat are checked, so the comparison isn't tilted by keeping seats where
  only the other side had him. The player is chosen after seeing the result, which
  always works against the strategy; the rule is fixed here.

Every row has a 95% range for the gain (points) and for the gain as a share of the
other side ("69% more"): whole drafts are resampled within each season and the seasons
keep equal weight. Only seats that replayed both strategies count; seats with no
head-to-head numbers (no weekly stats) have no titles or playoffs and are left out of
those rows.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from ontheclock.backtest.run import ADVICE, ADVICE_PLANNED, BacktestReport, SeatResult

DRAWS = 4_000
"""Bootstrap draws behind each row's 95% range."""


@dataclass(frozen=True)
class Row:
    """One measure for the two strategies, pooled over seasons."""

    name: str
    strategy: float
    versus: float
    seasons: int
    gain_low: float
    gain_high: float
    rel_low: float | None
    rel_high: float | None
    seats: dict[str, int] = field(default_factory=dict)
    """Season -> seats behind the row."""

    @property
    def gain(self) -> float:
        return self.strategy - self.versus

    @property
    def rel(self) -> float | None:
        """The gain as a share of the other side's number (0.69: 69% more)."""
        return self.strategy / self.versus - 1 if self.versus else None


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


def _pair(seat: SeatResult, strategy: str, versus: str, measure: str) -> tuple[float, float] | None:
    if measure in ("titles", "playoffs"):
        table = getattr(seat, measure)
        if strategy in table and versus in table:
            return table[strategy], table[versus]
        return None
    limit = 1 if measure == "first" else 3
    return float(seat.rank[strategy] <= limit), float(seat.rank[versus] <= limit)


def _units(
    seats: Sequence[SeatResult], strategy: str, versus: str, measure: str
) -> list[tuple[float, float, int]]:
    """Per draft: (sum of the strategy's numbers, sum of the other's, seats)."""
    by_draft: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
    for seat in seats:
        one = _pair(seat, strategy, versus, measure)
        if one is not None:
            total = by_draft[seat.draft]
            total[0] += one[0]
            total[1] += one[1]
            total[2] += 1
    return [(a, b, int(n)) for a, b, n in by_draft.values()]


def _row(
    name: str, per_season: dict[str, list[tuple[float, float, int]]], rng: np.random.Generator
) -> Row | None:
    arrays = {k: np.array(v, float) for k, v in per_season.items() if v}
    if not arrays:
        return None

    def level(draws: dict[str, np.ndarray]) -> tuple[float, float]:
        shares = [
            (x[:, 0].sum() / x[:, 2].sum(), x[:, 1].sum() / x[:, 2].sum()) for x in draws.values()
        ]
        mine, other = np.mean(shares, axis=0)
        return float(mine), float(other)

    mine, other = level(arrays)
    gains: list[float] = []
    rels: list[float] = []
    for _ in range(DRAWS):
        a, b = level({k: x[rng.integers(0, len(x), len(x))] for k, x in arrays.items()})
        gains.append(a - b)
        if b > 0:
            rels.append(a / b - 1)
    g_low, g_high = np.percentile(gains, [2.5, 97.5])
    r_low = r_high = None
    if len(rels) == DRAWS and other > 0:
        r_low, r_high = (float(v) for v in np.percentile(rels, [2.5, 97.5]))
    return Row(
        name,
        mine,
        other,
        len(arrays),
        float(g_low),
        float(g_high),
        r_low,
        r_high,
        {k: int(x[:, 2].sum()) for k, x in arrays.items()},
    )


def most_helpful(seats: Sequence[SeatResult], strategy: str, versus: str) -> str | None:
    """The player whose removal (with every seat either side drafted him in) leaves the
    lowest mean title gain of ``strategy`` over ``versus``, among players who leave at
    least half the seats; ``None`` when no seat has rosters or nobody qualifies."""
    gains: dict[str, float] = {}
    for seat in seats:
        if strategy in seat.titles and versus in seat.titles:
            gains[seat.draft + f":{seat.seat}"] = seat.titles[strategy] - seat.titles[versus]
    total, count = sum(gains.values()), len(gains)
    if not count:
        return None
    sums: dict[str, float] = defaultdict(float)
    counts: dict[str, int] = defaultdict(int)
    for seat in seats:
        key = seat.draft + f":{seat.seat}"
        if key not in gains:
            continue
        held = set(seat.roster.get(strategy, ())) | set(seat.roster.get(versus, ()))
        for player in held:
            sums[player] += gains[key]
            counts[player] += 1
    best: tuple[float, str] | None = None
    for player, n in counts.items():
        left = count - n
        if left <= 0 or left * 2 < count:
            continue
        mean = (total - sums[player]) / left
        if best is None or (mean, player) < best:
            best = (mean, player)
    return None if best is None else best[1]


def _without(seat: SeatResult, strategy: str, versus: str, player: str) -> bool:
    return player not in seat.roster.get(strategy, ()) and player not in seat.roster.get(versus, ())


def pool(
    reports: Sequence[BacktestReport],
    strategy: str = ADVICE_PLANNED,
    versus: str = ADVICE,
    *,
    seed: int = 1,
) -> Pooled:
    """The pooled rows of ``strategy`` against ``versus`` over ``reports`` (one per
    season; two reports of one season are refused, and so are reports replayed under
    different room rules)."""
    if len({report.room for report in reports}) > 1:
        raise ValueError("the reports were replayed under different room rules")
    seasons: dict[str, list[SeatResult]] = {}
    for report in reports:
        if report.season in seasons:
            raise ValueError(f"two reports for season {report.season}")
        seats = _both(report, strategy, versus)
        if seats:
            seasons[report.season] = seats
    if not seasons:
        raise ValueError(f"no report replayed both {strategy} and {versus}")
    rng = np.random.default_rng(seed)
    removed = {
        season: player
        for season, seats in seasons.items()
        if (player := most_helpful(seats, strategy, versus)) is not None
    }

    def measured(
        measure: str, *, without: bool = False
    ) -> dict[str, list[tuple[float, float, int]]]:
        out: dict[str, list[tuple[float, float, int]]] = {}
        for season, seats in seasons.items():
            if without:
                if season not in removed:
                    continue
                seats = [s for s in seats if _without(s, strategy, versus, removed[season])]
            out[season] = _units(seats, strategy, versus, measure)
        return out

    wanted = (
        _row("titles", measured("titles"), rng),
        _row("playoffs", measured("playoffs"), rng),
        _row("first place by points", measured("first"), rng),
        _row("top three by points", measured("top3"), rng),
        _row("titles without the most helpful player", measured("titles", without=True), rng),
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
        " (equal weight a season; 95% range from resampling whole drafts):"
    ]
    for row in result.rows:
        rel = row.rel
        text = (
            f"  {row.name:<40} {row.strategy * 100:6.2f}% v {row.versus * 100:6.2f}%"
            f"  gain {row.gain * 100:+.2f} pts"
            f" [{row.gain_low * 100:+.2f}, {row.gain_high * 100:+.2f}]"
        )
        if rel is not None and row.rel_low is not None and row.rel_high is not None:
            text += f"  {rel:+.1%} [{row.rel_low:+.1%}, {row.rel_high:+.1%}]"
        seats = ", ".join(f"{season} {n}" for season, n in row.seats.items())
        lines.append(f"{text}\n      seats: {seats}")
    if result.removed:
        lines.append(
            "  most helpful player taken out: "
            + ", ".join(f"{season} {player}" for season, player in result.removed.items())
        )
    return "\n".join(lines)
