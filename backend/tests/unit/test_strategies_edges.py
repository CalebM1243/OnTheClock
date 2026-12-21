"""The strategies file's checks at their exact edges: an interval touching 0, a value on
its interval's end, the field bounds, and each ranking rule on its own."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from ontheclock.showcase import Interval
from ontheclock.showcase.strategies import (
    SeasonResult,
    Strategies,
    Strategy,
    Verdict,
    verdict_of,
)


def _season(low: float, value: float, high: float, **more: Any) -> SeasonResult:
    fields: dict[str, Any] = {
        "season": "2025",
        "seats": 100,
        "weeks": 17,
        "points": Interval(value=value, low=low, high=high),
        "playoffs": Interval(value=0.0, low=-1.0, high=1.0),
    } | more
    return SeasonResult(**fields)


def _strategy(id_: str, verdict: Verdict, *results: SeasonResult, **more: Any) -> Strategy:
    return Strategy(
        id=id_, name=id_.upper(), rule="r", finding="f", verdict=verdict, results=results, **more
    )


def _page(*strategies: Strategy) -> Strategies:
    return Strategies(updated="2026-12-01", method="m", source="s", strategies=strategies)


def test_an_interval_touching_zero_does_not_tell_the_strategy_apart() -> None:
    assert verdict_of((_season(0.0, 2.0, 4.0),)) is Verdict.NOISE
    assert verdict_of((_season(-4.0, -2.0, 0.0),)) is Verdict.NOISE
    assert verdict_of((_season(0.01, 2.0, 4.0),)) is Verdict.HELPS
    assert verdict_of((_season(-4.0, -2.0, -0.01),)) is Verdict.HURTS


def test_a_value_may_sit_on_either_end_of_its_interval() -> None:
    assert _season(1.0, 1.0, 3.0).points.value == 1.0
    assert _season(1.0, 3.0, 3.0).points.value == 3.0
    playoffs = Interval(value=-1.0, low=-1.0, high=-1.0)
    assert _season(1.0, 2.0, 3.0, playoffs=playoffs).playoffs == playoffs
    with pytest.raises(ValidationError, match="hold its value"):
        _season(1.0, 2.0, 3.0, playoffs=Interval(value=2.0, low=-1.0, high=1.0))


@pytest.mark.parametrize(
    ("field", "good", "bad"),
    [("seats", 1, 0), ("weeks", 1, 0), ("weeks", 18, 19)],
)
def test_season_bounds(field: str, good: int, bad: int) -> None:
    assert getattr(_season(1, 2, 3, **{field: good}), field) == good
    with pytest.raises(ValidationError):
        _season(1, 2, 3, **{field: bad})


def test_name_and_evidence_lengths() -> None:
    ok = Strategy(
        id="x", name="N" * 60, rule="r", finding="f", verdict=Verdict.NOISE, evidence="E" * 200
    )
    assert (len(ok.name), len(ok.evidence or "")) == (60, 200)
    with pytest.raises(ValidationError):
        Strategy(id="x", name="N" * 61, rule="r", finding="f", verdict=Verdict.NOISE, evidence="E")
    with pytest.raises(ValidationError):
        Strategy(id="x", name="N", rule="r", finding="f", verdict=Verdict.NOISE, evidence="E" * 201)


def test_a_page_needs_a_strategy() -> None:
    assert len(_page(_strategy("a", Verdict.PENDING)).strategies) == 1
    with pytest.raises(ValidationError):
        _page()


def test_a_strategy_listed_twice_is_refused() -> None:
    with pytest.raises(ValidationError, match="listed twice"):
        _page(_strategy("a", Verdict.PENDING), _strategy("a", Verdict.PENDING))


def test_a_pending_strategy_before_a_measured_one_is_refused() -> None:
    helps = _strategy("b", Verdict.HELPS, _season(1, 2, 3))
    with pytest.raises(ValidationError, match="pending strategies go last"):
        _page(_strategy("a", Verdict.PENDING), helps)
    assert [s.id for s in _page(helps, _strategy("a", Verdict.PENDING)).strategies] == ["b", "a"]


def test_measured_strategies_go_best_mean_first() -> None:
    better = _strategy("b", Verdict.HELPS, _season(1, 5, 9))
    worse = _strategy("w", Verdict.HELPS, _season(1, 2, 3))
    with pytest.raises(ValidationError, match="best mean points first"):
        _page(worse, better)
    assert [s.id for s in _page(better, worse).strategies] == ["b", "w"]
