"""Does the power ranking at week N predict the rest of the regular season better than
the record alone? Run on real past seasons (``python -m ontheclock.powerrank.backtest``).

For every season and every week N with at least three weeks left, three rankings made
from weeks 1..N only are compared with what happened in weeks N+1..R (R: the last
regular-season week) as the Spearman correlation between the ranking and each team's
real wins (its real opponents, from the matchups) in those weeks:

* ``record``: real wins through N, ties in wins broken by points scored;
* ``points``: total points through N;
* ``rank``: :func:`ontheclock.powerrank.rank.rank_through`.

Each season counts once (the mean over its weeks), so a 14-team league does not weigh
more than a 10-team one; the interval is a bootstrap over seasons.
"""

from __future__ import annotations

import math
import random
import statistics
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from ontheclock.inseason.seasons import LeagueSeason, read_seasons
from ontheclock.powerrank.rank import HALF_LIFE, WeeklyPoints, rank_through

MIN_LEFT = 3
DEFAULT_LAST_REGULAR_WEEK = 14


def weekly_points(season: LeagueSeason, upto: int) -> dict[int, dict[int, float]]:
    return {
        w.week: {t.roster_id: t.points for t in w.teams if t.points is not None}
        for w in season.weeks
        if w.week <= upto
    }


def last_regular_week(season: LeagueSeason) -> int:
    start = season.settings.get("playoff_week_start")
    return int(start) - 1 if start else DEFAULT_LAST_REGULAR_WEEK


def real_wins(season: LeagueSeason, first: int, last: int) -> dict[int, float]:
    """Wins (ties half) against real opponents over ``first``..``last``."""
    wins: dict[int, float] = defaultdict(float)
    for week in season.weeks:
        if not first <= week.week <= last:
            continue
        games: dict[int, list[tuple[int, float]]] = defaultdict(list)
        for t in week.teams:
            if t.matchup_id is not None and t.points is not None:
                games[t.matchup_id].append((t.roster_id, t.points))
        for pair in games.values():
            if len(pair) != 2:
                continue
            (a, pa), (b, pb) = pair
            wins[a] += 1.0 if pa > pb else 0.5 if pa == pb else 0.0
            wins[b] += 1.0 if pb > pa else 0.5 if pa == pb else 0.0
    return dict(wins)


def _ranks(values: Mapping[int, float]) -> dict[int, float]:
    """Average ranks (1 = largest), ties share the mean."""
    ordered = sorted(values, key=lambda k: -values[k])
    out: dict[int, float] = {}
    i = 0
    while i < len(ordered):
        j = i
        while j + 1 < len(ordered) and math.isclose(values[ordered[j + 1]], values[ordered[i]]):
            j += 1
        for k in ordered[i : j + 1]:
            out[k] = (i + j) / 2 + 1
        i = j + 1
    return out


def spearman(a: Mapping[int, float], b: Mapping[int, float]) -> float | None:
    keys = sorted(set(a) & set(b))
    if len(keys) < 3:
        return None
    ra, rb = _ranks({k: a[k] for k in keys}), _ranks({k: b[k] for k in keys})
    ma, mb = statistics.fmean(ra.values()), statistics.fmean(rb.values())
    num = sum((ra[k] - ma) * (rb[k] - mb) for k in keys)
    den = math.sqrt(sum((ra[k] - ma) ** 2 for k in keys) * sum((rb[k] - mb) ** 2 for k in keys))
    return None if den == 0 else num / den


@dataclass(frozen=True)
class SeasonScore:
    record: float
    points: float
    rank: float
    weeks: int


def score_season(season: LeagueSeason, half_life: float = HALF_LIFE) -> SeasonScore | None:
    last = last_regular_week(season)
    weekly: WeeklyPoints = weekly_points(season, last)
    scores: dict[str, list[float]] = {"record": [], "points": [], "rank": []}
    for week in range(2, last - MIN_LEFT + 1):
        future = real_wins(season, week + 1, last)
        ranking = rank_through(weekly, week, half_life)
        if ranking is None or len(future) < 3:
            continue
        past = real_wins(season, 1, week)
        total = {
            t: sum(w.get(t, 0.0) for w in [weekly.get(x, {}) for x in range(1, week + 1)])
            for t in past
        }
        record = {t: past[t] * 1e6 + total.get(t, 0.0) for t in past}
        rank = {t.team: -float(t.rank) for t in ranking.teams}
        got = (spearman(record, future), spearman(total, future), spearman(rank, future))
        if None in got:
            continue
        for name, value in zip(scores, got, strict=True):
            scores[name].append(value)  # type: ignore[arg-type]
    if not scores["rank"]:
        return None
    mean = {n: statistics.fmean(v) for n, v in scores.items()}
    return SeasonScore(mean["record"], mean["points"], mean["rank"], len(scores["rank"]))


def bootstrap(values: Sequence[float], seed: int = 1, draws: int = 2000) -> tuple[float, float]:
    rng = random.Random(seed)  # noqa: S311 - a bootstrap, not a secret
    means = sorted(statistics.fmean(rng.choices(values, k=len(values))) for _ in range(draws))
    return means[int(0.025 * draws)], means[int(0.975 * draws) - 1]


def run(seasons: Sequence[LeagueSeason], half_life: float = HALF_LIFE) -> list[SeasonScore]:
    return [s for season in seasons if (s := score_season(season, half_life)) is not None]


def report(scores: Sequence[SeasonScore]) -> str:
    lines = [f"{len(scores)} seasons"]
    for name in ("record", "points", "rank"):
        lines.append(
            f"  {name:7s} mean Spearman with rest-of-season wins: "
            f"{statistics.fmean(getattr(s, name) for s in scores):.4f}"
        )
    for other in ("record", "points"):
        diffs = [s.rank - getattr(s, other) for s in scores]
        lo, hi = bootstrap(diffs)
        lines.append(f"  rank minus {other}: {statistics.fmean(diffs):+.4f} [{lo:+.4f}, {hi:+.4f}]")
    return "\n".join(lines)


def main(argv: Sequence[str]) -> int:
    if not argv:
        print("usage: python -m ontheclock.powerrank.backtest SEASONS.jsonl.gz [half_life ...]")
        return 2
    path = Path(argv[0])
    seasons = list(read_seasons(path))
    for half_life in [float(x) for x in argv[1:]] or [HALF_LIFE]:
        print(f"half_life={half_life}")
        print(report(run(seasons, half_life)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
