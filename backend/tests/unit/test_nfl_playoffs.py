"""The playoff bracket (#2222), from last season's saved answers
(``tests/fixtures/nfl_playoffs/record.py`` writes them)."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI

FIXTURES = Path(__file__).parents[1] / "fixtures" / "nfl_playoffs"


def saved(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text("utf-8"))


class Feeds:
    """The playoff scores and stats as the test leaves them; a round with nothing is null,
    as Sleeper sends it."""

    def __init__(self, fake: FakeSleeperAPI, *, season_type: str = "post") -> None:
        fake.responses["/state/nfl"] = {"season": "2025", "season_type": season_type, "week": 1}
        self.scores = {week: saved(f"scores-{week}") for week in range(1, 5)}
        self.asked: list[str] = []
        self.broken = False
        fake.router.get(url__regex=r".*/(scores|stats)/nfl/.*").mock(side_effect=self._answer)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(str(request.url))
        if self.broken:
            return httpx.Response(500)
        kind, season, week = re.search(  # type: ignore[union-attr]
            r"/(scores|stats)/nfl/(?:post/)?(\d+)/(\d+)", request.url.path
        ).groups()
        if season != "2025":
            return httpx.Response(200, content=b"null")
        rows = self.scores[int(week)] if kind == "scores" else saved(f"stats-{week}")
        if rows is None:
            return httpx.Response(200, content=b"null")
        return httpx.Response(200, json=rows)


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    async def rows(_: object) -> list[dict[str, str]]:
        return list(saved("schedule"))

    monkeypatch.setattr("ontheclock.waivers.matchup.GameLines.rows", rows)
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=1000)))


def get(api: TestClient) -> Any:
    answer = api.get("/api/v1/nfl/playoffs")
    assert answer.status_code == 200, answer.text
    return answer.json()


def pairs(round_: Any) -> list[str]:
    return [f"{g['away']}@{g['home']}" for g in round_["games"]]


def test_a_finished_season_shows_every_round_and_its_winner(
    api: TestClient, fake_sleeper: FakeSleeperAPI
) -> None:
    Feeds(fake_sleeper)
    with api:
        found = get(api)

    assert (found["season"], found["status"], found["champion"]) == (2025, "over", "SEA")
    assert found["weekOff"] == ["DEN", "SEA"]
    assert [len(r["games"]) for r in found["rounds"]] == [6, 4, 2, 1]
    assert [r["toBeDecided"] for r in found["rounds"]] == [0, 0, 0, 0]
    wild = found["rounds"][0]["games"]
    assert [g["conference"] for g in wild] == ["AFC"] * 3 + ["NFC"] * 3
    assert pairs(found["rounds"][3]) == ["SEA@NE"]
    final = found["rounds"][3]["games"][0]
    assert (final["conference"], final["winner"], final["awayScore"]) == (None, "SEA", 29)
    for round_ in found["rounds"]:
        for game in round_["games"]:
            teams = [p["team"] for p in game["players"]]
            assert teams == [game["away"]] * 4 + [game["home"]] * 4
            away = [p["points"] for p in game["players"][:4]]
            assert away == sorted(away, reverse=True)


def test_mid_round_the_next_games_are_to_be_decided(
    api: TestClient, fake_sleeper: FakeSleeperAPI
) -> None:
    feeds = Feeds(fake_sleeper)
    second = feeds.scores[2]
    second[1]["status"] = "in_game"
    second[1]["metadata"].update(is_over=False, is_in_progress=True)
    for row in second[2:]:
        row["status"] = "pre_game"
        row["metadata"].update(is_over=False, is_in_progress=False)
    feeds.scores[3] = feeds.scores[4] = None
    with api:
        found = get(api)

    assert (found["status"], found["champion"], found["current"]) == ("open", None, 1)
    games = found["rounds"][1]["games"]
    assert sorted(g["state"] for g in games) == ["before", "before", "on", "over"]
    for game in games:
        if game["state"] == "before":
            assert game["players"] == []
            assert game["winner"] is None
            assert game["homeScore"] is None
        else:
            assert game["players"]
    assert [(r["games"], r["toBeDecided"]) for r in found["rounds"][2:]] == [([], 2), ([], 1)]
    assert not [u for u in feeds.asked if "/stats/" in u and "/3?" in u]


def test_a_postponed_game_stays_and_a_row_that_never_was_is_left_out(
    api: TestClient, fake_sleeper: FakeSleeperAPI
) -> None:
    feeds = Feeds(fake_sleeper)
    first = feeds.scores[1]
    first[0]["status"] = "postponed"
    first[0]["metadata"].update(is_over=False)
    first.append({"status": "canceled", "metadata": {"away_team": "HOU", "home_team": "TBD"}})
    feeds.scores[2] = feeds.scores[3] = feeds.scores[4] = None
    with api:
        found = get(api)

    round_ = found["rounds"][0]
    assert len(round_["games"]) == 6
    assert [g["state"] for g in round_["games"]].count("postponed") == 1
    assert found["current"] == 0


def test_before_january_there_is_nothing_to_show(
    api: TestClient, fake_sleeper: FakeSleeperAPI
) -> None:
    feeds = Feeds(fake_sleeper)
    feeds.scores = dict.fromkeys(range(1, 5))
    # Sleeper lists the games before their clubs are known
    unknown = {"away_team": "TBD", "home_team": "TBD", "is_over": False}
    feeds.scores[1] = [{"status": "pre_game", "metadata": unknown}] * 6
    with api:
        found = get(api)

    assert (found["status"], found["rounds"], found["champion"]) == ("waiting", [], None)


def test_after_the_league_year_turns_last_january_stands(
    api: TestClient, fake_sleeper: FakeSleeperAPI
) -> None:
    Feeds(fake_sleeper, season_type="off")
    fake_sleeper.responses["/state/nfl"]["season"] = "2026"
    with api:
        found = get(api)

    assert (found["season"], found["champion"]) == (2025, "SEA")


def test_the_feeds_are_kept_and_only_playoff_weeks_are_asked(
    api: TestClient, fake_sleeper: FakeSleeperAPI
) -> None:
    feeds = Feeds(fake_sleeper)
    with api:
        first = get(api)
        count = len(feeds.asked)
        again = get(api)

    assert again == first
    assert len(feeds.asked) == count == 8
    # the weeks count from 1 again: none of these may be the regular season's
    assert all("/post/" in u or "season_type=post" in u for u in feeds.asked)


def test_a_feed_that_cant_be_read_is_said(api: TestClient, fake_sleeper: FakeSleeperAPI) -> None:
    Feeds(fake_sleeper).broken = True
    with api:
        assert api.get("/api/v1/nfl/playoffs").status_code == 503


def test_your_players_are_those_on_your_own_rosters(
    api: TestClient, fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    Feeds(fake_sleeper)
    me = {"user_id": "77", "username": "me"}
    fake_sleeper.responses["/user/me"] = me
    fake_sleeper.responses["/user/77/leagues/nfl/2025"] = [
        {"league_id": "1", "name": "Made-up league", "season": "2025"},
        {"league_id": "2", "name": "Other league", "season": "2025"},
    ]
    fake_sleeper.responses["/league/1/rosters"] = [
        {"roster_id": 1, "owner_id": "77", "players": ["a", "b", "unknown"]},
        {"roster_id": 2, "owner_id": "88", "players": ["c"]},
    ]
    fake_sleeper.responses["/league/2/rosters"] = [
        {"roster_id": 1, "owner_id": "88", "co_owners": ["77"], "players": ["a"]}
    ]
    catalog = {
        pid: SleeperPlayer(pid, name, Position.RB, team)
        for pid, name, team in (("a", "Ann Able", "SEA"), ("b", "Bo Best", None), ("c", "Cy", "NE"))
    }
    monkeypatch.setattr("ontheclock.api.nfl_playoffs.listed_players", lambda _: catalog)
    with api:
        found = api.get("/api/v1/nfl/playoffs/mine", params={"username": "me"}).json()
        nobody = api.get("/api/v1/nfl/playoffs/mine").json()

    assert found == {
        "players": [
            {
                "name": "Ann Able",
                "position": "RB",
                "team": "SEA",
                "leagues": ["Made-up league", "Other league"],
            }
        ],
        "failed": False,
    }
    assert nobody == {"players": [], "failed": False}


def test_a_league_that_cant_be_read_is_said(
    api: TestClient, fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    Feeds(fake_sleeper)
    fake_sleeper.responses["/user/me"] = {"user_id": "77", "username": "me"}
    fake_sleeper.responses["/user/77/leagues/nfl/2025"] = [{"league_id": "1", "season": "2025"}]
    fake_sleeper.broken["/league/1/rosters"] = 500
    monkeypatch.setattr("ontheclock.api.nfl_playoffs.listed_players", lambda _: {})
    with api:
        found = api.get("/api/v1/nfl/playoffs/mine", params={"username": "me"}).json()

    assert found == {"players": [], "failed": True}


PAGE_ANSWER = Path(__file__).parents[3] / "clients" / "tests" / "fixtures" / "nfl-playoffs.json"


def test_the_page_tests_read_a_real_answer(api: TestClient, fake_sleeper: FakeSleeperAPI) -> None:
    """The page's tests draw last season from this file; write it anew with
    ``OTC_WRITE_FIXTURES=1``."""
    Feeds(fake_sleeper)
    with api:
        found = get(api)
    if os.environ.get("OTC_WRITE_FIXTURES"):
        PAGE_ANSWER.write_text(json.dumps(found, separators=(",", ":")) + "\n", "utf-8")

    assert json.loads(PAGE_ANSWER.read_text("utf-8")) == found
