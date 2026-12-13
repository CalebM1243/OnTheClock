"""The numbers the stats page shows, and where each one comes from.

``scoreboard.json`` next to this file is the page's only data. It holds the headline
numbers of ``docs/SCOREBOARD.md`` (advice edge, pick prediction, advice speed) and a
few highlights from other measured sources, each with the exact sentence of its
source that backs it. Update it in the same PR as the scoreboard: a unit test
(``tests/unit/test_showcase.py``) fails when the two disagree, or when a highlight's
sentence is no longer in its source.

The file is read and checked once, when the server starts, so a broken file stops a
deploy instead of breaking the page.
"""

from __future__ import annotations

import json
from functools import cache
from importlib import resources

from pydantic import Field

from ontheclock.domain.models import DomainModel

__all__ = [
    "EdgeRow",
    "Highlight",
    "Interval",
    "PredictionRow",
    "Scoreboard",
    "SpeedRow",
    "load_scoreboard",
]

Share = float
"""A share from 0 to 1 (shown as a percent)."""


class Interval(DomainModel):
    """A measured value with its 95% interval."""

    value: float
    low: float
    high: float


class EdgeRow(DomainModel):
    season: str
    scope: str
    weeks: int = Field(ge=1, le=18)
    drafts: int = Field(ge=1)
    seats: int = Field(ge=1)
    with_odds: Interval
    without_odds: Interval
    better_seat: Share = Field(ge=0, le=1)
    first_place_advice: Share = Field(ge=0, le=1)
    first_place_manager: Share = Field(ge=0, le=1)


class Edge(DomainModel):
    meaning: str
    source: str
    rows: tuple[EdgeRow, ...] = Field(min_length=1)
    notes: tuple[str, ...] = ()


class PredictionScores(DomainModel):
    log_loss: float = Field(gt=0)
    top1: Share = Field(ge=0, le=1)
    top5: Share = Field(ge=0, le=1)
    brier: float = Field(ge=0, le=1)


class PredictionRow(DomainModel):
    tested_on: str
    trained_on: str
    picks: int = Field(ge=1)
    model: PredictionScores
    baseline: PredictionScores


class Prediction(DomainModel):
    meaning: str
    source: str
    model_name: str
    baseline_name: str
    rows: tuple[PredictionRow, ...] = Field(min_length=1)


class SpeedRow(DomainModel):
    replay: str
    turns: int = Field(ge=1)
    slowest: float = Field(gt=0)
    slowest_own_odds: float = Field(gt=0)


class Speed(DomainModel):
    meaning: str
    source: str
    budget_first_seconds: float = Field(gt=0)
    budget_own_odds_seconds: float = Field(gt=0)
    measured: str
    rows: tuple[SpeedRow, ...] = Field(min_length=1)


class Highlight(DomainModel):
    id: str = Field(pattern=r"^[a-z0-9-]{1,40}$")
    value: str = Field(max_length=16)
    title: str
    detail: str
    source: str
    quote: str
    """The exact words of ``source`` (whitespace aside) that back the value."""


class Scoreboard(DomainModel):
    """What ``GET /api/v1/stats`` answers."""

    updated: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    commit: str = Field(pattern=r"^[0-9a-f]{7,64}$")
    edge: Edge
    prediction: Prediction
    speed: Speed
    highlights: tuple[Highlight, ...] = ()


@cache
def load_scoreboard() -> Scoreboard:
    """The page's data, read and checked once."""
    text = resources.files(__name__).joinpath("scoreboard.json").read_text("utf-8")
    return Scoreboard.model_validate(json.loads(text))
