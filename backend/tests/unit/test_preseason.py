"""The preseason games player by player (issue #2710), from a shortened answer of August
2026 with made-up names."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from ontheclock.preseason import parse
from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList
from tests.conftest import FakeSleeperAPI

SAVED = json.loads(
    (Path(__file__).parents[1] / "fixtures/preseason/aug2026.json").read_text("utf-8")
)


class Stats:
    def __init__(self, fake: FakeSleeperAPI, *, season_type: str = "pre") -> None:
        fake.responses["/state/nfl"] = {"season": "2026", "season_type": season_type, "week": 1}
        self.asked: list[tuple[str, str]] = []
        self.broken = False
        fake.router.get(url__regex=r".*/stats/nfl/.*").mock(side_effect=self._answer)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        found = re.search(r"/stats/nfl/(\d+)/(\d+)", request.url.path)
        assert found is not None
        season, week = found.groups()
        self.asked.append((season, week))
        if self.broken:
            return httpx.Response(500)
        return httpx.Response(200, json=SAVED.get(week, []) if season == "2026" else [])


@pytest.fixture
def api() -> Iterator[TestClient]:
    app = create_app(Settings(environment="test", api_requests_per_minute=1000))
    with TestClient(app) as client:
        yield client


def get(api: TestClient, query: str = "") -> Any:
    answer = api.get(f"/api/v1/preseason{query}")
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_each_player_has_what_he_did(api: TestClient, fake_sleeper: FakeSleeperAPI) -> None:
    Stats(fake_sleeper)
    found = get(api)
    assert (found["season"], found["current"]) == (2026, True)
    by = {(line["week"], line["name"]): line for line in found["lines"]}
    raw = {(w, r["player_id"]): r["stats"] for w, rows in SAVED.items() for r in rows}
    for (week, _), line in by.items():
        stats = raw[(str(week), line["playerId"])]
        assert line["snaps"] == (round(stats["off_snp"]) if "off_snp" in stats else None)
        assert line["targets"] == round(stats.get("rec_tgt", 0))
        assert line["carries"] == round(stats.get("rush_att", 0))
    assert {week for week, _ in by} == {0, 1}


def test_touches_without_a_count_are_snaps_unknown_and_a_dressed_man_is_left_out() -> None:
    week = parse(0, SAVED["0"])
    assert [line.snaps for line in week.lines].count(None) == 1
    assert len(week.lines) == len(SAVED["0"]) - 1  # one only dressed


def test_odd_answers_give_nothing() -> None:
    assert parse(1, None).lines == ()
    assert parse(1, [None, {"stats": {"off_snp": 3}}, "x"]).lines == ()


def test_starters_with_no_snap_sat_out_this_summer_only(
    api: TestClient, fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    Stats(fake_sleeper)
    player = SleeperPlayer("77", "Resting Starter", Position.RB, "CAR")
    backup = SleeperPlayer("78", "Third Back", Position.RB, "CAR")
    monkeypatch.setattr(
        "ontheclock.api.preseason.listed_players", lambda _: {"77": player, "78": backup}
    )
    monkeypatch.setattr(
        "ontheclock.api.preseason.listed_depth",
        lambda _, pid: ("RB", 1 if pid == "77" else 3),
    )
    found = get(api)
    assert [(s["week"], s["name"]) for s in found["satOut"]] == [(0, "Resting Starter")]


def test_after_week_one_last_summers_games_have_no_sat_out(
    api: TestClient, fake_sleeper: FakeSleeperAPI
) -> None:
    Stats(fake_sleeper, season_type="regular")
    found = get(api)
    assert (found["season"], found["current"], found["satOut"]) == (2026, False, [])


def test_before_the_first_game_last_summer_stands(
    api: TestClient, fake_sleeper: FakeSleeperAPI
) -> None:
    stats = Stats(fake_sleeper)
    fake_sleeper.responses["/state/nfl"] = {"season": "2027", "season_type": "off", "week": 0}
    found = get(api)
    assert (found["season"], found["current"]) == (2026, False)
    assert ("2027", "1") in stats.asked


def test_a_week_long_over_is_read_once(api: TestClient, fake_sleeper: FakeSleeperAPI) -> None:
    stats = Stats(fake_sleeper)
    get(api)
    get(api)
    assert stats.asked.count(("2026", "1")) == 1


def test_a_season_without_games_is_empty(api: TestClient, fake_sleeper: FakeSleeperAPI) -> None:
    Stats(fake_sleeper)
    assert get(api, "?season=2024")["lines"] == []


def test_a_feed_that_cant_be_read_is_said(api: TestClient, fake_sleeper: FakeSleeperAPI) -> None:
    Stats(fake_sleeper).broken = True
    assert api.get("/api/v1/preseason").status_code == 503


def test_the_player_view_line(api: TestClient, fake_sleeper: FakeSleeperAPI) -> None:
    Stats(fake_sleeper)
    line = next(line for line in get(api)["lines"] if line["week"] == 1 and line["snaps"])
    pid = line["playerId"]

    async def fetch() -> Any:
        return {pid: {"full_name": line["name"], "position": "WR", "team": line["team"]}}

    held = SleeperPlayerList(fetch, PlayerListLimits(min_players=0, wait_seconds=20.0))
    api.app.state.sleeper_players = held  # type: ignore[attr-defined]
    view = api.get(f"/api/v1/players/{pid}")
    assert view.status_code == 200, view.text
    brief = view.json()["preseason"]
    assert brief["games"] >= 1
    assert brief["started"] <= brief["games"]
