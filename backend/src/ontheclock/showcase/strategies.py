"""The strategies page's data: draft strategies tested on real drafts.

``strategies.json`` next to this file is the page's only data. Each strategy is a
forced change to the advice (for example "no running back in the first four rounds"),
replayed in real drafts against the real other teams and scored on real weekly
points (``docs/STRATEGIES.md`` says how). Each season's result is the strategy's
team minus the advice's team, seat by seat, with a 95% interval.

A strategy's verdict is not written by hand: it must be the one its intervals give
(:func:`verdict_of`), and the loader refuses a file where they disagree. A strategy
still waiting for data is ``pending`` and carries no results. To add a strategy, add
an entry to the file and a row to the doc's table: ``tests/unit/test_strategies.py``
fails when the two disagree.

The file is read and checked once, when the server starts, so a broken file stops a
deploy instead of breaking the page.
"""

from __future__ import annotations

import json
from enum import StrEnum
from functools import cache
from importlib import resources

from pydantic import Field, model_validator

from ontheclock.domain.models import DomainModel
from ontheclock.showcase import Interval

__all__ = [
    "SeasonResult",
    "Strategies",
    "Strategy",
    "Verdict",
    "load_strategies",
    "verdict_of",
]


class Verdict(StrEnum):
    HELPS = "helps"
    """Its points interval is above 0 in every season."""
    HURTS = "hurts"
    """Below 0 in every season."""
    LEANS_HELPS = "leans-helps"
    """Above 0 in some season, the others' intervals hold 0 but their gain is above 0."""
    LEANS_HURTS = "leans-hurts"
    MIXED = "mixed"
    """Clearly better in one season and clearly worse in another."""
    NOISE = "noise"
    """No season tells it apart from the advice."""
    TOO_SMALL = "too-small"
    """Measured another way (see :attr:`Strategy.evidence`): real, but too small to
    change a draft."""
    PENDING = "pending"
    """Not measured yet."""


class SeasonResult(DomainModel):
    season: str = Field(pattern=r"^\d{4}$")
    seats: int = Field(ge=1)
    weeks: int = Field(ge=1, le=18)
    points: Interval
    """Season points of the strategy's team minus the advice's."""
    playoffs: Interval
    """Playoff rate of the strategy's team minus the advice's, in percentage points."""

    @model_validator(mode="after")
    def _intervals_hold_their_values(self) -> SeasonResult:
        for interval in (self.points, self.playoffs):
            if not interval.low <= interval.value <= interval.high:
                raise ValueError("an interval must hold its value")
        return self


def _sign(result: SeasonResult) -> int:
    """1 if the season's points interval is above 0, -1 if below, else 0."""
    if result.points.low > 0:
        return 1
    if result.points.high < 0:
        return -1
    return 0


def verdict_of(results: tuple[SeasonResult, ...]) -> Verdict:
    """The verdict the seasons' points intervals give (see :class:`Verdict`)."""
    if not results:
        return Verdict.PENDING
    signs = {_sign(result) for result in results}
    if signs == {1}:
        return Verdict.HELPS
    if signs == {-1}:
        return Verdict.HURTS
    if {1, -1} <= signs:
        return Verdict.MIXED
    clear = 1 if 1 in signs else -1 if -1 in signs else 0
    if clear and all((result.points.value > 0) == (clear > 0) for result in results):
        return Verdict.LEANS_HELPS if clear > 0 else Verdict.LEANS_HURTS
    return Verdict.NOISE


class Strategy(DomainModel):
    id: str = Field(pattern=r"^[a-z0-9-]{1,40}$")
    name: str = Field(max_length=60)
    rule: str
    """What the forced change does, in a sentence."""
    verdict: Verdict
    finding: str
    """What the data says, in plain words."""
    results: tuple[SeasonResult, ...] = ()
    """The test as run against the advice without pick odds (every strategy has one)."""
    with_odds: tuple[SeasonResult, ...] = ()
    """The same test against the full advice with pick odds, where it was run."""
    evidence: str | None = Field(default=None, max_length=200)
    """For a strategy measured some other way than the forced-draft test (no
    ``results``): where its numbers are, such as an issue. Its verdict is then
    ``noise`` or ``too-small``, read from that source."""

    @model_validator(mode="after")
    def _verdict_is_the_datas(self) -> Strategy:
        if self.verdict is Verdict.PENDING:
            if self.results or self.with_odds:
                raise ValueError(f"{self.id}: a pending strategy has no results yet")
            return self
        if not self.results:
            if self.with_odds or not self.evidence:
                raise ValueError(f"{self.id}: a measured strategy needs its results or evidence")
            if self.verdict not in (Verdict.NOISE, Verdict.TOO_SMALL):
                raise ValueError(f"{self.id}: without results the verdict is noise or too-small")
            return self
        if self.verdict is Verdict.TOO_SMALL:
            raise ValueError(f"{self.id}: with results the verdict comes from the intervals")
        shown = self.with_odds or self.results
        if self.verdict is not verdict_of(shown):
            raise ValueError(
                f"{self.id}: verdict {self.verdict} but the intervals say {verdict_of(shown)}"
            )
        return self

    @property
    def mean_points(self) -> float:
        """Mean over seasons of the shown result's points (0 without results)."""
        shown = self.with_odds or self.results
        return sum(r.points.value for r in shown) / len(shown) if shown else 0.0


class Strategies(DomainModel):
    """What ``GET /api/v1/strategies`` answers."""

    updated: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    method: str
    """How every strategy was tested, in a short paragraph."""
    source: str
    strategies: tuple[Strategy, ...] = Field(min_length=1)
    """Best mean points first; pending ones last."""

    @model_validator(mode="after")
    def _ranked_and_unique(self) -> Strategies:
        ids = [s.id for s in self.strategies]
        if len(set(ids)) != len(ids):
            raise ValueError("a strategy is listed twice")
        measured = [s for s in self.strategies if s.verdict is not Verdict.PENDING]
        if self.strategies[: len(measured)] != tuple(measured):
            raise ValueError("pending strategies go last")
        means = [s.mean_points for s in measured]
        if means != sorted(means, reverse=True):
            raise ValueError("measured strategies go best mean points first")
        return self


@cache
def load_strategies() -> Strategies:
    """The page's data, read and checked once."""
    text = resources.files(__package__).joinpath("strategies.json").read_text("utf-8")
    return Strategies.model_validate(json.loads(text))
