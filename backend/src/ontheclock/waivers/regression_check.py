"""Do sell-high and buy-low flags pay? ``ontheclock backtest regression``.

At each cut week ``n`` of a season, every QB, RB, WR and TE with at least
:data:`~ontheclock.waivers.regression.MIN_GAMES` games in weeks 1 to ``n`` and
:data:`MIN_GAMES_AFTER` in weeks ``n + 1`` to ``last_week`` is priced two ways from
games before ``n + 1`` only: his points per game so far (how most managers price a
player) and the form estimate. Flags are made the way the live card makes them
(:func:`~ontheclock.waivers.regression.flag`).

The **edge** of a flag is what acting on it gains in rest-of-season points per game,
against a same-position player priced the same on points so far (within
:data:`MATCH_WITHIN`) whom the form estimate does not disagree with (gap under half
the flag gap): selling a flagged player for him gains his rest of season minus the
flagged one's, and buying a flagged player in his place gains the other way round.
Intervals are a bootstrap over players (a player flagged at several cuts stays
together). Also reported: the error of each price as a rest-of-season prediction.
"""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ontheclock.domain.enums import Position
from ontheclock.waivers.knowledge import Estimate, Knowledge, News
from ontheclock.waivers.regression import FLAG_GAP, MIN_GAMES, POSITIONS, FlagKind, points_so_far
from ontheclock.waivers.stats import SeasonStats

MIN_GAMES_AFTER = 3
MATCH_WITHIN = 1.5
"""Points per game: how close the same-priced alternative's points so far must be."""
BOOTSTRAP = 2000


@dataclass(frozen=True)
class Priced:
    player_id: str
    position: Position
    cut: int
    so_far: float
    form: float
    rest: float
    """His real points per game over the games he played after the cut."""


@dataclass(frozen=True)
class Edge:
    kind: FlagKind
    flags: int
    players: int
    mean: float
    low: float
    high: float
    hit: float
    """Share of flagged players who moved the flagged way (fell for a sell, rose for a
    buy) against their own points so far."""


@dataclass(frozen=True)
class RegressionCheck:
    priced: int
    rmse_so_far: float
    rmse_form: float
    edges: Mapping[FlagKind, Edge]

    def to_json(self) -> dict[str, object]:
        return {
            "priced": self.priced,
            "rmseSoFar": self.rmse_so_far,
            "rmseForm": self.rmse_form,
            "edges": {
                k.value: {
                    "flags": e.flags,
                    "players": e.players,
                    "mean": e.mean,
                    "low": e.low,
                    "high": e.high,
                    "hit": e.hit,
                }
                for k, e in self.edges.items()
            },
        }


def priced_players(stats: SeasonStats, cuts: Sequence[int], last_week: int) -> list[Priced]:
    """Everyone who counts at each cut, priced from games before it."""
    if not cuts or any(not 1 <= c < last_week for c in cuts):
        raise ValueError("each cut must be a week before the last week")
    if last_week > stats.weeks:
        raise ValueError(f"the stats hold {stats.weeks} weeks, not {last_week}")
    knowledge = Knowledge(stats, News.RESULTS, estimate=Estimate.FORM)
    out: list[Priced] = []
    for cut in sorted(set(cuts)):
        for player_id, position in sorted(stats.positions.items()):
            if position not in POSITIONS:
                continue
            before = points_so_far(knowledge, player_id, cut + 1)
            after = [
                pts
                for w in range(cut + 1, last_week + 1)
                if (pts := stats.week_points(w).get(player_id)) is not None
            ]
            if len(before) < MIN_GAMES or len(after) < MIN_GAMES_AFTER:
                continue
            out.append(
                Priced(
                    player_id,
                    position,
                    cut,
                    sum(before) / len(before),
                    knowledge.per_game(player_id, cut + 1),
                    sum(after) / len(after),
                )
            )
    return out


def flag_edges(
    priced: Sequence[Priced], *, gap: float = FLAG_GAP, seed: int = 0, rounds: int = BOOTSTRAP
) -> dict[FlagKind, Edge]:
    """Each flag kind's edge over the same-priced alternative (module note)."""
    groups: dict[tuple[int, Position], list[Priced]] = defaultdict(list)
    for p in priced:
        groups[(p.cut, p.position)].append(p)
    found: dict[FlagKind, list[tuple[str, float, bool]]] = {k: [] for k in FlagKind}
    for group in groups.values():
        calm = [p for p in group if abs(p.form - p.so_far) < gap / 2]
        for p in group:
            diff = p.form - p.so_far
            kind = FlagKind.SELL if diff <= -gap else FlagKind.BUY if diff >= gap else None
            if kind is None:
                continue
            others = [c for c in calm if c.player_id != p.player_id]
            if not others:
                continue
            match = min(others, key=lambda c: (abs(c.so_far - p.so_far), c.player_id))
            if abs(match.so_far - p.so_far) > MATCH_WITHIN:
                continue
            if kind is FlagKind.SELL:
                found[kind].append((p.player_id, match.rest - p.rest, p.rest < p.so_far))
            else:
                found[kind].append((p.player_id, p.rest - match.rest, p.rest > p.so_far))
    rng = random.Random(seed)  # noqa: S311 - a bootstrap, not security
    return {k: _edge(k, v, rng, rounds) for k, v in found.items() if v}


def _edge(
    kind: FlagKind, rows: list[tuple[str, float, bool]], rng: random.Random, rounds: int
) -> Edge:
    by_player: dict[str, list[float]] = defaultdict(list)
    for player_id, edge, _ in rows:
        by_player[player_id].append(edge)
    groups = list(by_player.values())
    mean = sum(e for _, e, _ in rows) / len(rows)
    means = []
    for _ in range(rounds):
        pick = [groups[rng.randrange(len(groups))] for _ in groups]
        flat = [e for g in pick for e in g]
        means.append(sum(flat) / len(flat))
    means.sort()
    return Edge(
        kind,
        len(rows),
        len(groups),
        mean,
        means[int(0.025 * (rounds - 1))],
        means[int(0.975 * (rounds - 1))],
        sum(1 for *_, hit in rows if hit) / len(rows),
    )


def check_regression(
    stats: SeasonStats,
    *,
    cuts: Sequence[int],
    last_week: int,
    gap: float = FLAG_GAP,
    seed: int = 0,
    rounds: int = BOOTSTRAP,
) -> RegressionCheck:
    priced = priced_players(stats, cuts, last_week)
    if not priced:
        raise ValueError("no player has enough games before and after the cuts")
    n = len(priced)
    so_far = (sum((p.rest - p.so_far) ** 2 for p in priced) / n) ** 0.5
    form = (sum((p.rest - p.form) ** 2 for p in priced) / n) ** 0.5
    return RegressionCheck(n, so_far, form, flag_edges(priced, gap=gap, seed=seed, rounds=rounds))
