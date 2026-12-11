"""The record every research criterion reports, one per player.

Criteria do not grade players from 0 to 100. Each reports effects in real units: a
change to season points, expected games, how much the points could swing, and how much
better things could go. That keeps the combination arithmetic (see
:mod:`ontheclock.valuation.combine`) and lets a new criterion plug in by returning the
same record.

The field names are the cache's own (snake_case), not the camelCase the clients read:
these records are written by research jobs and read back by the combiner.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

SEASON_GAMES = 17


class Criterion(StrEnum):
    """The criteria researched first. The list can grow: a finding may name any
    criterion, and one the combiner has no weight for still acts through its games,
    spread and upside."""

    INJURY_RISK = "injury_risk"
    USAGE_ROLE = "usage_role"
    SCHEME_TEAM = "scheme_team"
    EFFICIENCY_TALENT = "efficiency_talent"
    AGE_ARC = "age_arc"
    OFF_FIELD = "off_field"
    UPSIDE = "upside_contingency"


class Finding(BaseModel):
    """One criterion's finding about one player. Unused effects are ``None``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    player_id: str = Field(min_length=1, max_length=64)
    """Our cross-platform player key, e.g. ``sleeper:4046``."""
    criterion: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    points_pct: float | None = Field(default=None, ge=-1.0, le=1.0)
    """Change to season points against what the baseline assumes: 0.08 is 8% more."""
    games_expected: float | None = Field(default=None, ge=0.0, le=SEASON_GAMES)
    """Games the player is expected to play, out of 17."""
    spread_pct: float | None = Field(default=None, ge=0.0, le=1.0)
    """Extra uncertainty, as a share of the player's points (one standard deviation)."""
    upside_pct: float | None = Field(default=None, ge=0.0, le=2.0)
    """How much better the season could be if things break right, as a share of points.
    It is not part of the expected points."""
    confidence: float = Field(ge=0.0, le=1.0)
    """How well the evidence supports the finding. It shrinks the effects towards
    "no change" when the evidence is thin."""
    summary: str = Field(default="", max_length=600)
    evidence: tuple[str, ...] = Field(default=(), max_length=20)
    """Links to what the finding rests on."""
    as_of: date

    @property
    def moves_anything(self) -> bool:
        """True if the finding changes the player's numbers at all."""
        return self.confidence > 0 and any(
            (
                self.points_pct,
                self.spread_pct,
                self.upside_pct,
                self.games_expected is not None and self.games_expected < SEASON_GAMES,
            )
        )
