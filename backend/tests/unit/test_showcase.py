"""The stats page's data: it agrees with docs/SCOREBOARD.md and its sources, and the
route is closed or open as the setting says."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.web import DASHBOARD_CSP
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.showcase import Interval, Scoreboard, SeasonRate, load_scoreboard

REPO = Path(__file__).resolve().parents[3]
SCOREBOARD_MD = REPO / "docs" / "SCOREBOARD.md"
TOKEN = "stats-token-0123456789-abcdefghijklmnop"


def _flat(text: str) -> str:
    """Whitespace and markdown emphasis aside, so a wrapped line still matches."""
    return re.sub(r"\s+", " ", text.replace("**", "")).strip()


def _signed(value: float) -> str:
    return f"{value:+.0f}"


def _interval(interval: Interval) -> str:
    return f"{_signed(interval.value)} [{_signed(interval.low)}, {_signed(interval.high)}]"


def _pct(share: float) -> str:
    return f"{share * 100:.1f}".rstrip("0").rstrip(".") + "%"


def _pct1(share: float) -> str:
    return f"{share * 100:.1f}%"


def _md_rows() -> list[list[str]]:
    """Every markdown table row of the scoreboard, as cells (emphasis stripped)."""
    rows = []
    for line in SCOREBOARD_MD.read_text("utf-8").splitlines():
        if line.startswith("|") and not line.startswith("| ---"):
            rows.append([_flat(cell) for cell in line.strip("|").split("|")])
    return rows


def _row_starting(*cells: str) -> list[str]:
    matches = [row for row in _md_rows() if row[: len(cells)] == list(cells)]
    assert len(matches) == 1, f"no single scoreboard row starts with {cells}"
    return matches[0]


@pytest.fixture(scope="module")
def board() -> Scoreboard:
    return load_scoreboard()


def test_the_file_is_read_and_checked(board: Scoreboard) -> None:
    assert board.edge.rows
    assert board.prediction.rows
    assert board.speed.rows


def test_it_is_from_the_scoreboards_commit(board: Scoreboard) -> None:
    text = SCOREBOARD_MD.read_text("utf-8")
    assert f"Last updated {board.updated}, main at {board.commit}" in text


def test_edge_rows_match_the_scoreboard(board: Scoreboard) -> None:
    for row in board.edge.rows:
        md = _row_starting(f"{row.season}, {row.scope}")
        assert md[1:] == [
            f"{row.drafts:,}",
            f"{row.seats:,}",
            _interval(row.with_odds),
            _interval(row.without_odds),
            _pct(row.better_seat),
            f"{_pct1(row.first_place_advice)} vs {_pct1(row.first_place_manager)}",
        ]
        ranges = _row_starting(f"{row.season}, any season")
        assert ranges[1:] == [
            _interval(row.with_odds_any_season),
            _interval(row.without_odds_any_season),
        ]
        for narrow, wide in (
            (row.with_odds, row.with_odds_any_season),
            (row.without_odds, row.without_odds_any_season),
        ):
            assert wide.value == narrow.value
            assert wide.low <= narrow.low <= narrow.high <= wide.high
        assert row.with_odds.low <= row.with_odds.value <= row.with_odds.high
        assert row.without_odds.low <= row.without_odds.value <= row.without_odds.high


def _rate(rate: SeasonRate) -> str:
    gain = (rate.advice - rate.manager) * 100
    return (
        f"{_pct1(rate.advice)} vs {_pct1(rate.manager)}"
        f" ({gain:+.1f} [{rate.low * 100:+.1f}, {rate.high * 100:+.1f}])"
    )


def test_head_to_head_rows_match_the_scoreboard(board: Scoreboard) -> None:
    assert board.seasons is not None
    for row in board.seasons.rows:
        md = _row_starting(f"{row.season}, {row.scope}")
        assert md[1:] == [
            f"{row.drafts:,}",
            f"{row.seats:,}",
            _rate(row.win_rate),
            _rate(row.playoffs),
            _rate(row.title),
            f"{_pct1(row.chance_playoffs)}, {_pct1(row.chance_title)}",
        ]
        assert f"{row.regular_weeks} + {row.playoff_weeks} weeks" in row.scope


def _rival(headroom: float | None) -> str:
    return "measured per price band" if headroom is None else f"{headroom:.0%} over the price"


def test_auction_rows_match_the_scoreboard(board: Scoreboard) -> None:
    assert board.auction is not None
    for row in board.auction.rows:
        md = _row_starting(f"{row.season}, {row.scope}")
        assert md[1:] == [
            f"{row.auctions:,}",
            f"{row.seats:,}",
            _rival(row.headroom),
            _interval(row.points),
            _pct(row.better_seat),
            _rate(row.playoffs),
            _rate(row.title),
        ]
        assert row.points.low <= row.points.value <= row.points.high
    assert any(row.headroom is None for row in board.auction.rows)


def test_a_head_to_head_interval_must_hold_its_difference() -> None:
    with pytest.raises(ValueError, match="hold the difference"):
        SeasonRate(advice=0.2, manager=0.1, low=-0.05, high=0.05)
    assert SeasonRate(advice=0.2, manager=0.1, low=0.05, high=0.15).advice == 0.2


def test_prediction_rows_match_the_scoreboard(board: Scoreboard) -> None:
    table = board.prediction
    for row in board.prediction.rows:
        for name, scores in ((table.baseline_name, row.baseline), (None, row.model)):
            cells = [
                f"{row.picks:,}",
                f"{scores.log_loss:.3f}",
                _pct1(scores.top1),
                _pct1(scores.top5),
                f"{scores.brier:.4f}",
            ]
            if name is not None:
                md = _row_starting(name, row.tested_on)
            else:
                md = _row_starting(
                    f"{table.model_name}, trained on {row.trained_on}", row.tested_on
                )
            assert md[2:] == cells


def test_speed_rows_match_the_scoreboard(board: Scoreboard) -> None:
    text = _flat(SCOREBOARD_MD.read_text("utf-8"))
    speed = board.speed
    budgets = (
        f"budgets {speed.budget_first_seconds:g} s to the first advice, "
        f"{speed.budget_own_odds_seconds:g} s to advice on the board's own odds"
    )
    assert budgets in text
    for row in speed.rows:
        md = _row_starting(row.replay)
        assert md[1:] == [str(row.turns), f"{row.slowest:.2f} s", f"{row.slowest_own_odds:.2f} s"]
        assert row.slowest <= speed.budget_first_seconds
        assert row.slowest_own_odds <= speed.budget_own_odds_seconds


def test_every_highlight_is_backed_by_its_source(board: Scoreboard) -> None:
    for item in board.highlights:
        source = REPO / item.source
        assert source.is_file(), item.id
        assert _flat(item.quote) in _flat(source.read_text("utf-8")), item.id
    assert len({item.id for item in board.highlights}) == len(board.highlights)


def test_every_section_names_a_real_source(board: Scoreboard) -> None:
    assert board.seasons is not None
    for section in (board.edge, board.seasons, board.prediction, board.speed):
        assert (REPO / section.source).is_file()


def _client(**settings: object) -> TestClient:
    return TestClient(create_app(Settings(**{"environment": "test", **settings})))  # type: ignore[arg-type]


def test_closed_without_a_key() -> None:
    with _client(api_token=TOKEN) as client:
        answer = client.get("/api/v1/stats")
    assert answer.status_code == 401


def test_answers_with_a_key(board: Scoreboard) -> None:
    with _client(api_token=TOKEN) as client:
        answer = client.get("/api/v1/stats", headers={"Authorization": f"Bearer {TOKEN}"})
    assert answer.status_code == 200
    body = answer.json()
    assert body["edge"]["rows"][0]["withOdds"] == board.edge.rows[0].with_odds.model_dump()
    assert answer.headers["Cache-Control"] == "no-store"


def test_public_setting_opens_only_this_route() -> None:
    with _client(api_token=TOKEN, stats_public=True) as client:
        assert client.get("/api/v1/stats").status_code == 200
        assert client.get("/api/v1/sleeper/drafts/1/context").status_code == 401


def test_production_with_no_keys_stays_closed_unless_public() -> None:
    with TestClient(create_app(Settings(environment="production"))) as client:
        assert client.get("/api/v1/stats").status_code == 503
    with TestClient(create_app(Settings(environment="production", stats_public=True))) as client:
        assert client.get("/api/v1/stats").status_code == 200


def test_public_stats_still_count_against_the_request_limit() -> None:
    with _client(stats_public=True, api_requests_per_minute=2) as client:
        codes = [client.get("/api/v1/stats").status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_the_stats_page_is_served_with_the_dashboards_csp(tmp_path: Path) -> None:
    folder = tmp_path / "dashboard"
    (folder / "stats").mkdir(parents=True)
    (folder / "index.html").write_text("<!doctype html><title>panel</title>")
    (folder / "stats" / "index.html").write_text("<!doctype html><title>stats</title>")
    with _client(dashboard_dir=folder) as client:
        page = client.get("/app/stats/")
    assert page.status_code == 200
    assert "stats" in page.text
    assert page.headers["Content-Security-Policy"] == DASHBOARD_CSP
