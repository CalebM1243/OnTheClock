"""The strategies page's data: every verdict is the one its intervals give, the file
agrees with docs/STRATEGIES.md, and the route is closed or open like the stats one."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.showcase import Interval
from ontheclock.showcase.strategies import (
    SeasonResult,
    Strategies,
    Strategy,
    Verdict,
    load_strategies,
    verdict_of,
)

REPO = Path(__file__).resolve().parents[3]
DOC = REPO / "docs" / "STRATEGIES.md"
TOKEN = "strategies-token-0123456789-abcdefgh"


@pytest.fixture(scope="module")
def page() -> Strategies:
    return load_strategies()


def _season(season: str, low: float, value: float, high: float) -> SeasonResult:
    return SeasonResult(
        season=season,
        seats=100,
        weeks=17,
        points=Interval(value=value, low=low, high=high),
        playoffs=Interval(value=0.0, low=-1.0, high=1.0),
    )


def _iv(interval: Interval) -> str:
    return f"{interval.value:+.1f} [{interval.low:+.1f}, {interval.high:+.1f}]"


def _doc_rows() -> dict[str, list[str]]:
    """The doc's results table (the first table under "## Results"), by strategy name."""
    text = DOC.read_text("utf-8").split("## Results", 1)[1]
    table = text.split("\n\n")[2]
    rows = {}
    for line in table.splitlines()[2:]:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows[cells[0]] = cells[1:]
    return rows


@pytest.mark.parametrize(
    ("seasons", "verdict"),
    [
        ((), Verdict.PENDING),
        (((1, 5, 9), (2, 4, 6)), Verdict.HELPS),
        (((-9, -5, -1), (-6, -4, -2)), Verdict.HURTS),
        (((1, 5, 9), (-6, -4, -2)), Verdict.MIXED),
        (((1, 5, 9), (-2, 3, 8)), Verdict.LEANS_HELPS),
        (((-9, -5, -1), (-8, -3, 2)), Verdict.LEANS_HURTS),
        (((1, 5, 9), (-8, -3, 2)), Verdict.LEANS_HELPS),
        # late-qb's shape: clearly worse one season, a small positive value the other
        (((-6, 0.6, 7), (-14, -8, -3)), Verdict.LEANS_HURTS),
        (((-1, 0, 1), (-2, 1, 3)), Verdict.NOISE),
    ],
)
def test_verdicts_come_from_the_intervals(
    seasons: tuple[tuple[float, float, float], ...], verdict: Verdict
) -> None:
    results = tuple(_season(str(2025 + i), *s) for i, s in enumerate(seasons))
    assert verdict_of(results) is verdict


def test_a_hand_written_verdict_that_disagrees_is_refused() -> None:
    with pytest.raises(ValidationError, match="intervals say"):
        Strategy(
            id="x",
            name="X",
            rule="r",
            finding="f",
            verdict=Verdict.HELPS,
            results=(_season("2025", -1, 0, 1), _season("2026", -1, 0, 1)),
        )


def test_pending_has_no_results_and_measured_has_some() -> None:
    with pytest.raises(ValidationError, match="pending"):
        Strategy(
            id="x",
            name="X",
            rule="r",
            finding="f",
            verdict=Verdict.PENDING,
            results=(_season("2025", 1, 2, 3),),
        )
    with pytest.raises(ValidationError, match="needs its results or evidence"):
        Strategy(id="x", name="X", rule="r", finding="f", verdict=Verdict.NOISE)


def test_a_strategy_measured_elsewhere_names_its_evidence() -> None:
    elsewhere = Strategy(
        id="x", name="X", rule="r", finding="f", verdict=Verdict.TOO_SMALL, evidence="Issue #1"
    )
    assert elsewhere.mean_points == 0
    with pytest.raises(ValidationError, match="noise or too-small"):
        Strategy(id="x", name="X", rule="r", finding="f", verdict=Verdict.HELPS, evidence="#1")
    with pytest.raises(ValidationError, match="comes from the intervals"):
        Strategy(
            id="x",
            name="X",
            rule="r",
            finding="f",
            verdict=Verdict.TOO_SMALL,
            results=(_season("2025", -1, 0, 1),),
        )


