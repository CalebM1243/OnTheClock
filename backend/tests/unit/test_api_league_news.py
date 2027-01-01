"""``GET /api/v1/league-news`` (#3046): a made-up league that is over, then renewed."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import respx
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.club_changes import Change
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI

OLD, NEW = "111", "222"
ROUTE = "/api/v1/league-news"


def _league(league_id: str, status: str, previous: str | None, kind: int = 0) -> dict[str, Any]:
    return {
        "league_id": league_id,
        "season": "2027",
        "status": status,
        "previous_league_id": previous,
        "total_rosters": 2,
        "roster_positions": ["QB", "RB"],
        "scoring_settings": {"rec": 1.0},
        "settings": {"type": kind},
    }


def _rosters(one: list[str], two: list[str]) -> list[dict[str, Any]]:
    return [
        {"roster_id": 1, "owner_id": "u1", "players": one},
        {"roster_id": 2, "owner_id": "u2", "players": two},
    ]


def _pick(no: int, roster: int, player: str) -> dict[str, Any]:
    return {
        "draft_id": "9",
        "pick_no": no,
        "round": (no + 1) // 2,
        "draft_slot": roster,
        "roster_id": roster,
        "player_id": player,
    }


@pytest.fixture
def sleeper() -> Iterator[FakeSleeperAPI]:
    with respx.mock(assert_all_called=False) as router:
        fake = FakeSleeperAPI(router)
        fake.responses[f"/league/{OLD}"] = _league(OLD, "complete", None)
        fake.responses[f"/league/{OLD}/rosters"] = _rosters(["a"], ["b"])
        fake.responses[f"/league/{OLD}/users"] = [
            {"user_id": "u1", "display_name": "me"},
            {"user_id": "u2", "display_name": "Alpha", "metadata": {"team_name": "Team Alpha"}},
        ]
        fake.responses[f"/league/{OLD}/drafts"] = [
            {
                "draft_id": "9",
                "type": "snake",
                "status": "complete",
                "season": "2026",
                "settings": {"teams": 2, "rounds": 2},
            }
        ]
        fake.responses["/draft/9/picks"] = [_pick(1, 1, "a"), _pick(2, 2, "b")]
        fake.responses["/user/me"] = {"user_id": "u1", "username": "me"}
        yield fake


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    players = {
        pid: SleeperPlayer(pid, f"Player {pid}", Position.RB, "KC") for pid in ("a", "b", "c")
    }
    monkeypatch.setattr("ontheclock.api.league_news.listed_players", lambda _app: players)
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as client:
        yield client


class _Rows:
    def __init__(self, *rows: Change) -> None:
        self._rows = list(rows)

    def rows(self) -> list[Change]:
        return self._rows


def _moved(api: TestClient, *players: str) -> None:
    day = (datetime.now(UTC).date() - timedelta(days=1)).isoformat()
    api.app.state.club_changes = _Rows(  # type: ignore[attr-defined]
        *(Change(p, f"Player {p}", "RB", "NYJ", "KC", day) for p in players)
    )


def _ask(api: TestClient, league: str = OLD, **more: Any) -> dict[str, Any]:
    answer = api.get(ROUTE, params={"platform": "sleeper", "league": league, **more})
    assert answer.status_code == 200, answer.text
    body: dict[str, Any] = answer.json()
    return body


def test_a_longer_draft_nobody_picked_in_is_passed_over(
    api: TestClient, sleeper: FakeSleeperAPI
) -> None:
    """A draft set up and never held is "complete" too, with no picks."""
    _moved(api, "a")
    before = _ask(api)
    (real,) = sleeper.responses[f"/league/{OLD}/drafts"]
    empty = {**real, "draft_id": "8", "settings": {"teams": 2, "rounds": 20}}
    sleeper.responses[f"/league/{OLD}/drafts"] = [empty, real]
    sleeper.responses["/draft/8/picks"] = []
    assert _ask(api) == before
    assert before["rows"][0]["round"] == 1


def test_a_finished_league_says_whose_each_player_is(
    sleeper: FakeSleeperAPI, api: TestClient
) -> None:
    _moved(api, "a", "b", "c")
    body = _ask(api, user="me")
    assert body["state"] == "ok"
    assert [(r["playerId"], r["mine"], r["round"]) for r in body["rows"]] == [
        ("a", True, 1),
        ("b", False, 1),
    ]
    assert body["rows"][1]["team"] == "Team Alpha"
    assert _ask(api, week=1)["rows"] == []


def test_a_renewed_league_is_told_from_last_seasons(
    sleeper: FakeSleeperAPI, api: TestClient
) -> None:
    sleeper.responses[f"/league/{NEW}"] = _league(NEW, "pre_draft", OLD)
    _moved(api, "b")
    assert [r["playerId"] for r in _ask(api, NEW)["rows"]] == ["b"]


def test_a_keeper_league_is_todays_rosters(sleeper: FakeSleeperAPI, api: TestClient) -> None:
    sleeper.responses[f"/league/{NEW}"] = _league(NEW, "pre_draft", OLD, kind=1)
    sleeper.responses[f"/league/{NEW}/rosters"] = _rosters(["a", "b"], [])
    _moved(api, "b")
    row = _ask(api, NEW, user="me")["rows"][0]
    assert (row["mine"], row["draftedBy"]) == (True, "Team Alpha")


def test_a_league_in_season_has_no_card(sleeper: FakeSleeperAPI, api: TestClient) -> None:
    sleeper.responses[f"/league/{NEW}"] = _league(NEW, "in_season", OLD)
    assert _ask(api, NEW)["state"] == "in_season"


def test_a_first_year_league_before_its_draft_has_nothing(
    sleeper: FakeSleeperAPI, api: TestClient
) -> None:
    sleeper.responses[f"/league/{NEW}"] = _league(NEW, "pre_draft", None)
    assert _ask(api, NEW)["state"] == "no_draft"


def test_bad_asks_are_refused(sleeper: FakeSleeperAPI, api: TestClient) -> None:
    assert api.get(ROUTE, params={"platform": "yahoo", "league": OLD}).status_code == 422
    assert api.get(ROUTE, params={"platform": "sleeper", "league": "x"}).status_code == 422
    assert (
        api.get(ROUTE, params={"platform": "sleeper", "league": OLD, "week": 40}).status_code == 422
    )
    assert api.get(ROUTE, params={"platform": "sleeper", "league": "999"}).status_code == 404
