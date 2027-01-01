"""``GET /api/v1/early-picks`` (issue #2260). Made-up players and leagues."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
import time_machine
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.board import early_view
from ontheclock.board.early_view import SHOWN, finishes, places
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sessions import advice as advice_module
from tests.conftest import FakeSleeperAPI

# A day in the 2026 season: from 12 January the server takes that season as over.
IN_SEASON = "2026-10-13T17:00:00Z"
PROJECTIONS = "https://api.sleeper.com/projections/nfl/"
STATS = "https://api.sleeper.com/stats/nfl/"
LEAGUE = "800000000000000001"


def row(
    pid: str,
    adp: float | None = None,
    *,
    position: str = "RB",
    team: str | None = "KC",
    season: str = "2027",
    **stats: float,
) -> dict[str, Any]:
    if adp is not None:
        stats = {"adp_ppr": adp, "adp_half_ppr": adp + 1, "adp_std": adp + 2, **stats}
    return {
        "player_id": pid,
        "player": {"position": position, "first_name": "Made", "last_name": f"Up {pid}",
                   "team": team},
        "stats": stats,
        "season": season,
        "company": "madeup",
    }  # fmt: skip


NEXT = [
    row("climber", 1.0, adp_2qb=3.0),
    row("steady", 2.0, position="WR", adp_2qb=1.0),
    row("fresh", 3.0, position="WR", team=None),
    row("faller", 4.0, position="QB", adp_2qb=2.0),
    row("filler", 999.0),
]
LAST = [
    row("steady", 1.0, position="WR", season="2026"),
    row("faller", 2.0, position="QB", season="2026"),
    row("climber", 5.0, season="2026"),
    row("retired", 3.0, season="2026"),
]
RESULTS = [
    row("climber", season="2026", gp=14, pos_rank_ppr=3, pos_rank_half_ppr=4, pos_rank_std=5),
    row("steady", season="2026", position="WR", gp=0, pos_rank_ppr=10989),
    row("faller", season="2026", position="QB", gp=12, pos_rank_ppr=999),
]


@pytest.fixture(autouse=True)
def in_the_new_year(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 1, 5))


def serve(
    fake: FakeSleeperAPI,
    nexts: list[Any] = NEXT,
    last: list[Any] | None = LAST,
    results: list[Any] | None = RESULTS,
) -> None:
    by_season = {"2027": nexts, "2026": last}

    def projections(request: httpx.Request) -> httpx.Response:
        rows = by_season.get(request.url.path.rsplit("/", 1)[-1], [])
        return httpx.Response(500) if rows is None else httpx.Response(200, json=rows)

    def stats(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500) if results is None else httpx.Response(200, json=results)

    fake.router.get(url__startswith=PROJECTIONS).mock(side_effect=projections)
    fake.router.get(url__startswith=STATS).mock(side_effect=stats)


def api() -> TestClient:
    values = {"environment": "test", "api_requests_per_minute": 100_000,
              "advice_projections": "sleeper"}  # fmt: skip
    return TestClient(create_app(Settings(**values)))  # type: ignore[arg-type]


def get(client: TestClient, **params: Any) -> dict[str, Any]:
    answer = client.get("/api/v1/early-picks", params=params)
    assert answer.status_code == 200, answer.text
    body: dict[str, Any] = answer.json()
    return body


def ids(players: list[dict[str, Any]]) -> list[str]:
    return [p["playerId"] for p in players]


@time_machine.travel(IN_SEASON)
def test_next_seasons_list_beside_this_one(fake_sleeper: FakeSleeperAPI) -> None:
    serve(fake_sleeper)
    with api() as client:
        body = get(client)
    assert (body["season"], body["lastSeason"], body["source"]) == ("2027", "2026", "Sleeper")
    assert body["lastRead"] is True
    assert body["finishFinal"] is False
    assert body["since"] is None
    assert body["boardReady"] is False
    assert body["yours"] == []
    players = {p["playerId"]: p for p in body["players"]}
    assert ids(body["players"]) == ["climber", "steady", "fresh", "faller"]  # no filler
    assert "retired" not in players
    climber = players["climber"]
    assert (climber["place"], climber["lastPlace"], climber["finish"]) == (1, 4, 3)
    assert (climber["averagePick"], climber["lastAveragePick"]) == (1.0, 5.0)
    assert climber["weekChange"] is None
    # Hurt all year, and a filler rank: no finish.
    assert players["steady"]["finish"] is None
    assert players["faller"]["finish"] is None
    fresh = players["fresh"]
    assert (fresh["lastPlace"], fresh["lastAveragePick"], fresh["team"]) == (None, None, None)
    assert (fresh["position"], fresh["positionPlace"]) == ("WR", 2)
    assert ids(body["risers"]) == ["climber"]
    assert ids(body["fallers"]) == ["faller", "steady"]


@pytest.mark.parametrize(
    ("params", "picks", "finish"),
    [
        ({"scoring": "ppr"}, 1.0, 3),
        ({"scoring": "half"}, 2.0, 4),
        ({"scoring": "std"}, 3.0, 5),
        ({"scoring": "half", "superflex": True}, 3.0, 4),
    ],
)
def test_each_scoring_and_superflex_reads_its_own_list(
    fake_sleeper: FakeSleeperAPI, params: dict[str, Any], picks: float, finish: int
) -> None:
    serve(fake_sleeper)
    with api() as client:
        players = {p["playerId"]: p for p in get(client, **params)["players"]}
    assert players["climber"]["averagePick"] == picks
    assert players["climber"]["finish"] == finish


def test_the_week_ago_copy_gives_the_change(fake_sleeper: FakeSleeperAPI) -> None:
    serve(fake_sleeper)
    with api() as client:
        store = client.app.state.early_picks  # type: ignore[attr-defined]
        week_ago = datetime.now(UTC).date() - timedelta(days=7)
        old = [row("steady", 1.0), row("climber", 2.0)]
        store.record("2027", [SleeperStatRow.model_validate(r) for r in old], week_ago)
        body = get(client)
    players = {p["playerId"]: p for p in body["players"]}
    assert body["since"] == week_ago.isoformat()
    assert players["climber"]["weekChange"] == 1
    assert players["steady"]["weekChange"] == -1
    assert players["fresh"]["weekChange"] is None  # not on the copy


def test_only_two_hundred_are_shown(fake_sleeper: FakeSleeperAPI) -> None:
    serve(fake_sleeper, nexts=[row(f"p{n}", float(n)) for n in range(1, SHOWN + 50)])
    with api() as client:
        players = get(client)["players"]
    assert [p["place"] for p in players] == list(range(1, SHOWN + 1))


def test_a_board_with_points_is_ready(fake_sleeper: FakeSleeperAPI) -> None:
    serve(fake_sleeper, nexts=[row("climber", 1.0, pts_std=200.0)])
    with api() as client:
        assert get(client)["boardReady"] is True


def test_without_this_season_the_list_still_shows(fake_sleeper: FakeSleeperAPI) -> None:
    serve(fake_sleeper, last=None, results=None)
    with api() as client:
        body = get(client)
    assert body["lastRead"] is False
    assert [p["lastPlace"] for p in body["players"]] == [None] * 4
    assert body["risers"] == body["fallers"] == []


def test_the_named_users_players_are_marked(fake_sleeper: FakeSleeperAPI) -> None:
    serve(fake_sleeper)
    fake_sleeper.responses["/user/madeup"] = {"user_id": "42", "username": "madeup"}
    fake_sleeper.responses[f"/league/{LEAGUE}/rosters"] = [
        {"roster_id": 1, "owner_id": "7", "players": ["fresh"]},
        {"roster_id": 2, "owner_id": "42", "players": ["climber", "faller"]},
    ]
    with api() as client:
        assert get(client, league=LEAGUE, user="madeup")["yours"] == ["climber", "faller"]
        assert get(client, league=LEAGUE)["yours"] == []
        assert get(client, league=LEAGUE, user="nobody")["yours"] == []


def test_bad_values_are_refused(fake_sleeper: FakeSleeperAPI) -> None:
    serve(fake_sleeper)
    with api() as client:
        for params in ({"scoring": "x"}, {"league": "../etc"}, {"user": "a b"}):
            assert client.get("/api/v1/early-picks", params=params).status_code == 422


def test_without_projections_it_says_so() -> None:
    with TestClient(create_app(Settings(environment="test"))) as client:
        assert client.get("/api/v1/early-picks").status_code == 503


def test_places_break_ties_by_id_and_skip_filler() -> None:
    rows = [SleeperStatRow.model_validate(r) for r in (row("b", 2.0), row("a", 2.0), NEXT[-1])]
    assert [(pid, at.place) for pid, at in places(rows, "adp_ppr").items()] == [("a", 1), ("b", 2)]
    assert finishes(rows, "ppr") == {}


def test_a_season_is_over_after_its_last_week() -> None:
    assert not early_view.season_over(2026, date(2027, 1, 11))
    assert early_view.season_over(2026, date(2027, 1, 12))
