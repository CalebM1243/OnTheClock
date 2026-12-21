"""Risk-adjusted value over replacement, for one league and one state of the board.

::

    value = (adjusted - replacement) - risk_aversion x spread + upside_appetite x upside

``adjusted`` is the baseline projection after the findings
(:mod:`ontheclock.valuation.combine`); ``replacement`` is the position's replacement
level for the league's open starting slots (:mod:`ontheclock.valuation.replacement`);
spread and upside are in points.

The findings are about players, not leagues, so they are shared by everyone. What is
recomputed per league is only this arithmetic: the baseline in the league's scoring
goes in, and the replacement level comes from the league's lineup and, during a draft,
from who is left and which slots are still open.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass

from pydantic import Field

from ontheclock.domain.enums import Position
from ontheclock.domain.models import DomainModel
from ontheclock.valuation.combine import Adjustment, CombineSettings, combine
from ontheclock.valuation.findings import Finding
from ontheclock.valuation.replacement import Demand, replacement_levels

MAX_PLAYERS = 5_000
MAX_POINTS = 5_000.0


UNAVAILABLE = frozenset({"IR", "OUT", "PUP"})
"""Injury statuses (Sleeper's words, upper-cased: compare with :func:`is_unavailable`) of
a player who is not playing: injured reserve, out, or physically unable to perform.
Suspended (``Sus``) is deliberately not here: he comes back on a known date.
A draft board tiers the unavailable apart from the healthy
players, whose projections they would otherwise sit among (a quarterback on injured
reserve is not a top-of-the-board quarterback). ``Questionable`` and ``Doubtful`` are
only a badge."""


def is_unavailable(status: str | None) -> bool:
    """Whether an injury status (any case, padding ignored) is in :data:`UNAVAILABLE`."""
    return status is not None and status.strip().upper() in UNAVAILABLE


class Baseline(DomainModel):
    """A player's projected season points in this league's scoring, before research."""

    player_id: str = Field(min_length=1, max_length=64)
    name: str = ""
    position: Position | None
    points: float = Field(ge=-MAX_POINTS, le=MAX_POINTS)
    """Season points. Bounded: a number outside any season is a broken source."""
    nfl_team: str | None = Field(default=None, pattern=r"^[A-Z]{2,3}$")
    """The player's NFL team as the source lists it (``None``: a free agent, or not
    given)."""
    injury: str | None = Field(default=None, max_length=40)
    """The player's injury status as the source lists it (``IR``, ``Out``, ``Questionable``
    ...); ``None``: healthy or not given."""

    @property
    def unavailable(self) -> bool:
        """Whether the status means he is not playing now (:data:`UNAVAILABLE`)."""
        return is_unavailable(self.injury)


@dataclass(frozen=True)
class ValueSettings:
    risk_aversion: float = 0.5
    """Points of value given up per point of spread."""
    upside_appetite: float = 0.3
    """Points of value gained per point of upside. The design raises it in later
    rounds; the caller chooses."""

    def __post_init__(self) -> None:
        for name in ("risk_aversion", "upside_appetite"):
            number = getattr(self, name)
            if not math.isfinite(number) or number < 0:
                raise ValueError(f"{name} must be a number >= 0")


class Reason(DomainModel):
    """One finding's part in a player's value."""

    criterion: str
    points_change: float
    games: float | None
    spread: float
    upside: float
    summary: str
    evidence: tuple[str, ...]


class PlayerValue(DomainModel):
    player_id: str
    name: str
    position: Position | None
    base_points: float
    games: float
    """Expected games, out of 17."""
    points_change: float
    """Change to points from the findings, as a share, after the clip."""
    clipped: bool
    """True if the findings asked for a bigger change than the clip allows."""
    adjusted_points: float
    spread_points: float
    upside_points: float
    replacement_points: float
    over_replacement: float
    """Adjusted points over the position's replacement level."""
    value: float
    """Risk-adjusted value over replacement: what the board is ranked by."""
    reasons: tuple[Reason, ...] = ()
    """The findings that changed anything, for showing why."""


