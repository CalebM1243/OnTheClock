"""The average picks a caller may be shown (#2918), on made-up players. With the switch
``site_average_picks`` off the caller is anyone but the owner."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.board.shown_picks import Ours, ShownPicks, Theirs, match
from ontheclock.config import Settings
from ontheclock.features import FEATURES, parse_levels
from ontheclock.main import create_app
from ontheclock.sessions import advice as advice_module
from tests.conftest import FakeSleeperAPI
from tests.unit import test_api_practice as practice
from tests.unit import test_early_picks_api as early
from tests.unit import test_season_values as values_test
from tests.unit.test_api import serve_projections
from tests.unit.test_rookies_api import _rows

NOW = datetime(2027, 8, 20, 12, tzinfo=UTC)


def _answer(named: list[tuple[str, str, str, float]]) -> bytes:
    filler = [(f"Nobody {n}", "WR", "FA", 150.0 + n) for n in range(100)]
    players = [
        {"name": name, "position": position, "team": team, "adp": adp}
        for name, position, team, adp in [*named, *filler]
    ]
    return json.dumps({"status": "Success", "meta": {}, "players": players}).encode()


class _Their:
    """Their server: counts the calls, answers what it is given."""

    def __init__(self, named: list[tuple[str, str, str, float]] | None = None) -> None:
        self.calls: list[str] = []
        self.named = named or []
        self.status = 200
        self.body: bytes | None = None

    def __call__(self, url: str) -> tuple[int, bytes]:
        self.calls.append(url)
        return self.status, self.body if self.body is not None else _answer(self.named)


def test_the_switch_is_the_owners_by_default() -> None:
    assert parse_levels("")["site_average_picks"] == "owner"
    assert FEATURES["site_average_picks"].widest == "all"


def test_players_match_by_name_position_and_club() -> None:
    theirs = [
        Theirs("Sam Made Jr.", "RB", "KC", 1.5),
        Theirs("Twin Name", "WR", "DEN", 2.0),
        Theirs("Twin Name", "WR", "BUF", 3.0),
        Theirs("Same Twin", "TE", "KC", 4.0),
        Theirs("Same Twin", "TE", "KC", 5.0),
        Theirs("Denver Defense", "DEF", "DEN", 90.0),
        Theirs("Moved Man", "QB", "NYJ", 6.0),
    ]
    ours = [
        Ours("a", "Sam Made", "RB", "KC"),
        Ours("b", "Twin Name", "WR", "BUF"),
        Ours("c", "Twin Name", "WR", "MIA"),
        Ours("d", "Same Twin", "TE", "KC"),
        Ours("e", "Denver Broncos", "DEF", "DEN"),
        Ours("f", "Moved Man", "QB", "SEA"),
        Ours("g", "Not Listed", "RB", "KC"),
    ]
    assert match(theirs, ours) == {"a": 1.5, "b": 3.0, "e": 90.0, "f": 6.0}


def test_their_list_is_read_once_a_day_kept_and_dropped_after_two_weeks(tmp_path: Path) -> None:
    clock = [NOW]
    their = _Their([("Sam Made", "RB", "KC", 1.5)])
    path = tmp_path / "shown.json"
    picks = ShownPicks(path, their, lambda: clock[0])
    assert picks.listed("2027", "ppr")[0].pick == 1.5
    picks.listed("2027", "ppr")
    assert their.calls == [
        "https://fantasyfootballcalculator.com/api/v1/adp/ppr?teams=12&year=2027&position=all"
    ]
    # A restart reads the file, not their server.
    again = ShownPicks(path, their, lambda: clock[0])
    assert again.listed("2027", "ppr")
    assert len(their.calls) == 1
    # Refused: the old list stays, and they are not asked again for an hour.
    clock[0] += timedelta(days=2)
    their.status = 500
    assert again.listed("2027", "ppr")
    assert len(their.calls) == 2
    again.listed("2027", "ppr")
    assert len(their.calls) == 2
    clock[0] += timedelta(days=13)
    assert again.listed("2027", "ppr") == ()


@pytest.mark.parametrize(
    "body",
    [
        b"not JSON",
        b'{"status": "Error", "errors": ["Invalid year"]}',
        b'{"status": "Success", "players": []}',
    ],
)
def test_no_usable_list_is_no_list(body: bytes) -> None:
    their = _Their()
    their.body = body
    assert ShownPicks(None, their, lambda: NOW).listed("2027", "ppr") == ()


# --------------------------------------------------------------------------- the routes


def _api(switch: str) -> TestClient:
    values: dict[str, Any] = {
        "environment": "test",
        "api_requests_per_minute": 100_000,
        "advice_projections": "sleeper",
        "features": f"site_average_picks={switch}",
    }
    return TestClient(create_app(Settings(**values)))


def _their_for_the_rows() -> _Their:
    # p000 and p001 by name; theirs says other picks than Sleeper's 1 and 2.
    return _Their([("Player Made AA", "RB", "KC", 40.0), ("Player Made AB", "WR", "KC", 41.0)])


def _by_id(players: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {p["playerId"]: p for p in players}


def test_the_board_and_rookies_show_their_picks_to_others(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 8, 20))
    serve_projections(fake_sleeper, _rows())
    asked: dict[str, Any] = {"scoring": "ppr", "teams": 10}
    seen = {}
    for switch in ("owner", "off"):
        with _api(switch) as api:
            api.app.state.shown_picks = ShownPicks(None, _their_for_the_rows(), lambda: NOW)  # type: ignore[attr-defined]
            seen[switch] = (
                api.get("/api/v1/board", params=asked).json(),
                api.get("/api/v1/rookies", params=asked).json(),
                api.get("/api/v1/board/players/sleeper:p000/average-picks?list=adp_ppr").json(),
            )
    (board, rookies, days), (their_board, their_rookies, their_days) = seen["owner"], seen["off"]
    assert (board["picksFrom"], their_board["picksFrom"]) == ("sleeper", "ffc")
    assert (rookies["picksFrom"], their_rookies["picksFrom"]) == ("sleeper", "ffc")
    mine, theirs = _by_id(board["players"]), _by_id(their_board["players"])
    assert (mine["sleeper:p000"]["adp"], theirs["sleeper:p000"]["adp"]) == (1.0, 40.0)
    assert theirs["sleeper:p002"]["adp"] is None
    assert theirs["sleeper:p002"]["adpGap"] is None
    assert theirs["sleeper:p000"]["adpGap"] == 40.0 - theirs["sleeper:p000"]["valueRank"]
    assert _by_id(their_rookies["players"])["sleeper:p000"]["adp"] == 40.0
    # Values and order are the same: only the shown list differs.
    both = [i for i in mine if i in theirs]
    assert both == [i for i in theirs if i in mine]
    assert all(mine[i]["valueRank"] == theirs[i]["valueRank"] for i in both)
    assert days["days"]
    assert their_days == {"since": None, "days": []}


def test_next_seasons_first_picks_come_from_the_list_the_caller_sees(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 1, 5))
    early.serve(fake_sleeper)
    their = _Their([("Made Up faller", "QB", "KC", 7.0), ("Made Up steady", "WR", "KC", 8.0)])
    with _api("off") as api:
        api.app.state.shown_picks = ShownPicks(None, their, lambda: NOW)  # type: ignore[attr-defined]
        body = early.get(api)
    assert (body["picksFrom"], body["source"]) == ("ffc", "Fantasy Football Calculator")
    assert [(p["playerId"], p["averagePick"]) for p in body["players"]] == [
        ("faller", 7.0),
        ("steady", 8.0),
    ]
    assert [p["lastAveragePick"] for p in body["players"]] == [7.0, 8.0]  # their 2026 list
    assert body["since"] is None
    # No list of theirs for the season yet: nothing, and the page still answers.
    their.body = b'{"status": "Error", "errors": ["Invalid year"]}'
    with _api("off") as api:
        api.app.state.shown_picks = ShownPicks(None, their, lambda: NOW)  # type: ignore[attr-defined]
        assert early.get(api)["players"] == []


def test_a_finished_seasons_picks_come_from_that_years_list(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    listed, week = values_test._backs([20.0, 10.0])
    for row, name in zip(listed, ["Alpha", "Bravo"], strict=True):
        row["player"]["last_name"] = name

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=listed if "/projections/" in request.url.path else week)

    fake_sleeper.router.get(url__regex=r"https://api\.sleeper\.com/(projections|stats)/.*").mock(
        side_effect=answer
    )
    fake_sleeper.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 6}
    their = _Their([("Made Alpha", "RB", "KC", 3.0)])
    with _api("off") as api:
        api.app.state.shown_picks = ShownPicks(None, their, lambda: NOW)  # type: ignore[attr-defined]
        body = api.get("/api/v1/season-values", params={"teams": 10}).json()
    assert body["picksFrom"] == "ffc"
    assert {p["playerId"]: p["pick"] for p in body["players"]} == {"rb0": 3.0, "rb1": None}
    assert all("year=2026" in url for url in their.calls)
    # Without their list the page says so: nobody reads as taken by nobody.
    their.status = 500
    with _api("off") as api:
        api.app.state.shown_picks = ShownPicks(None, their, lambda: NOW)  # type: ignore[attr-defined]
        assert api.get("/api/v1/season-values").status_code == 503


def test_the_sheet_keeps_its_advice_and_order_and_shows_their_picks(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    serve_projections(fake_sleeper, _rows())
    asked = {"platform": "sleeper", "teams": 12, "scoring": "ppr", "bench": 6, "slot": 5}
    seen = []
    for switch in ("owner", "off"):
        with _api(switch) as api:
            api.app.state.shown_picks = ShownPicks(None, _Their(), lambda: NOW)  # type: ignore[attr-defined]
            answered = api.post("/api/v1/sheet", json=asked)
            assert answered.status_code == 200, answered.text
            seen.append(answered.json())
    mine, theirs = seen
    assert (mine["picksFrom"], theirs["picksFrom"]) == ("sleeper", "ffc")
    assert mine["advice"]["advice"]["advice"] == theirs["advice"]["advice"]["advice"]
    assert [p["playerId"] for p in mine["board"]] == [p["playerId"] for p in theirs["board"]]
    assert any(p["adp"] is not None for p in mine["board"])
    assert all(p["adp"] is None for p in theirs["board"])  # none of them is on their list


def test_a_practice_drafts_players_show_their_picks(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr("ontheclock.main.current_draft_season", lambda: "2027")
    with practice.practice_api(tmp_path, features="site_average_picks=off") as api:
        api.app.state.shown_picks = ShownPicks(None, _Their(), lambda: NOW)  # type: ignore[attr-defined]
        draft = practice.start(api)["draftId"]
        players = api.get(f"/api/v1/practice/{draft}/players").json()["players"]
    assert players
    assert all(p["adp"] is None for p in players)
