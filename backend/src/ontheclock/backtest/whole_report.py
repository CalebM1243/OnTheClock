"""The numbers of ``ontheclock backtest season`` (:mod:`ontheclock.backtest.whole`).

Two kinds of luck are in a gain: which leagues were played, and which players happened
to break out that season, which more leagues never average out. Every range here
resamples **both together**: leagues with replacement, and each player's starts above an
average start at his position in his league (so a player resampled out counts as an
average starter, not as nothing).

Points a week are over the regular season only. Wins and playoff odds follow a resampled
points gain through the odds read at a few points more or less for the seat.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
from numpy.typing import NDArray

from ontheclock.backtest.whole import (
    FULL,
    LINEUPS_ONLY,
    NO_DRAFT,
    NO_LINEUPS,
    NO_WAIVERS,
    REAL,
    SHIFTS,
    VARIANT,
)
from ontheclock.backtest.whole_attention import CUTS, Cut, is_in

SAMPLES = 4000
BLOCKS: tuple[tuple[str, int, int], ...] = (
    ("all", 1, 18),
    ("weeks 1-4", 1, 4),
    ("weeks 5-9", 5, 9),
    ("weeks 10 on", 10, 18),
)
BASELINE = (REAL, LINEUPS_ONLY, FULL, NO_DRAFT)
"""The arms whose starts make the average start at a position."""
COMPARISONS: tuple[tuple[str, str, str], ...] = (
    (FULL, REAL, "whole app against the real manager"),
    (FULL, NO_DRAFT, "what the draft advice adds"),
    (FULL, NO_WAIVERS, "what our waivers add against making no moves"),
    (NO_DRAFT, LINEUPS_ONLY, "our waivers against the manager's own moves"),
    (FULL, NO_LINEUPS, "what the lineup advice adds"),
    (LINEUPS_ONLY, REAL, "our lineups on the manager's own roster"),
    (FULL + VARIANT, FULL, "the variant, whole app"),
    (NO_DRAFT + VARIANT, NO_DRAFT, "the variant on the manager's draft"),
    (FULL + VARIANT, REAL, "whole app with the variant against the real manager"),
)
TITLE_NOTE = "Titles are decided in three weeks of one season: they can't settle anything here."


def week_points(league: Mapping[str, Any], name: str) -> list[dict[str, float]]:
    """The arm's points per starter and week. ``no-lineups`` is ``full`` plus what the
    manager's lineups made of his own roster less what ours did."""
    arms = league["arms"]
    if name != NO_LINEUPS:
        return list(arms[name])
    out = []
    for full, real, ours in zip(arms[FULL], arms[REAL], arms[LINEUPS_ONLY], strict=True):
        week = dict(full)
        for players, sign in ((real, 1.0), (ours, -1.0)):
            for player, points in players.items():
                week[player] = week.get(player, 0.0) + sign * points
        out.append(week)
    return out


def _averages(league: Mapping[str, Any]) -> dict[str | None, float]:
    """The average start at each position in this league's regular season."""
    positions = league["positions"]
    starts: dict[str | None, list[float]] = {}
    for name in BASELINE:
        for week in league["arms"][name][: league["regular"]]:
            for player, points in week.items():
                starts.setdefault(positions.get(player), []).append(points)
    return {position: float(np.mean(v)) for position, v in starts.items()}


def contributions(
    league: Mapping[str, Any], name: str, first: int, last: int
) -> dict[str, float] | None:
    """The arm's points a week over regular weeks ``first``..``last``, as each player's
    part above an average start; ``""`` holds the rest, which isn't resampled. ``None``
    when the league has no such week."""
    weeks = week_points(league, name)[: league["regular"]][first - 1 : last]
    if not weeks:
        return None
    parts = [(name, 1.0)]
    if name == NO_LINEUPS:
        parts = [(FULL, 1.0), (REAL, 1.0), (LINEUPS_ONLY, -1.0)]
    averages = _averages(league)
    positions = league["positions"]
    out = {"": 0.0}
    for arm, sign in parts:
        for week in league["arms"][arm][: league["regular"]][first - 1 : last]:
            for player, points in week.items():
                average = averages.get(positions.get(player), 0.0)
                out[player] = out.get(player, 0.0) + sign * (points - average) / len(weeks)
                out[""] += sign * average / len(weeks)
    return out


def _range(values: NDArray[np.float64]) -> list[float]:
    low, high = np.percentile(values, [2.5, 97.5])
    return [float(low), float(high)]