class ValueBoard(DomainModel):
    players: tuple[PlayerValue, ...]
    """Best value first."""
    replacement: dict[Position, float]
    starters: dict[Position, int]
    """How many players of each position the open starting slots take."""
    waiver: dict[Position, float] = Field(default_factory=dict)
    """Waiver-level points per position: the best player nobody would roster once the
    open bench spots are filled too (the same as ``replacement`` without a bench)."""
    unweighted_criteria: tuple[str, ...] = ()
    """Criteria whose change to points did not count because they have no weight."""
    findings_without_a_player: int = 0
    """Findings about players that have no baseline here (not valued, not hidden)."""

    def by_id(self) -> dict[str, PlayerValue]:
        return {player.player_id: player for player in self.players}


@dataclass(frozen=True)
class Adjusted:
    """A player's baseline after the findings, in points."""

    baseline: Baseline
    adjustment: Adjustment
    points: float

    @property
    def spread_points(self) -> float:
        return abs(self.points) * self.adjustment.spread

    @property
    def upside_points(self) -> float:
        return abs(self.points) * self.adjustment.upside


def adjust(
    baselines: Sequence[Baseline],
    findings: Iterable[Finding],
    combining: CombineSettings | None = None,
) -> tuple[dict[str, Adjusted], int]:
    """Every baseline after its findings, by player id, and how many findings were about
    players with no baseline here. This part does not depend on the league's lineup or
    on the state of a draft, so it also covers players who are already on a team."""
    if len(baselines) > MAX_PLAYERS:
        raise ValueError(f"more than {MAX_PLAYERS} players")
    known: dict[str, Baseline] = {}
    for baseline in baselines:
        if baseline.player_id in known:
            raise ValueError(f"two baselines for {baseline.player_id}")
        known[baseline.player_id] = baseline
    per_player: dict[str, list[Finding]] = {}
    stray = 0
    for finding in findings:
        if finding.player_id in known:
            per_player.setdefault(finding.player_id, []).append(finding)
        else:
            stray += 1
    adjusted: dict[str, Adjusted] = {}
    for baseline in baselines:
        adjustment = combine(per_player.get(baseline.player_id, ()), combining)
        adjusted[baseline.player_id] = Adjusted(
            baseline=baseline, adjustment=adjustment, points=baseline.points * adjustment.factor
        )
    return adjusted, stray


def value_board(
    baselines: Sequence[Baseline],
    findings: Iterable[Finding],
    demand: Demand,
    *,
    available: Collection[str] | None = None,
    combining: CombineSettings | None = None,
    settings: ValueSettings | None = None,
) -> ValueBoard:
    """Value every player in ``baselines`` (or only those in ``available``).

    ``demand`` and ``available`` describe the moment: before a draft, every lineup slot
    and every player; during one, the open slots and the players still on the board.
    """
    settings = settings or ValueSettings()
    everyone, stray = adjust(baselines, findings, combining)
    wanted = [
        everyone[b.player_id] for b in baselines if available is None or b.player_id in available
    ]
    unweighted: set[str] = set()
    for one in wanted:
        unweighted.update(one.adjustment.unweighted)
    levels = replacement_levels(((one.baseline.position, one.points) for one in wanted), demand)
    players = []
    for one in wanted:
        baseline, adjustment, points = one.baseline, one.adjustment, one.points
        spread = one.spread_points
        upside = one.upside_points
        replacement = levels.of(baseline.position)
        over = points - replacement
        players.append(
            PlayerValue(
                player_id=baseline.player_id,
                name=baseline.name,
                position=baseline.position,
                base_points=baseline.points,
                games=adjustment.games,
                points_change=adjustment.points_change,
                clipped=adjustment.clipped,
                adjusted_points=points,
                spread_points=spread,
                upside_points=upside,
                replacement_points=replacement,
                over_replacement=over,
                value=over - settings.risk_aversion * spread + settings.upside_appetite * upside,
                reasons=tuple(
                    Reason(
                        criterion=effect.criterion,
                        points_change=effect.points_change,
                        games=effect.games,
                        spread=effect.spread,
                        upside=effect.upside,
                        summary=effect.summary,
                        evidence=effect.evidence,
                    )
                    for effect in adjustment.effects
                    if effect.moves_anything
                ),
            )
        )
    players.sort(key=lambda p: (-p.value, -p.adjusted_points, p.player_id))
    return ValueBoard(
        players=tuple(players),
        replacement=dict(levels.points),
        starters=dict(levels.starters),
        waiver=dict(levels.waiver),
        unweighted_criteria=tuple(sorted(unweighted)),
        findings_without_a_player=stray,
    )