def test_an_interval_must_hold_its_value() -> None:
    with pytest.raises(ValidationError, match="hold its value"):
        _season("2025", 1, 0, 2)


def test_with_odds_is_what_the_verdict_reads() -> None:
    strategy = Strategy(
        id="x",
        name="X",
        rule="r",
        finding="f",
        verdict=Verdict.HELPS,
        results=(_season("2025", -1, 0, 1),),
        with_odds=(_season("2025", 1, 2, 3),),
    )
    assert strategy.mean_points == 2


def test_the_file_is_ranked_with_pending_last(page: Strategies) -> None:
    measured = [s for s in page.strategies if s.verdict is not Verdict.PENDING]
    assert measured
    assert [s.mean_points for s in measured] == sorted(
        (s.mean_points for s in measured), reverse=True
    )
    assert all(s.verdict is Verdict.PENDING for s in page.strategies[len(measured) :])


def test_the_ranking_rule_is_enforced(page: Strategies) -> None:
    flipped = page.model_copy(update={"strategies": tuple(reversed(page.strategies))})
    with pytest.raises(ValidationError):
        Strategies.model_validate(flipped.model_dump(by_alias=True))


def test_the_doc_table_matches_the_file(page: Strategies) -> None:
    rows = _doc_rows()
    assert list(rows) == [s.name for s in page.strategies]
    for strategy in page.strategies:
        cells = rows[strategy.name]
        assert cells[0] == strategy.verdict.value
        shown = {r.season: r for r in strategy.with_odds or strategy.results}
        if not strategy.results:
            assert not any(cells[1:])
            continue
        expected: list[str] = []
        for season in ("2025", "2026"):
            # a strategy measured in one season (the waiver one) leaves the other's cells empty
            expected += (
                [_iv(shown[season].points), _iv(shown[season].playoffs)]
                if season in shown
                else ["", ""]
            )
        assert cells[1:] == expected


def test_the_doc_is_from_the_files_date(page: Strategies) -> None:
    assert f"Last updated {page.updated}." in DOC.read_text("utf-8")
    assert re.fullmatch(r"docs/STRATEGIES\.md", page.source)


def _client(**settings: object) -> TestClient:
    return TestClient(create_app(Settings(**{"environment": "test", **settings})))  # type: ignore[arg-type]


def test_closed_without_a_key() -> None:
    with _client(api_token=TOKEN) as client:
        assert client.get("/api/v1/strategies").status_code == 401


def test_answers_with_a_key(page: Strategies) -> None:
    with _client(api_token=TOKEN) as client:
        answer = client.get("/api/v1/strategies", headers={"Authorization": f"Bearer {TOKEN}"})
    assert answer.status_code == 200
    body = answer.json()
    assert [s["id"] for s in body["strategies"]] == [s.id for s in page.strategies]
    assert answer.headers["Cache-Control"] == "no-store"


def test_the_public_setting_opens_it_too() -> None:
    with _client(api_token=TOKEN, stats_public=True) as client:
        assert client.get("/api/v1/strategies").status_code == 200
        assert client.get("/api/v1/sleeper/drafts/1/context").status_code == 401


def test_the_strategies_page_is_served(tmp_path: Path) -> None:
    folder = tmp_path / "dashboard"
    (folder / "strategies").mkdir(parents=True)
    (folder / "index.html").write_text("<!doctype html><title>panel</title>")
    (folder / "strategies" / "index.html").write_text("<!doctype html><title>strategies</title>")
    with _client(dashboard_dir=folder) as client:
        page = client.get("/app/strategies/")
    assert page.status_code == 200
    assert "strategies" in page.text
