"""The draft vs reality routes: a (fake) live Sleeper league and an ESPN history."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.domain.enums import Position
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_transactions import LEAGUE, _api, _history, league  # noqa: F401

ROUTE = f"/api/v1/sleeper/leagues/{LEAGUE}/draft-report"
DRAFT = "9900000000000001"


def _pick(no: int, rnd: int, roster: int, player: str, **more: Any) -> dict[str, Any]:
    return {"pick_no": no, "round": rnd, "roster_id": roster, "player_id": player, **more}


def _add_draft(fake: FakeSleeperAPI, kind: str = "snake", status: str = "complete") -> None:
    fake.responses[f"/league/{LEAGUE}/drafts"] = [{"draft_id": DRAFT, "status": status}]
    fake.responses[f"/draft/{DRAFT}"] = {
        "draft_id": DRAFT, "status": status, "type": kind, "settings": {"rounds": 2},
    }  # fmt: skip
    fake.responses[f"/draft/{DRAFT}/picks"] = [
        _pick(1, 1, 2, "star", metadata={"amount": "60"}),
        _pick(2, 1, 1, "other"),
        _pick(3, 2, 1, "bad1"),
        _pick(4, 2, 2, "bad2"),
    ]


def test_a_sleeper_draft_is_graded_against_the_season(league: FakeSleeperAPI) -> None:  # noqa: F811
    _add_draft(league)
    with _api() as api:
        response = api.get(ROUTE)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["kind"] == "snake"
        assert body["weeksGraded"] == 3
        assert [p["name"] for p in body["picks"]] == ["P star", "P other", "P bad1", "P bad2"]
        assert body["picks"][0]["playerId"] == "star"  # for his picture
        assert [t["rank"] for t in body["teamDrafts"]] == [1, 2]
        assert body["teamDrafts"][0]["grade"] in {"A+", "A", "A-", "B+", "B"}
        assert body["curve"][0]["slot"] == 1
        assert [p["playerId"] for p in body["picks"]] == ["star", "other", "bad1", "bad2"]
        assert body["steals"][0]["playerId"] == body["steals"][0]["name"].removeprefix("P ")
        assert body["roundBests"][0]["round"] == 1
        calls = len(league.calls)
        assert api.get(ROUTE).status_code == 200
        assert len(league.calls) == calls  # shares the kept season read
        # The report card still works from the same read.
        card = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/transactions")
        assert card.status_code == 200
        assert card.json()["season"] == 2026  # the season card's year


def test_a_league_without_a_finished_draft_has_nothing_to_grade(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    with _api() as api:
        assert api.get(ROUTE).status_code == 409  # no drafts listed at all
    _add_draft(league, status="drafting")
    with _api() as api:
        assert api.get(ROUTE).status_code == 409
        assert api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/transactions").status_code == 200


def test_a_sleeper_auction_ranks_by_price(league: FakeSleeperAPI) -> None:  # noqa: F811
    _add_draft(league, kind="auction")
    with _api() as api:
        body = api.get(ROUTE).json()
        assert body["kind"] == "auction"
        star = next(p for p in body["picks"] if p["name"] == "P star")
        assert star["slot"] == 1


def test_a_draft_that_cannot_be_read_leaves_the_card_working(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    league.responses[f"/league/{LEAGUE}/drafts"] = [{"draft_id": "12", "status": "complete"}]
    league.responses["/draft/12"] = {"unexpected": True}
    league.responses["/draft/12/picks"] = "nonsense"
    with _api() as api:
        assert api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/transactions").status_code == 200
        assert api.get(ROUTE).status_code == 409


def _espn_with_draft() -> dict[str, Any]:
    draft = [
        {"pick": 1, "round": 1, "team": 1, "player": 20},
        {"pick": 2, "round": 1, "team": 2, "player": 1},
        {"pick": 3, "round": 2, "team": 2, "player": 2},
        {"pick": 4, "round": 2, "team": 1, "player": 3},
    ]
    return _history() | {"draft": draft, "teams": [{"id": 1, "name": "Little Lambs"}]}


def test_the_espn_draft_is_graded_with_the_history_and_kept() -> None:
    url = "/api/v1/espn/leagues/555"
    with _api() as api:
        assert api.get(f"{url}/draft-report").status_code == 404
        assert api.post(f"{url}/transactions", json=_espn_with_draft()).status_code == 200
        response = api.get(f"{url}/draft-report")
        assert response.status_code == 200, response.text
        body = response.json()
        assert [p["name"] for p in body["picks"]] == ["P20", "P1", "P2", "P3"]
        assert body["picks"][0]["position"] == "RB"
        assert body["picks"][0]["playerId"] == "20"
        assert "club" not in body["picks"][0]  # ESPN's history has no NFL team
        assert len(body["teamDrafts"]) == 2
        assert body["teamNames"] == {"1": "Little Lambs"}


def test_an_espn_history_without_a_draft_has_none_to_show() -> None:
    url = "/api/v1/espn/leagues/555"
    with _api() as api:
        assert api.post(f"{url}/transactions", json=_history()).status_code == 200
        assert api.get(f"{url}/draft-report").status_code == 409


def test_a_bad_espn_draft_is_refused() -> None:
    url = "/api/v1/espn/leagues/555/transactions"
    bad = _history() | {"draft": [{"pick": 0, "round": 1, "team": 1, "player": 1}]}
    with _api() as api:
        assert api.post(url, json=bad).status_code == 422


def test_a_sleeper_outage_on_the_draft_read_leaves_the_card_working(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    _add_draft(league)
    league.broken[f"/league/{LEAGUE}/drafts"] = 503
    with _api() as api:
        assert api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/transactions").status_code == 200
        assert api.get(ROUTE).status_code == 409
    del league.broken[f"/league/{LEAGUE}/drafts"]
    league.broken[f"/draft/{DRAFT}/picks"] = 503
    with _api() as api:
        assert api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/transactions").status_code == 200


def test_a_player_we_do_not_rate_is_marked_and_the_rest_say_nothing(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    _add_draft(league)
    league.responses[f"/draft/{DRAFT}/picks"].append(_pick(5, 3, 2, "linebacker"))
    listed = {"linebacker": SleeperPlayer("linebacker", "Line Backer", Position.LB, "KC")}
    with _api() as api:
        held = SimpleNamespace(positions=lambda: listed)
        api.app.state.sleeper_players = held  # type: ignore[attr-defined]
        body = api.get(ROUTE).json()
    assert [p.get("unrated") for p in body["picks"]] == [None, None, None, None, True]
    assert "linebacker" not in {p["playerId"] for p in body["steals"] + body["busts"]}
