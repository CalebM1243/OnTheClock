"""One call to rank the players on a dynasty board: what the backtest and, later, the live
advice use.

Each candidate's seasons come from one of two places:

* a **rookie** with a rookie-draft ADP and a fitted rookie map: the points past rookies
  taken at that place scored in each season of their careers
  (:mod:`ontheclock.dynasty.rookies`);
* anyone else: this season's points carried forward on the age curves
  (:mod:`ontheclock.dynasty.value`).

This season's points are the caller's: a clean projection where one exists, else the
market's view, :func:`market_points` (the points last season's player at the same
place in his position scored, read off the ADP order). Before 2025 the saved
projections know the season they project, so a fair backtest must use the market.

Everything fitted is passed in already fitted, with its ``until``; :func:`rank_options`
checks that nothing it is given saw the season being ranked or a later one.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from ontheclock.dynasty.aging import AgeCurves, PlayerSeason
from ontheclock.dynasty.rookies import RookieMap
from ontheclock.dynasty.value import DynastySettings, Prospect, bar_of, discounted, project


@dataclass(frozen=True, slots=True)
class Candidate:
    player_id: str
    position: str
    points: float
    """This season's points (projection or :func:`market_points`)."""
    age: float | None = None
    rookie_adp: float | None = None
    """Rookie-draft ADP (12-team picks) for a player in his rookie season, else ``None``."""


@dataclass(frozen=True)
class DynastyModel:
    curves: AgeCurves
    rookie_map: RookieMap | None = None
    settings: DynastySettings = field(default_factory=DynastySettings)


def seasons_of(candidate: Candidate, model: DynastyModel) -> tuple[float, ...]:
    """The candidate's points for each season counted, this one first.

    A rookie with a rookie-draft ADP follows the rookie map for every career season it
    has a line for; a season past the last line (the crawl starts in 2021, so early
    fits know only the first seasons of a career) carries the season before forward
    on the age curve, a year older each time. A rookie with no line for his first
    season, and anyone else, carries this season's points forward on the curve."""
    horizon = model.settings.horizon
    if candidate.rookie_adp is not None and model.rookie_map is not None:
        first = model.rookie_map.expected(candidate.position, candidate.rookie_adp, 0)
        if first is not None:
            seasons = [first]
            for year in range(1, horizon):
                fitted = model.rookie_map.expected(candidate.position, candidate.rookie_adp, year)
                if fitted is None:
                    age = None if candidate.age is None else candidate.age + year - 1
                    step = 1.0 if age is None else model.curves.ahead(candidate.position, age, 1)
                    fitted = seasons[-1] * step
                seasons.append(fitted)
            return tuple(seasons)
    prospect = Prospect(candidate.player_id, candidate.position, candidate.points, candidate.age)
    return project(prospect, model.curves, horizon)


def bars_for(candidates: Sequence[Candidate], starters: Mapping[str, int]) -> dict[str, float]:
    """Each position's bar: this season's points of the best player past the league's
    starters at it (``starters``: position -> teams x lineup slots). A position with
    no more players than that has a bar of 0."""
    by_position: dict[str, list[float]] = {}
    for candidate in candidates:
        by_position.setdefault(candidate.position, []).append(candidate.points)
    bars: dict[str, float] = {}
    for position, count in starters.items():
        ranked = sorted(by_position.get(position, ()), reverse=True)
        bars[position] = ranked[count] if 0 <= count < len(ranked) else 0.0
    return bars


def rank_options(
    candidates: Sequence[Candidate],
    model: DynastyModel,
    bars: Mapping[str, float],
    *,
    season: int,
) -> list[str]:
    """Player ids, best dynasty value first (ties: more points this season, then id).
    Every candidate's position needs a bar (``ValueError`` otherwise).

    Raises ``ValueError`` if the curves or the rookie map were fitted on ``season`` or
    later: a draft held before ``season`` is played could not have known them.
    """
    if model.curves.until >= season:
        raise ValueError(f"age curves fitted up to {model.curves.until}, ranking {season}")
    if model.rookie_map is not None and model.rookie_map.until >= season:
        raise ValueError(f"rookie map fitted up to {model.rookie_map.until}, ranking {season}")
    scored = []
    for candidate in candidates:
        bar = bar_of(bars, candidate.position, candidate.player_id)
        spread = model.curves.spread.get(candidate.position, 0.0)
        value = discounted(seasons_of(candidate, model), bar, model.settings.weight, spread)
        scored.append((-value, -candidate.points, candidate.player_id))
    scored.sort()
    return [player_id for _, _, player_id in scored]


def market_points(
    order: Sequence[tuple[str, str]], last_season: Mapping[str, PlayerSeason]
) -> dict[str, float]:
    """This season's points as the market sees them: ``order`` is (player id, position)
    by ADP, best first; the n-th player of a position gets the points last season's
    n-th best player of that position scored (0 past the end)."""
    finished: dict[str, list[float]] = {}
    for played in last_season.values():
        finished.setdefault(played.position, []).append(played.points)
    for points in finished.values():
        points.sort(reverse=True)
    place: dict[str, int] = {}
    out: dict[str, float] = {}
    for player_id, position in order:
        n = place.get(position, 0)
        place[position] = n + 1
        ladder = finished.get(position, [])
        out[player_id] = ladder[n] if n < len(ladder) else 0.0
    return out
