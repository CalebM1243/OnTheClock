"""Dynasty in a live draft: who the room offers, and the multi-season view of the options.

**Who the room offers.** A rookie draft offers only players in their rookie season; a
veterans-only startup offers everyone else. Advice that ranked the whole league would
recommend players nobody can take, so the baselines are cut to the room's pool first
(:func:`pool_baselines`). A rookie draft held before the season's projections list its
rookies has no board at all, and says so.

**The multi-season view** (:func:`dynasty_view`). For each option shown: his age and his
points over the next seasons, carried forward on the age curves. **Not calibrated
yet**: the curves below were fitted on 2012-2025 seasons (PR 165's method), but how
much a later season counts and how many count (``weight``, ``horizon``) have not been
matched to what startup drafts pay, and rookies' growth is not in them. So the view is
shown beside the advice and the advice's order does not use it: ``calibrated`` says
which is the case, and the panel says it plainly. Once :data:`CALIBRATED` is set, a
startup's advice is ordered by dynasty value instead (:func:`dynasty_baselines`); the
options' ``points`` are then the season-equivalent of that value.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date

from pydantic import Field

from ontheclock.adapters.sleeper.projections import SleeperStatRow, rookie_season
from ontheclock.domain.enums import DynastyDraftKind, Platform, PlayerPool
from ontheclock.domain.models import DomainModel, DraftContext
from ontheclock.dynasty.aging import AgeCurves, Curve, age_on
from ontheclock.dynasty.value import DynastySettings, Prospect, discounted, project
from ontheclock.valuation.replacement import Demand, replacement_levels
from ontheclock.valuation.value import Baseline

LIVE_CURVES = AgeCurves(
    curves={
        "QB": Curve(peak=27.0, level=-0.0277, rise=0.0508, fall=-0.0229),
        "RB": Curve(peak=24.5, level=-0.1931, rise=-0.0629, fall=-0.0398),
        "WR": Curve(peak=24.5, level=-0.0425, rise=0.0422, fall=-0.0522),
        "TE": Curve(peak=33.0, level=-0.2747, rise=-0.0227, fall=-0.1382),
    },
    until=2025,
    pairs=1781,
    spread={"QB": 114.0, "RB": 78.0, "WR": 78.0, "TE": 63.0},
)
"""``ontheclock dynasty curves --until 2025`` on Sleeper's season stats 2012-2026
(fitted 2026-12-14, 1,781 followed players; spread from ``fit_spread`` on the same
seasons). Refit when a season ends."""

LIVE_DYNASTY = DynastySettings()
"""Weight and horizon matched to startup ADP on the dynasty crawl (12-15: horizon 3,
weight 0.75; see :mod:`ontheclock.dynasty.value`). ``CALIBRATED`` waits on the fair
backtest."""
CALIBRATED = False
"""True once weight and horizon are matched and a fair backtest backs them: then a
startup's advice is ordered by dynasty value (:func:`dynasty_baselines`), and the panel
stops calling the numbers a first estimate."""


class DynastyPlayer(DomainModel):
    player_id: str
    age: float | None
    """Age on September 1 of the draft's season; ``None`` when not known."""
    seasons: tuple[float, ...]
    """Projected points this season and the ones after, this season first."""


class DynastyView(DomainModel):
    kind: DynastyDraftKind
    pool: PlayerPool
    calibrated: bool
    """False: the multi-season numbers are a first estimate and the advice's order does
    not use them."""
    horizon: int = Field(ge=1)
    first_season: int
    players: tuple[DynastyPlayer, ...]
    """The options shown, in the advice's order."""


def is_rookie(row: SleeperStatRow, season: int) -> bool:
    return rookie_season(row) == season


def rookie_keys(rows: Iterable[SleeperStatRow], season: int) -> set[str]:
    """The player keys (``sleeper:<id>``) of ``season``'s rookies among ``rows``."""
    return {f"{Platform.SLEEPER.value}:{row.player_id}" for row in rows if is_rookie(row, season)}


def pool_baselines(
    baselines: Sequence[Baseline],
    rows: Iterable[SleeperStatRow],
    pool: PlayerPool,
    season: int,
) -> list[Baseline]:
    """``baselines`` cut to the room's ``pool`` for a draft of ``season``. Baselines
    name players ``sleeper:<id>``, as the rows' ids do without the prefix."""
    if pool is PlayerPool.ALL:
        return list(baselines)
    rookies = rookie_keys(rows, season)
    want_rookies = pool is PlayerPool.ROOKIES
    return [b for b in baselines if (b.player_id in rookies) == want_rookies]


