"""Dynasty value: what a player is worth over the next few seasons, not only this one.

::

    value = sum over y = 0 .. horizon-1 of  weight^y x max(0, points_y - bar)

``points_0`` is this season's projection; each later season is that projection carried
forward on the position's age curve (:mod:`ontheclock.dynasty.aging`), the player a
year older each time. ``bar`` is the position's level a team can fill without spending
on it (the replacement level, or the waiver level for a deep bench).

**The bar stays at this season's level** for every later season. Aging the whole pool
forward would lower it year after year (the pool only gets older and nobody new comes
in), when in fact each class of rookies keeps the league about as deep as it is now.

**Below the bar counts as 0, not as a loss**: a team does not have to start a player
who has fallen off, so a season under the bar costs nothing. That is what lets a young
player who is not a starter yet carry value from the seasons he is.

**Later seasons are uncertain, and that is worth something.** A season after this one
counts its *expected* points over the bar, ``E[max(0, P - bar)]`` with ``P`` normal
around the forecast and the curves' measured miss (``AgeCurves.spread``), not the
points over the bar of the forecast itself. The curves pull everyone toward the
middle, so a forecast alone puts nearly every player under this season's bar within
two or three years, and all later seasons would count for nothing; but a player who
might still be a starter then has value in that chance. Against Sleeper's listed
dynasty ADP (2025 and 2026, top 150, PPR and superflex) the spread lifted rank
agreement over this season alone by 0.012 to 0.048, against 0.006 to 0.021 without it.
This season keeps its projection as is (the season-long advice prices its spread).

``weight`` (how much a season later counts) and ``horizon`` are not known in advance;
they were matched to what startup drafts pay (``dynasty calibrate``, 12-15): on the
dynasty crawl's 2025 and 2026 startups (PPR and superflex, 626 to 4,622 drafts each, top
150 players), the pair with the best mean agreement was horizon 3, weight 0.7 to 0.85
(mean Spearman 0.879; without the spread 0.872; this season alone 0.844; the old
guess, 4 and 0.8, 0.877). Each set alone liked horizon 4 in 2025 and 3 in 2026; the
weights in that range are within 0.001 of each other. A fair backtest may still move
them. Within quarterbacks the multi-season order agrees less with the market than
this season's alone (0.77 against 0.84): the market ranks quarterbacks more like
this season than this value does. A spread that grows with the player's level instead
of one per position gained 0.001 and was not kept.

Rookies' growth before they become starters is not in the age curves (they were
fitted on players who already were); a rookie's value comes from what past rookie
classes taken in the same place really scored, measured separately
(:mod:`ontheclock.dynasty.rookies`).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ontheclock.dynasty.aging import AgeCurves
from ontheclock.valuation.replacement import expected_over

MAX_HORIZON = 10


@dataclass(frozen=True)
class DynastySettings:
    horizon: int = 3
    """Seasons counted, this one included."""
    weight: float = 0.75
    """How much each later season counts against the one before."""

    def __post_init__(self) -> None:
        if not 1 <= self.horizon <= MAX_HORIZON:
            raise ValueError(f"horizon must be 1 to {MAX_HORIZON}")
        if not math.isfinite(self.weight) or not 0 <= self.weight <= 1:
            raise ValueError("weight must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class Prospect:
    """One player as the dynasty value sees him."""

    player_id: str
    position: str
    points: float
    """This season's projected points."""
    age: float | None
    """Age on September 1 of this season; ``None``: unknown (no aging)."""


@dataclass(frozen=True, slots=True)
class DynastyValue:
    player_id: str
    position: str
    seasons: tuple[float, ...]
    """Projected points each season counted, this one first."""
    over_bar: tuple[float, ...]
    """Points over the bar each season, 0 where under it (expected, after this season)."""
    value: float


def project(prospect: Prospect, curves: AgeCurves, horizon: int) -> tuple[float, ...]:
    """The player's points for each of ``horizon`` seasons, this one first."""
    if prospect.age is None:
        return (prospect.points,) * horizon
    return tuple(
        prospect.points * curves.ahead(prospect.position, prospect.age, year)
        for year in range(horizon)
    )


def discounted(seasons: Sequence[float], bar: float, weight: float, spread: float = 0.0) -> float:
    """Points over ``bar`` each season (0 where under it), season y weighted ``weight^y``.
    Seasons after the first count their expected points over the bar when they may end
    ``spread`` points (one standard deviation) from the forecast."""
    return sum(
        weight**year * expected_over(points, spread if year else 0.0, bar)
        for year, points in enumerate(seasons)
    )


def seasons_over(seasons: Sequence[float], bar: float, spread: float = 0.0) -> tuple[float, ...]:
    """Each season's (expected) points over ``bar``, as :func:`discounted` counts them."""
    return tuple(
        expected_over(points, spread if year else 0.0, bar) for year, points in enumerate(seasons)
    )


def bar_of(bars: Mapping[str, float], position: str, player_id: str) -> float:
    """The position's bar. A position with none is an error, not a bar of 0: with no
    bar every point would count as value and the player would outrank everyone."""
    if position not in bars:
        raise ValueError(f"no bar for {position} (player {player_id})")
    return bars[position]


def dynasty_value(
    prospect: Prospect,
    curves: AgeCurves,
    bars: Mapping[str, float],
    settings: DynastySettings,
) -> DynastyValue:
    seasons = project(prospect, curves, settings.horizon)
    bar = bar_of(bars, prospect.position, prospect.player_id)
    spread = curves.spread.get(prospect.position, 0.0)
    over = seasons_over(seasons, bar, spread)
    value = discounted(seasons, bar, settings.weight, spread)
    return DynastyValue(
        player_id=prospect.player_id,
        position=prospect.position,
        seasons=seasons,
        over_bar=over,
        value=value,
    )


def dynasty_board(
    prospects: Sequence[Prospect],
    curves: AgeCurves,
    bars: Mapping[str, float],
    settings: DynastySettings | None = None,
) -> list[DynastyValue]:
    """Every player's dynasty value, best first (ties: more points now, then id)."""
    settings = settings or DynastySettings()
    seen: set[str] = set()
    for prospect in prospects:
        if prospect.player_id in seen:
            raise ValueError(f"two prospects for {prospect.player_id}")
        seen.add(prospect.player_id)
    values = [dynasty_value(one, curves, bars, settings) for one in prospects]
    values.sort(key=lambda v: (-v.value, -v.seasons[0], v.player_id))
    return values


def rank_agreement(ours: Sequence[str], market: Sequence[str]) -> float:
    """Spearman rank correlation between two orderings, over the players both hold
    (1: same order, 0: unrelated). Used to match ``weight`` and ``horizon`` to what
    startup drafts pay. Raises if fewer than 3 players are shared."""
    market_place = {player: n for n, player in enumerate(market)}
    shared = [player for player in ours if player in market_place]
    count = len(shared)
    if count < 3:
        raise ValueError("fewer than 3 players in both orderings")
    by_market = sorted(shared, key=market_place.__getitem__)
    market_rank = {player: n for n, player in enumerate(by_market)}
    squares = sum((n - market_rank[player]) ** 2 for n, player in enumerate(shared))
    return 1 - 6 * squares / (count * (count * count - 1))
