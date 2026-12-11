"""Findings into one adjustment per player.

::

    adjusted = base x games / 17 x (1 + clip(sum over criteria of w x confidence x pct))

* **Points.** Each weighted criterion's change to points counts by its weight and by the
  finding's confidence; the total is clipped (25% either way by default), so one
  excited finding can't move a player three rounds.
* **Games.** The most pessimistic games estimate is used, not the product of all of
  them, so an injury and a suspension that describe the same missed time are not counted
  twice. Confidence pulls an estimate back towards a full season.
* **Spread.** Independent sources of uncertainty add in quadrature. Confidence does not
  shrink spread: thin evidence is no reason to call a player safer.
* **Upside.** Added up (each shrunk by its confidence) and capped. It never enters the
  expected points.

When a player has two findings from the same criterion, the newest one counts; of two
with the same date, the more confident one. The result never depends on the order the
findings arrive in.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from types import MappingProxyType

from ontheclock.valuation.findings import SEASON_GAMES, Criterion, Finding

DEFAULT_WEIGHTS: Mapping[str, float] = MappingProxyType(
    {
        Criterion.USAGE_ROLE.value: 1.0,
        Criterion.SCHEME_TEAM.value: 0.6,
        Criterion.EFFICIENCY_TALENT.value: 0.5,
        Criterion.AGE_ARC.value: 0.4,
    }
)
"""How much each criterion's change to points counts. Starting guesses from the design,
to be tuned by backtesting. Injury, off-field and upside findings have no weight: they
act through games, spread and upside."""


@dataclass(frozen=True)
class CombineSettings:
    weights: Mapping[str, float] = DEFAULT_WEIGHTS
    max_points_change: float = 0.25
    max_upside: float = 1.0

    def __post_init__(self) -> None:
        if not 0 <= self.max_points_change <= 1:
            raise ValueError("max_points_change must be between 0 and 1")
        if self.max_upside < 0:
            raise ValueError("max_upside must be >= 0")
        for criterion, weight in self.weights.items():
            if not math.isfinite(weight) or weight < 0:
                raise ValueError(f"weight for {criterion} must be a number >= 0")


@dataclass(frozen=True)
class Effect:
    """What one finding did to one player, for showing the reason behind a value."""

    criterion: str
    points_change: float
    """Its share of the change to points, after weight and confidence (before the clip)."""
    games: float | None
    """Its games estimate after confidence, if it gave one."""
    spread: float
    upside: float
    summary: str
    evidence: tuple[str, ...]
    confidence: float = 1.0
    """The finding's own confidence (already applied to the effects above)."""

    @property
    def moves_anything(self) -> bool:
        short = self.games is not None and self.games < SEASON_GAMES
        return bool(self.points_change or self.spread or self.upside or short)


@dataclass(frozen=True)
class Adjustment:
    """Everything the findings say about one player, combined."""

    games: float = float(SEASON_GAMES)
    points_change: float = 0.0
    """Change to points as a share, after the clip."""
    unclipped_points_change: float = 0.0
    spread: float = 0.0
    """One standard deviation, as a share of the adjusted points."""
    upside: float = 0.0
    """As a share of the adjusted points."""
    effects: tuple[Effect, ...] = ()
    unweighted: tuple[str, ...] = field(default=())
    """Criteria that reported a change to points but have no weight, so it did not
    count. Named so that a new criterion is never ignored without a trace."""

    @property
    def clipped(self) -> bool:
        return self.points_change != self.unclipped_points_change

    @property
    def factor(self) -> float:
        """What the baseline points are multiplied by."""
        return self.games / SEASON_GAMES * (1.0 + self.points_change)


NO_ADJUSTMENT = Adjustment()


def _precedence(finding: Finding) -> tuple[date, float, str]:
    # Newest first, then the better supported; the last part only makes the choice
    # between two findings of the same date and confidence a fixed one.
    return (finding.as_of, finding.confidence, finding.model_dump_json())


def newest_per_criterion(findings: Iterable[Finding]) -> list[Finding]:
    """One finding per criterion: the newest; on the same date the more confident one
    (and a fixed choice between two that tie on both). In criterion order. The result
    does not depend on the order the findings arrive in."""
    newest: dict[str, Finding] = {}
    for finding in findings:
        held = newest.get(finding.criterion)
        if held is None or _precedence(finding) > _precedence(held):
            newest[finding.criterion] = finding
    return [newest[criterion] for criterion in sorted(newest)]


def combine(findings: Iterable[Finding], settings: CombineSettings | None = None) -> Adjustment:
    """Combine one player's findings. All of them must be about the same player."""
    settings = settings or CombineSettings()
    findings = list(findings)
    # Checked before the newest per criterion is chosen: two players' findings on the
    # same criterion would otherwise pass as one player's old and new.
    if len({finding.player_id for finding in findings}) > 1:
        raise ValueError("findings for more than one player")
    chosen = newest_per_criterion(findings)
    if not chosen:
        return NO_ADJUSTMENT
    total = 0.0
    games = float(SEASON_GAMES)
    variance = 0.0
    upside = 0.0
    effects: list[Effect] = []
    unweighted: list[str] = []
    for finding in chosen:
        weight = settings.weights.get(finding.criterion, 0.0)
        change = weight * finding.confidence * (finding.points_pct or 0.0)
        if finding.points_pct and finding.confidence and not weight:
            unweighted.append(finding.criterion)
        own_games: float | None = None
        if finding.games_expected is not None:
            missed = SEASON_GAMES - finding.games_expected
            own_games = SEASON_GAMES - finding.confidence * missed
            games = min(games, own_games)
        spread = finding.spread_pct or 0.0
        more = finding.confidence * (finding.upside_pct or 0.0)
        total += change
        variance += spread * spread
        upside += more
        effects.append(
            Effect(
                criterion=finding.criterion,
                points_change=change,
                games=own_games,
                spread=spread,
                upside=more,
                summary=finding.summary,
                evidence=finding.evidence,
                confidence=finding.confidence,
            )
        )
    limit = settings.max_points_change
    return Adjustment(
        games=games,
        points_change=max(-limit, min(limit, total)),
        unclipped_points_change=total,
        spread=math.sqrt(variance),
        upside=min(upside, settings.max_upside),
        effects=tuple(effects),
        unweighted=tuple(unweighted),
    )