def room_pool(context: DraftContext) -> PlayerPool:
    """The pool to advise on: the room's own setting, or rookies only for a rookie
    draft whose room does not say (a short board in a dynasty league)."""
    if context.dynasty_kind is DynastyDraftKind.ROOKIE:
        return PlayerPool.ROOKIES
    return context.settings.player_pool


def season_equivalent(
    points: float, seasons: Sequence[float], bar: float, weight: float, spread: float = 0.0
) -> float:
    """One season's points that stand for a player's dynasty value, so the season-long
    advice can rank by it unchanged::

        min(points, bar) + sum_y weight^y E[max(0, P_y - bar)] / sum_y weight^y

    with ``P_y`` the season's points, sure this season and ``spread`` points (one
    standard deviation) either way after it, as
    :func:`~ontheclock.dynasty.value.discounted` counts them. Among players over the
    bar this season, this orders them exactly as
    :func:`~ontheclock.dynasty.rank.rank_options` does. A player over the bar every
    season keeps his points; one who fades counts for less and one who rises for more.
    Under the bar this season, he keeps his own points plus his later chances (the team
    model still sees a bench player, not a replacement-level one)."""
    if not seasons:
        return points
    total = sum(weight**year for year in range(len(seasons)))
    return min(points, bar) + discounted(seasons, bar, weight, spread) / total


def dynasty_baselines(
    context: DraftContext,
    baselines: Sequence[Baseline],
    births: Mapping[str, date],
    *,
    curves: AgeCurves = LIVE_CURVES,
    settings: DynastySettings = LIVE_DYNASTY,
) -> list[Baseline]:
    """``baselines`` with each player's points replaced by :func:`season_equivalent`,
    the bar being his position's replacement level before the draft (every team's
    whole lineup), and his seasons carried forward on ``curves`` from his age. A
    player whose age or position is not known keeps his points."""
    season = int(context.season)
    demand = Demand.before_the_draft(context.roster, context.settings.teams)
    levels = replacement_levels(((b.position, b.points) for b in baselines), demand)
    out = []
    for baseline in baselines:
        sleeper_id = baseline.player_id.split(":", 1)[-1]
        born = births.get(sleeper_id)
        if baseline.position is None or born is None:
            out.append(baseline)
            continue
        prospect = Prospect(
            baseline.player_id, str(baseline.position), baseline.points, age_on(born, season)
        )
        seasons = project(prospect, curves, settings.horizon)
        bar = levels.of(baseline.position)
        spread = curves.spread.get(str(baseline.position), 0.0)
        points = season_equivalent(baseline.points, seasons, bar, settings.weight, spread)
        out.append(baseline.model_copy(update={"points": points}))
    return out


def dynasty_view(
    context: DraftContext,
    option_ids: Sequence[str],
    baselines: Mapping[str, Baseline],
    births: Mapping[str, date],
    *,
    curves: AgeCurves = LIVE_CURVES,
    settings: DynastySettings = LIVE_DYNASTY,
) -> DynastyView | None:
    """The multi-season view of ``option_ids`` (player keys, ``sleeper:<id>``), or
    ``None`` for a draft that is not dynasty. ``births`` is by Sleeper id."""
    kind = context.dynasty_kind
    if kind is None:
        return None
    season = int(context.season)
    players = []
    for key in option_ids:
        baseline = baselines.get(key)
        sleeper_id = key.split(":", 1)[1] if ":" in key else key
        born = births.get(sleeper_id)
        age = round(age_on(born, season), 1) if born is not None else None
        if baseline is None or baseline.position is None:
            players.append(DynastyPlayer(player_id=key, age=age, seasons=()))
            continue
        prospect = Prospect(key, str(baseline.position), baseline.points, age)
        seasons = tuple(round(p, 1) for p in project(prospect, curves, settings.horizon))
        players.append(DynastyPlayer(player_id=key, age=age, seasons=seasons))
    return DynastyView(
        kind=kind,
        pool=room_pool(context),
        calibrated=CALIBRATED,
        horizon=settings.horizon,
        first_season=season,
        players=tuple(players),
    )
