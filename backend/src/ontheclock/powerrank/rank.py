"""The power ranking: how strong each team has been, from the points it scored.

A team's *week score* is the share of the other teams it would have beaten that week
(its all-play rate: a tie counts half). Its *rating* at week N is the average of its
week scores for weeks 1..N, each week weighted ``0.5 ** ((N - week) / half_life)`` so
that recent weeks count more. Teams are ordered by rating, then by average points, then
by team number; two teams equal on all of the first two share a rank.

Only weeks up to the one being ranked are used, so a ranking at week N is the ranking
a person could have published at the end of week N.

All-play is used instead of the real win-loss record because the schedule's luck is not
a team's strength; ``powerrank.backtest`` measures that against the record on real
seasons (docs/POWER_RANKINGS.md).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

HALF_LIFE = 6.0
"""Weeks until a week's weight halves (chosen on real seasons, docs/POWER_RANKINGS.md)."""
RECENT_WEEKS = 3
"""The "recent form" window shown beside a rank."""
_EPS = 1e-9

WeeklyPoints = Mapping[int, Mapping[int, float]]
"""Week number -> team number -> points scored that week."""


@dataclass(frozen=True)
class TeamRank:
    team: int
    rank: int
    previous_rank: int | None
    """Rank at the end of the week before; ``None`` in week one or for a new team."""
    rating: float
    """Weighted all-play rate, 0 to 1."""
    all_play_wins: float
    all_play_games: int
    average_points: float
    recent_points: float
    """Average points over the last :data:`RECENT_WEEKS` weeks played."""
    streak: int
    """Weeks in a row above (positive) or below (negative) that week's league median."""
    history: tuple[int, ...]
    """Rank after each played week up to this one (weeks the team had not played are
    left out), oldest first."""

    @property
    def movement(self) -> int:
        """Places gained since last week (negative: dropped); 0 when there is no last week."""
        return 0 if self.previous_rank is None else self.previous_rank - self.rank


@dataclass(frozen=True)
class Ranking:
    week: int
    """The last week counted."""
    teams: tuple[TeamRank, ...]
    league_recent_points: float
    league_average_points: float


def played_weeks(weekly: WeeklyPoints) -> list[int]:
    """Weeks with a real game: at least two scores and not all zero (a week not yet
    played comes back from a platform as zeros)."""
    out = []
    for week in sorted(weekly):
        scores = [v for v in weekly[week].values() if math.isfinite(v)]
        if len(scores) >= 2 and any(abs(v) > _EPS for v in scores):
            out.append(week)
    return out


def all_play_rate(week_scores: Mapping[int, float], team: int) -> float:
    """Share of the other teams ``team`` outscored that week (ties count half)."""
    mine = week_scores[team]
    others = [v for t, v in week_scores.items() if t != team]
    beaten = sum(1.0 if mine > v + _EPS else 0.5 if abs(mine - v) <= _EPS else 0.0 for v in others)
    return beaten / len(others)


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def rank_through(weekly: WeeklyPoints, week: int, half_life: float = HALF_LIFE) -> Ranking | None:
    """The ranking after ``week``; ``None`` when no week up to it was played."""
    if half_life <= 0:
        raise ValueError("half_life must be positive")
    weeks = [w for w in played_weeks(weekly) if w <= week]
    if not weeks:
        return None
    last = weeks[-1]
    clean = {w: {t: v for t, v in weekly[w].items() if math.isfinite(v)} for w in weeks}
    teams = sorted({t for w in weeks for t in clean[w]})
    rate: dict[int, dict[int, float]] = {t: {} for t in teams}
    above: dict[int, dict[int, int]] = {t: {} for t in teams}
    for w in weeks:
        scores = clean[w]
        median = _median(list(scores.values()))
        for t in scores:
            rate[t][w] = all_play_rate(scores, t)
            above[t][w] = 1 if scores[t] > median + _EPS else -1 if scores[t] < median - _EPS else 0

    def rated(upto: int) -> dict[int, tuple[float, float]]:
        """Team -> (rating, average points) through ``upto``."""
        out: dict[int, tuple[float, float]] = {}
        for t in teams:
            mine = [w for w in weeks if w <= upto and w in rate[t]]
            if not mine:
                continue
            weights = [0.5 ** ((upto - w) / half_life) for w in mine]
            rating = sum(wt * rate[t][w] for wt, w in zip(weights, mine, strict=True)) / sum(
                weights
            )
            out[t] = (rating, sum(clean[w][t] for w in mine) / len(mine))
        return out

    def order(values: dict[int, tuple[float, float]]) -> dict[int, int]:
        ranked = sorted(values, key=lambda t: (-values[t][0], -values[t][1], t))
        ranks: dict[int, int] = {}
        for i, t in enumerate(ranked):
            tied = i > 0 and (
                abs(values[t][0] - values[ranked[i - 1]][0]) <= _EPS
                and abs(values[t][1] - values[ranked[i - 1]][1]) <= _EPS
            )
            ranks[t] = ranks[ranked[i - 1]] if tied else i + 1
        return ranks

    by_week = {w: order(rated(w)) for w in weeks}
    now_values = rated(last)
    now = by_week[last]
    before = by_week[weeks[-2]] if len(weeks) > 1 else {}
    recent_weeks = weeks[-RECENT_WEEKS:]
    out: list[TeamRank] = []
    for t in sorted(now_values, key=lambda t: (now[t], -now_values[t][1], t)):
        mine = [w for w in weeks if w in rate[t]]
        recent = [clean[w][t] for w in recent_weeks if t in clean[w]]
        streak = 0
        for w in reversed(mine):
            sign = above[t][w]
            if sign == 0 or (streak != 0 and (sign > 0) != (streak > 0)):
                break
            streak += sign
        out.append(
            TeamRank(
                team=t,
                rank=now[t],
                previous_rank=before.get(t),
                rating=now_values[t][0],
                all_play_wins=sum(rate[t][w] * (len(clean[w]) - 1) for w in mine),
                all_play_games=sum(len(clean[w]) - 1 for w in mine),
                average_points=now_values[t][1],
                # No score in the last weeks (a team since emptied): its average stands.
                recent_points=sum(recent) / len(recent) if recent else now_values[t][1],
                streak=streak,
                history=tuple(by_week[w][t] for w in mine),
            )
        )
    league_recent = [v for w in recent_weeks for v in clean[w].values()]
    league_all = [v for w in weeks for v in clean[w].values()]
    return Ranking(
        week=last,
        teams=tuple(out),
        league_recent_points=sum(league_recent) / len(league_recent),
        league_average_points=sum(league_all) / len(league_all),
    )
