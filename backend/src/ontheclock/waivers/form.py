"""The fitted in-season estimate (:attr:`~ontheclock.waivers.knowledge.Estimate.FORM`):
what a player scores in a game he plays, and his chance to play a coming week, from
what the season has shown so far. Fair by construction: every number here was fitted
on seasons before the ones it is scored on (see docs/WAIVERS.md, "In-season
projections"), and each estimate reads only games already played.

* Points per game blend the preseason projection with his games so far. Each game
  counts by a mix of his real points and his *opportunity points* (what his targets,
  carries and passes are worth on average, which repeats better than touchdowns do),
  and recent games count more.
* The chance to play reads how many of his team's latest games he missed in a row,
  what share of its games he played, and how far ahead the week is.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from ontheclock.domain.enums import Position


@dataclass(frozen=True)
class FormWeights:
    prior_games: float
    """How many games the preseason projection counts for."""
    recency: float
    """Weight of a game per week of age (1: every game counts the same)."""
    result_share: float
    """Share of a game's value taken from his real points; the rest is opportunity
    points."""
    prior_scale: float
    """Multiplies the preseason projection per game (season total over 17): the
    projections spread a season over more games than a player plays, so per game they
    run low."""


FORM_WEIGHTS: Mapping[Position, FormWeights] = {
    Position.QB: FormWeights(prior_games=2.0, recency=0.8, result_share=0.25, prior_scale=1.1),
    Position.RB: FormWeights(prior_games=1.5, recency=0.8, result_share=0.25, prior_scale=1.2),
    Position.WR: FormWeights(prior_games=4.0, recency=0.9, result_share=0.5, prior_scale=1.05),
    Position.TE: FormWeights(prior_games=6.0, recency=1.0, result_share=0.25, prior_scale=1.1),
}
"""Tuned on 2025 and 2026 weekly stats (each season's best set scored on the other gave
both seasons a lower error than the simple estimate). Other positions (K, DEF) keep the
simple estimate: four games for the projection, real points, no recency."""
OTHER_WEIGHTS = FormWeights(prior_games=4.0, recency=1.0, result_share=1.0, prior_scale=1.0)

NO_PROJECTION_SHARE: Mapping[Position, float] = {
    Position.QB: 0.4,
    Position.RB: 0.15,
    Position.WR: 0.15,
    Position.TE: 0.15,
}
"""The prior for a player with no preseason projection, as a share of his position's
level (:meth:`~ontheclock.waivers.stats.SeasonStats.position_level`), so it follows the
league's scoring: in PPR about 2 points a game for RB, WR and TE and 7 for QB. It
counts for the position's ``prior_games``, without ``prior_scale``. Fitted on the next
four weeks of 2020-2025, each season left out in turn (docs/WAIVERS.md, "Players
without a projection"). K and DEF are not listed: their games count in full."""

GAP_KEPT: Mapping[Position, float] = {Position.K: 0.2, Position.DEF: 0.25}
"""Share of a kicker's or defense's distance from the position's level that week (the
mean of the 24 best estimates) that shows up in his next four weeks, so all that is
kept of it. Slopes on 2020-2024, PPR (docs/WAIVERS.md, "Kickers and defenses")."""
GAP_FULL_FROM = 0.5
"""Estimates from this share of the level up are pulled toward it as above. Lower ones
(a backup who has barely scored) are scaled in proportion, so that 0 stays 0 and the
order of players never changes."""

OPPORTUNITY_STATS: Mapping[Position, tuple[str, ...]] = {
    Position.QB: ("pass_att", "pass_rz_att", "rush_att", "rush_rz_att"),
    Position.RB: ("rush_att", "rush_rz_att", "rec_tgt", "rec_rz_tgt"),
    Position.WR: ("rec_tgt", "rec_air_yd", "rec_rz_tgt", "rush_att"),
    Position.TE: ("rec_tgt", "rec_air_yd", "rec_rz_tgt", "rush_att"),
}
"""The usage a game's opportunity points are read from (Sleeper weekly stat keys)."""
OPPORTUNITY_STANDARD: Mapping[Position, tuple[float, ...]] = {
    Position.QB: (0.2214, 0.3073, 0.6582, 0.6963, 1.0044),
    Position.RB: (-0.2757, 0.5301, 0.8426, 0.5501, 0.9329),
    Position.WR: (-0.0028, 0.1338, 0.1527, 1.1879, 1.2355),
    Position.TE: (0.092, 0.2108, 0.1431, 1.5747, 1.3467),
}
"""Standard-scoring points per game: a constant, then one weight per
:data:`OPPORTUNITY_STATS` entry. Least squares on 2021-2024 Sleeper weekly stats
(players with an offensive snap)."""
OPPORTUNITY_RECEPTIONS: Mapping[Position, tuple[float, ...]] = {
    Position.QB: (0.004, 0.0001, 0.0006, 0.0005, -0.0026),
    Position.RB: (-0.0256, 0.0006, 0.0192, 0.7804, -0.0387),
    Position.WR: (-0.0746, 0.5205, 0.0234, 0.0342, 0.1414),
    Position.TE: (0.0151, 0.5916, 0.0286, -0.0303, 0.0232),
}
"""Receptions per game, fitted the same way (scaled by the league's points per
reception, and the TE bonus for tight ends)."""

THIS_WEEK_SHARE: Mapping[Position, float] = {
    Position.QB: 0.48,
    Position.RB: 0.36,
    Position.WR: 0.38,
    Position.TE: 0.41,
}
"""How much of a later week's points per game comes from this week's projection, the
rest from the form estimate (live Sleeper pages only, issues #600 and #608). Fitted on
2020-2024 with each season left out in turn: squared error of points a game over the
next four weeks fell from 17.10 to 16.43 (-0.66 [-0.83, -0.50], 5 of 5 seasons; free
agents -0.60). The fit used weekly expert ranks turned into points as the stand-in for
a weekly projection, not Sleeper's own numbers. Frozen: not to be refit."""

CHANCE_START = (1.117, -0.759, -1.042, -1.362)
"""Log-odds to play next week by games missed in a row (0, 1, 2, 3 or more), before
the share-played terms. Logistic fit on 2020-2024 Sleeper weekly stats (each
position's top players before the week, by preseason projection or points so far;
weeks 1-6 ahead with his team playing)."""
CHANCE_AHEAD = (-0.551, 0.702, 0.786, 0.788)
"""Change in log-odds per log(1 + weeks ahead), by the same streaks: a healthy player
grows less sure, a missing one more likely back."""
CHANCE_SHARE = 0.236
"""Log-odds per unit of the share of his team's games he played."""
CHANCE_SHARE_PLAYING = 1.241
"""... plus this for a player who played his team's last game."""
CHANCE_FIRST = (2.31, -0.61)
"""No team game seen yet (week 1): log-odds then its change per log(1 + weeks ahead)
(0.91 for week 1 falling to 0.77 by week 6, on 2020-2024)."""


def weights(
    position: Position | None, table: Mapping[Position, FormWeights] | None = None
) -> FormWeights:
    """``table``: another set of weights than :data:`FORM_WEIGHTS` (a backtest's)."""
    table = FORM_WEIGHTS if table is None else table
    return table.get(position, OTHER_WEIGHTS) if position is not None else OTHER_WEIGHTS


def pull_to_level(estimate: float, level: float, kept: float) -> float:
    """``estimate`` with only ``kept`` of its distance from ``level`` (see
    :data:`GAP_KEPT` and :data:`GAP_FULL_FROM`)."""
    reach = level * GAP_FULL_FROM
    if estimate >= reach:
        return level + kept * (estimate - level)
    return estimate * (level + kept * (reach - level)) / reach if reach > 0 else estimate


def opportunity_points(
    stats: Mapping[str, float],
    position: Position | None,
    points_per_reception: float,
    te_reception_bonus: float = 0.0,
) -> float | None:
    """What a game's usage is worth on average in a league scoring like standard plus
    ``points_per_reception`` (plus ``te_reception_bonus`` for a tight end); ``None``
    for positions without a fit."""
    if position is None or (keys := OPPORTUNITY_STATS.get(position)) is None:
        return None
    usage = (1.0, *(float(stats.get(k, 0.0)) for k in keys))
    standard = sum(w * x for w, x in zip(OPPORTUNITY_STANDARD[position], usage, strict=True))
    catches = sum(w * x for w, x in zip(OPPORTUNITY_RECEPTIONS[position], usage, strict=True))
    per_catch = points_per_reception + (te_reception_bonus if position is Position.TE else 0.0)
    return standard + per_catch * max(0.0, catches)


def chance_to_play(missed_in_a_row: int | None, share_played: float, ahead: int) -> float:
    """Chance he plays a week ``ahead`` weeks after the deciding one (0: that week),
    given the team games he missed in a row before it (``None``: none seen yet) and the
    share of his team's games he played."""
    grow = math.log1p(max(0, ahead))
    if missed_in_a_row is None:
        logit = CHANCE_FIRST[0] + CHANCE_FIRST[1] * grow
    else:
        streak = min(max(0, missed_in_a_row), len(CHANCE_START) - 1)
        share = min(1.0, max(0.0, share_played))
        logit = (
            CHANCE_START[streak]
            + CHANCE_AHEAD[streak] * grow
            + CHANCE_SHARE * share
            + (CHANCE_SHARE_PLAYING * share if streak == 0 else 0.0)
        )
    return 1.0 / (1.0 + math.exp(-logit))
