"""How good the in-season estimates are: ``ontheclock backtest projections``.

For every deciding week ``n`` of a season and every player who matters then (each
position's top by preseason projection or by points so far), each estimate predicts
the weeks ``n`` to ``n + ahead - 1`` his team plays, reading only games before ``n``
(:class:`~ontheclock.waivers.knowledge.Knowledge` in ``results`` news). Scored
against what happened:

* ``per_game``: squared error of points per game, on the games he played;
* ``chance``: Brier score of the chance to play;
* ``expected``: squared error of expected points (chance times points per game; a
  missed game scores 0), the number trades, start/sit and waivers rank by;
* ``rest``: squared error of his average over the coming weeks (``ahead`` of them,
  at least :data:`REST_MIN_WEEKS` with a game), the rest-of-season view trades use.

Each estimate is compared to the first by a paired bootstrap over players (a player's
errors stay together, since they are correlated across weeks).
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ontheclock.domain.enums import Position
from ontheclock.waivers.knowledge import Estimate, Knowledge, News
from ontheclock.waivers.stats import SeasonStats

TOP: Mapping[Position, int] = {Position.QB: 36, Position.RB: 90, Position.WR: 110, Position.TE: 40}
"""Players per position who count at a deciding week: about the rostered ones."""
REST_MIN_WEEKS = 4
BOOTSTRAP = 400
METRICS = ("per_game", "chance", "expected", "rest")


@dataclass(frozen=True)
class Case:
    player_id: str
    now: int
    week: int
    played: bool
    points: float


@dataclass(frozen=True)
class Difference:
    mean: float
    low: float
    high: float


@dataclass(frozen=True)
class EstimateScore:
    estimate: str
    errors: Mapping[str, float]
    versus_first: Mapping[str, Difference]


@dataclass(frozen=True)
class ProjectionReport:
    cases: int
    players: int
    scores: Sequence[EstimateScore]

    def to_json(self) -> dict[str, object]:
        return {
            "cases": self.cases,
            "players": self.players,
            "estimates": [
                {
                    "estimate": s.estimate,
                    "errors": dict(s.errors),
                    "versusFirst": {
                        k: {"mean": d.mean, "low": d.low, "high": d.high}
                        for k, d in s.versus_first.items()
                    },
                }
                for s in self.scores
            ],
        }


def players_at(stats: SeasonStats, now: int) -> set[str]:
    """Each position's :data:`TOP` by preseason projection, and by points before
    ``now``."""
    chosen: set[str] = set()
    for position, count in TOP.items():
        pre = sorted(
            (v, p) for p, v in stats.preseason.items() if stats.positions.get(p) is position
        )
        chosen.update(p for _, p in pre[-count:])
        totals: dict[str, float] = {}
        for week in range(1, now):
            for p, pts in stats.week_points(week).items():
                if stats.positions.get(p) is position:
                    totals[p] = totals.get(p, 0.0) + pts
        chosen.update(p for _, p in sorted((v, p) for p, v in totals.items())[-count:])
    return chosen


def cases(stats: SeasonStats, last_week: int, ahead: int) -> list[Case]:
    """Every (player, deciding week, week ahead) whose team plays that week, as the
    deciding week knows his team."""
    out: list[Case] = []
    last = min(last_week, stats.weeks)
    for now in range(2, last + 1):
        for player in sorted(players_at(stats, now)):
            team = stats.team_before(player, now)
            if team is None:
                continue
            for week in range(now, min(now + ahead, last + 1)):
                if team not in stats.teams_playing[week - 1]:
                    continue
                pts = stats.week_points(week).get(player)
                out.append(Case(player, now, week, pts is not None, pts or 0.0))
    return out


def _predict(knowledge: Knowledge, case: Case) -> tuple[float, float, float]:
    """Points per game, chance to play, expected points."""
    later = case.week > case.now
    per_game = knowledge.per_game(case.player_id, case.now, later=later)
    if later:
        chance = knowledge._chance_later(case.player_id, case.week, case.now)
        expected = knowledge.outlook(case.player_id, case.week, case.now)
    else:
        chance = knowledge.plays(case.player_id, case.now)
        expected = knowledge.expected(case.player_id, case.now)
    return per_game, chance, expected


def _errors(knowledge: Knowledge, all_cases: Sequence[Case]) -> dict[str, dict[str, list[float]]]:
    """Per metric, per player, the squared errors (summed per player later)."""
    out: dict[str, dict[str, list[float]]] = {m: {} for m in METRICS}
    rest: dict[tuple[str, int], list[tuple[float, float]]] = {}
    for case in all_cases:
        per_game, chance, expected = _predict(knowledge, case)
        if case.played:
            out["per_game"].setdefault(case.player_id, []).append((per_game - case.points) ** 2)
        out["chance"].setdefault(case.player_id, []).append((chance - case.played) ** 2)
        out["expected"].setdefault(case.player_id, []).append((expected - case.points) ** 2)
        rest.setdefault((case.player_id, case.now), []).append((expected, case.points))
    for (player, _), pairs in rest.items():
        if len(pairs) >= REST_MIN_WEEKS:
            guess = sum(e for e, _ in pairs) / len(pairs)
            real = sum(r for _, r in pairs) / len(pairs)
            out["rest"].setdefault(player, []).append((guess - real) ** 2)
    return out


def _mean(errors: Mapping[str, list[float]]) -> float:
    count = sum(len(v) for v in errors.values())
    return sum(sum(v) for v in errors.values()) / count if count else 0.0


def _paired(
    first: Mapping[str, list[float]], other: Mapping[str, list[float]], seed: int
) -> Difference:
    """Other minus first, mean error per case, with a 95% bootstrap over players."""
    players = sorted(first)
    if not players:
        return Difference(0.0, 0.0, 0.0)
    diffs = [(sum(other[p]) - sum(first[p]), len(first[p])) for p in players]
    total = sum(n for _, n in diffs)
    mean = sum(d for d, _ in diffs) / total if total else 0.0
    rng = random.Random(seed)  # noqa: S311 - a bootstrap, not security
    draws = []
    for _ in range(BOOTSTRAP):
        sample = [diffs[rng.randrange(len(diffs))] for _ in diffs]
        count = sum(n for _, n in sample)
        draws.append(sum(d for d, _ in sample) / count if count else 0.0)
    draws.sort()
    return Difference(mean, draws[int(0.025 * BOOTSTRAP)], draws[int(0.975 * BOOTSTRAP) - 1])


def check_projections(
    stats: SeasonStats,
    estimates: Sequence[Estimate] = (Estimate.SIMPLE, Estimate.FORM),
    *,
    last_week: int = 17,
    ahead: int = 6,
    seed: int = 0,
) -> ProjectionReport:
    """Score each estimate on one season; the first is the one the others are compared
    to."""
    if not estimates:
        raise ValueError("no estimates to score")
    if not 1 <= ahead <= 18:
        raise ValueError("ahead must be between 1 and 18")
    all_cases = cases(stats, last_week, ahead)
    errors = [_errors(Knowledge(stats, News.RESULTS, estimate=e), all_cases) for e in estimates]
    scores = [
        EstimateScore(
            estimate=e.value,
            errors={m: _mean(errs[m]) for m in METRICS},
            versus_first={m: _paired(errors[0][m], errs[m], seed) for m in METRICS},
        )
        for e, errs in zip(estimates, errors, strict=True)
    ]
    return ProjectionReport(len(all_cases), len({c.player_id for c in all_cases}), scores)
