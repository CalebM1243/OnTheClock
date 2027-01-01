"""The trade chart (issue #2237): one value for every player, from the trade check's own."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI

from ontheclock.domain.enums import Position
from ontheclock.trades.chart import SHOWN, ChartCopies, chart
from ontheclock.trades.no_league import Read, free_worths
from tests.conftest import FakeSleeperAPI
from tests.unit.test_trade_check import _players, _read
from tests.unit.test_trades_api import LEAGUE, _api, league

__all__ = ["league"]  # the Sleeper fixture, used by name

URL = "/api/v1/trade-chart"


def test_the_best_is_100_a_free_pickup_is_0_and_none_is_below() -> None:
    made = chart(12, _read())
    values = list(made.values.values())
    assert values[0] == 100
    assert values == sorted(values, reverse=True)
    assert min(values) >= 0
    assert len(values) == SHOWN
    everyone, _ = free_worths(12, _read())
    assert min(everyone.values()) == 0
    positions = {_read().players[p].position for p in everyone}
    assert positions == {Position.QB, Position.RB, Position.WR, Position.TE}


def test_the_order_is_the_trade_checks_own() -> None:
    worths, _ = free_worths(12, _read())
    made = chart(12, _read())
    assert list(made.values) == sorted(worths, key=lambda p: (-worths[p], p))[:SHOWN]


@pytest.mark.parametrize("week", [1, 16])
def test_the_first_and_the_last_week(week: int) -> None:
    made = chart(12, Read(week, _players(), None, None))
    assert max(made.values.values()) == 100
    assert made.weeks_counted >= 1


def test_nobody_to_chart() -> None:
    assert chart(12, Read(9, {}, None, None)).values == {}


def test_a_copy_is_the_weeks_first_numbers_and_survives_a_restart(tmp_path: Path) -> None:
    copies = ChartCopies(tmp_path / "copies.json")
    copies.keep("2026", 9, "ppr-12", {"a": 50})
    copies.keep("2026", 9, "ppr-12", {"a": 70})
    again = ChartCopies(tmp_path / "copies.json")
    assert again.get("2026", 9, "ppr-12") == {"a": 50}
    assert again.get("2026", 8, "ppr-12") is None


def test_only_the_last_weeks_of_this_season_are_kept() -> None:
    copies = ChartCopies()
    copies.keep("2025", 16, "ppr-12", {"a": 1})
    for week in range(1, 7):
        copies.keep("2026", week, "ppr-12", {"a": week})
    assert copies.get("2025", 16, "ppr-12") is None
    assert [week for week in range(1, 7) if copies.get("2026", week, "ppr-12")] == [4, 5, 6]


@pytest.mark.parametrize("text", ["not json", "[]", '{"a": 1}', '{"2026/x/ppr": {"a": 1}}'])
def test_a_damaged_file_means_no_copies(tmp_path: Path, text: str) -> None:
    path = tmp_path / "copies.json"
    path.write_text(text, encoding="utf-8")
    assert ChartCopies(path).get("2026", 9, "ppr-12") is None


def test_the_route_gives_the_chart_and_the_change(league: FakeSleeperAPI) -> None:
    with _api() as api:
        first = api.get(URL, params={"teams": 4})
        assert first.status_code == 200, first.text
        out = first.json()
        assert (out["week"], out["late"]) == (9, False)
        assert out["players"][0]["value"] == 100
        assert all(p["change"] is None and p["mine"] is False for p in out["players"])
        best = out["players"][0]["playerId"]
        assert isinstance(api.app, FastAPI)
        api.app.state.trade_chart_copies.keep("2026", 8, "ppr-12", {best: 90})
        again = api.get(URL, params={"teams": 4}).json()
        assert all(p["change"] is None for p in again["players"])  # another shape's copy
        api.app.state.trade_chart_copies.keep("2026", 8, "ppr-10", {best: 90})
        ten = api.get(URL, params={"teams": 10}).json()
    changed = {
        p["playerId"]: (p["value"], p["change"]) for p in ten["players"] if p["change"] is not None
    }
    assert list(changed) == [best]
    assert changed[best][1] == changed[best][0] - 90


def test_your_own_players_are_marked(league: FakeSleeperAPI) -> None:
    with _api() as api:
        found = api.get(URL, params={"teams": 4, "leagueId": LEAGUE, "user": "me_user"}).json()
        stranger = api.get(URL, params={"teams": 4, "leagueId": LEAGUE, "user": "nobody"}).json()
    assert {p["playerId"] for p in found["players"] if p["mine"]} == {"q1", "r1", "w1"}
    assert not any(p["mine"] for p in stranger["players"])


def test_the_route_is_closed_outside_the_season(league: FakeSleeperAPI) -> None:
    for state, words in (
        ({"season": "2026", "season_type": "pre", "week": 1}, "opens with week 1"),
        ({"season": "2027", "season_type": "off", "week": 0}, "opens with week 1"),
        ({"season": "2026", "season_type": "regular", "week": 17}, "has ended for this season"),
        ({"season": "2026", "season_type": "post", "week": 2}, "has ended for this season"),
    ):
        league.responses["/state/nfl"] = state
        with _api() as api:
            found = api.get(URL)
        assert (found.status_code, words in found.json()["detail"]) == (409, True)


@pytest.mark.parametrize("scoring", ["ppr", "half", "std"])
def test_every_scoring_answers(league: FakeSleeperAPI, scoring: str) -> None:
    with _api() as api:
        found = api.get(URL, params={"scoring": scoring, "teams": 4})
    assert found.status_code == 200, found.text