def compare(
    leagues: Sequence[Mapping[str, Any]],
    first: str,
    second: str,
    *,
    block: tuple[int, int] = (1, 18),
    samples: int = SAMPLES,
    seed: int = 0,
) -> dict[str, Any] | None:
    """``first`` less ``second``: points a week, and (over all weeks) wins and playoff
    share, each with a 95% range over leagues and players together."""
    rows = []
    for league in leagues:
        a = contributions(league, first, *block)
        b = contributions(league, second, *block)
        if a is not None and b is not None:
            rows.append((league, a, b))
    if not rows:
        return None
    players: dict[str, int] = {"": 0}
    for _, a, b in rows:
        for player in (*a, *b):
            players.setdefault(player, len(players))
    matrix = np.zeros((len(rows), len(players)))
    for i, (_, a, b) in enumerate(rows):
        for part, sign in ((a, 1.0), (b, -1.0)):
            for player, value in part.items():
                matrix[i, players[player]] += sign * value
    rng = np.random.default_rng(seed)
    n = len(rows)
    leagues_drawn = rng.multinomial(n, np.ones(n) / n, samples) / n
    players_drawn = rng.multinomial(
        len(players), np.ones(len(players)) / len(players), samples
    ).astype(float)
    players_drawn[:, 0] = 1.0
    per_player = leagues_drawn @ matrix
    both = (per_player * players_drawn).sum(1)
    out: dict[str, Any] = {
        "leagues": n,
        "points": float(matrix.sum() / n),
        "points_range": _range(both),
    }
    if block != (1, 18):
        return out
    luck = np.clip(both - per_player.sum(1), SHIFTS[0], SHIFTS[-1])
    zero = SHIFTS.index(0.0)
    for key, column in (("wins", 0), ("playoffs", 1), ("titles", 2)):
        mine = np.array([[shift[column] for shift in lg["odds"][first]] for lg, _, _ in rows])
        theirs = np.array([lg["odds"][second][zero][column] for lg, _, _ in rows])
        drawn = leagues_drawn @ mine
        shifted = np.array(
            [np.interp(d, SHIFTS, table) for d, table in zip(luck, drawn, strict=True)]
        )
        out[key] = float((mine[:, zero] - theirs).mean())
        out[f"{key}_range"] = _range(shifted - leagues_drawn @ theirs)
    return out


def level(leagues: Sequence[Mapping[str, Any]], name: str) -> dict[str, float]:
    """The arm's own numbers, averaged over the leagues."""
    zero = SHIFTS.index(0.0)
    points = [
        sum(sum(w.values()) for w in week_points(lg, name)[: lg["regular"]]) / lg["regular"]
        for lg in leagues
    ]
    odds = np.array([lg["odds"][name][zero] for lg in leagues])
    return {
        "points": float(np.mean(points)),
        "wins": float(odds[:, 0].mean()),
        "playoffs": float(odds[:, 1].mean()),
        "titles": float(odds[:, 2].mean()),
    }


def _competitive(leagues: Sequence[Mapping[str, Any]], cut: Cut) -> list[Mapping[str, Any]]:
    return [lg for lg in leagues if "signals" in lg and is_in(lg["signals"], cut)]


def report(leagues: Sequence[Mapping[str, Any]], *, samples: int = SAMPLES) -> dict[str, Any]:
    """Every arm and comparison: the competitive managers first (the bar an edge is
    judged by, with a looser and a stricter cut), then all seats and those who stayed
    active."""
    groups = {
        **{cut.name: _competitive(leagues, cut) for cut in CUTS},
        "all": list(leagues),
        "active": [lg for lg in leagues if lg["active"]],
        "active, no trades": [lg for lg in leagues if lg["active"] and not lg["traded"]],
    }
    out: dict[str, Any] = {}
    for group, members in groups.items():
        if not members:
            continue
        arms = list(members[0]["odds"])
        comparisons = []
        for first, second, label in COMPARISONS:
            if first not in arms or second not in arms:
                continue
            row: dict[str, Any] = {"first": first, "second": second, "label": label}
            for block, low, high in BLOCKS:
                if found := compare(members, first, second, block=(low, high), samples=samples):
                    row[block] = found
            comparisons.append(row)
        out[group] = {
            "seats": len(members),
            "arms": {name: level(members, name) for name in arms},
            "comparisons": comparisons,
        }
    return out


def _span(low_high: Sequence[float], scale: float = 1.0, digits: int = 1) -> str:
    low, high = (scale * v for v in low_high)
    return f"[{low:+.{digits}f}, {high:+.{digits}f}]"


def format_report(found: Mapping[str, Any]) -> str:
    lines = [
        "One season only. Ranges resample leagues and players together.",
        "Points a week are over the regular season.",
        TITLE_NOTE,
    ]
    for group, data in found.items():
        lines.append(f"\n{group} ({data['seats']} seats)")
        lines.append(f"  {'arm':<18} {'pts/wk':>7} {'wins':>6} {'playoffs':>9} {'titles':>7}")
        for name, one in data["arms"].items():
            lines.append(
                f"  {name:<18} {one['points']:7.1f} {one['wins']:6.2f}"
                f" {one['playoffs']:9.1%} {one['titles']:7.1%}"
            )
        for row in data["comparisons"]:
            whole = row["all"]
            lines.append(
                f"  {row['label']} ({row['first']} - {row['second']}):"
                f" {whole['points']:+.2f} pts/wk {_span(whole['points_range'])},"
                f" wins {whole['wins']:+.2f} {_span(whole['wins_range'], digits=2)},"
                f" playoffs {100 * whole['playoffs']:+.1f}"
                f" {_span(whole['playoffs_range'], 100)}"
            )
            weeks = [
                f"{block} {row[block]['points']:+.2f} {_span(row[block]['points_range'])}"
                for block, _, _ in BLOCKS[1:]
                if block in row
            ]
            lines.append("    " + "; ".join(weeks))
    return "\n".join(lines)
