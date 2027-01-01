"""The waiver route on a (fake) live Sleeper league."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from ontheclock.waivers import live as live_module
from ontheclock.waivers import service as waivers_service
from ontheclock.waivers.live import MAX_SEATS, LivePlayer
from ontheclock.waivers.matchup import SOURCE_URL
from ontheclock.waivers.service import WaiverService
from tests.conftest import FakeSleeperAPI

LEAGUE = "1180000000000000555"
ROUTE = f"/api/v1/sleeper/leagues/{LEAGUE}/waivers"
ME = "100000000000000001"


UPDATED_MS = 1_797_000_000_000
"""A projection's update stamp (epoch ms): 2026-12-11 14:40 UTC."""


def _row(pid: str, pos: str, pts: float, status: str | None = None) -> dict[str, Any]:
    return {"player_id": pid, "stats": {"pts_std": pts}, "updated_at": UPDATED_MS,
            "player": {"first_name": "P", "last_name": pid, "position": pos, "team": "KC",
                       "injury_status": status}}  # fmt: skip


PROJECTED = [_row("q1", "QB", 20), _row("r1", "RB", 14), _row("r2", "RB", 2, "Out"),
             _row("w1", "WR", 12), _row("fa", "RB", 15), _row("theirs", "RB", 30)]  # fmt: skip


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    fake_sleeper.responses.update({
        f"/league/{LEAGUE}": {
            "league_id": LEAGUE, "season": "2026",
            "roster_positions": ["QB", "RB", "WR", "FLEX", "BN"],
            "scoring_settings": {"rec": 1.0},
            "settings": {"waiver_type": 2, "waiver_budget": 100},
        },
        f"/league/{LEAGUE}/rosters": [
            {"roster_id": 1, "owner_id": ME, "players": ["q1", "r1", "r2", "w1", "w2"],
             "settings": {"waiver_budget_used": 30}},
            {"roster_id": 2, "owner_id": "2", "players": ["theirs"], "settings": {}},
        ],
        "/state/nfl": {"season": "2026", "season_type": "regular", "week": 15},
        "/user/me_user": {"user_id": ME, "username": "me_user"},
    })  # fmt: skip
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        fake_sleeper.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=PROJECTED)
        )
    return fake_sleeper


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def test_this_weeks_lineup_and_moves(league: FakeSleeperAPI) -> None:
    with _api() as api:
        response = api.get(ROUTE, params={"user": "me_user"})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["week"] == 15
        assert body["budgetLeft"] == 70
        assert set(body["starters"]) == {"q1", "r1", "w1"} | ({"fa"} & set(body["starters"]))
        assert body["projectionsAt"] is not None
        first = body["moves"][0]
        assert first["add"]["playerId"] == "fa"  # "theirs" is on another team
        assert first["drop"]["playerId"] in {"r2", "w2"}
        assert first["bid"] <= 35
        out = next(p for p in body["roster"] if p["playerId"] == "r2")
        assert out["injury"] == "Out"
        calls = len(league.router.calls)
        assert api.get(ROUTE, params={"user": "me_user"}).status_code == 200
        projection_calls = [
            c for c in league.router.calls[calls:] if "/projections/" in str(c.request.url)
        ]
        assert projection_calls == []  # kept for half an hour


def test_a_rostered_player_missing_from_this_week_keeps_his_season_value(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A player on a bye is left out of the week's list: he counts 0 this week and his
    season projection per game later, rather than nothing at all."""

    def answer(request: httpx.Request) -> httpx.Response:
        weekly = request.url.path.rstrip("/").rsplit("/", 1)[-1] in {"15", "16"}
        rows = PROJECTED if weekly else [*PROJECTED, _row("w2", "WR", 170)]
        return httpx.Response(200, json=rows)

    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        league.router.get(url__startswith=f"{base}/projections/").mock(side_effect=answer)
    known: list[float] = []
    real = live_module.advise

    def spy(**kwargs: Any) -> Any:
        known.append(kwargs["knowledge"].per_game("w2", 15))
        return real(**kwargs)

    monkeypatch.setattr("ontheclock.waivers.service.advise", spy)
    with _api() as api:
        body = api.get(ROUTE, params={"user": "me_user"}).json()
    resting = next(p for p in body["roster"] if p["playerId"] == "w2")
    assert (resting["position"], resting["perGame"]) == ("WR", 10.0)
    assert "w2" not in body["starters"]
    assert known == [10.0]  # the outlook, built before advise(), knows him too


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"/state/nfl": {"season": "2026", "season_type": "post", "week": 18}}, 409),
        ({"/state/nfl": {"season": "2027", "season_type": "regular", "week": 1}}, 409),
        ({"/user/me_user": {"user_id": "999", "username": "me_user"}}, 404),
    ],
)
def test_when_there_is_nothing_to_advise(
    league: FakeSleeperAPI, change: dict[str, Any], status: int
) -> None:
    league.responses.update(change)
    with _api() as api:
        assert api.get(ROUTE, params={"user": "me_user"}).status_code == status


def test_odd_input_never_reaches_sleeper(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert api.get(ROUTE, params={"user": "../x"}).status_code == 422
        assert (
            api.get("/api/v1/sleeper/leagues/abc/waivers", params={"user": "a"}).status_code == 422
        )
    assert not any(".." in c for c in league.calls)


def test_the_most_seats_a_lineup_may_have(league: FakeSleeperAPI) -> None:
    _league_with(league, roster_positions=["QB"] * MAX_SEATS + ["BN"] * 10)
    with _api() as api:
        response = api.get(ROUTE, params={"user": "me_user"})
    assert response.status_code == 200, response.text


def test_the_advice_is_worked_out_off_the_event_loop(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[bool] = []
    real = live_module.advise

    def spy(**kwargs: Any) -> Any:
        try:
            asyncio.get_running_loop()
            seen.append(True)  # on the event loop
        except RuntimeError:
            seen.append(False)
        return real(**kwargs)

    monkeypatch.setattr("ontheclock.waivers.service.advise", spy)
    with _api() as api:
        assert api.get(ROUTE, params={"user": "me_user"}).status_code == 200
    assert seen == [False]


def _league_with(league: FakeSleeperAPI, **fields: Any) -> None:
    league.responses[f"/league/{LEAGUE}"] = {**league.responses[f"/league/{LEAGUE}"], **fields}


@pytest.mark.parametrize(
    "lineup",
    [["QB", "RB", "XFLEX", "BN"], ["BN", "BN", "IR"], [], "QB", 18, ["QB"] * (MAX_SEATS + 1)],
    ids=["unknown-slot", "no-starters", "empty", "text", "number", "too-many-seats"],
)
def test_a_lineup_the_helper_cant_seat_is_bad_data_from_sleeper(
    league: FakeSleeperAPI, lineup: Any
) -> None:
    _league_with(league, roster_positions=lineup)
    with _api() as api:
        response = api.get(ROUTE, params={"user": "me_user"})
    assert response.status_code == 502, response.text


@pytest.mark.parametrize(
    "rows",
    [[*PROJECTED, 0], [*PROJECTED, {"stats": {}}], {"rows": PROJECTED}, [PROJECTED[0]] * 20_001],
    ids=["not-a-row", "no-player-id", "not-a-list", "too-many-rows"],
)
def test_projections_that_dont_parse_are_bad_data_from_sleeper(
    league: FakeSleeperAPI, rows: Any
) -> None:
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        league.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=rows)
        )
    with _api() as api:
        response = api.get(ROUTE, params={"user": "me_user"})
    assert response.status_code == 502, response.text


def test_a_season_that_isnt_a_year_is_bad_data_from_sleeper(league: FakeSleeperAPI) -> None:
    _league_with(league, season="next")
    league.responses["/state/nfl"] = {"season": "next", "season_type": "regular", "week": 15}
    with _api() as api:
        assert api.get(ROUTE, params={"user": "me_user"}).status_code == 502


@pytest.mark.parametrize("co_owners", [True, 7, "1000", {"a": ME}])
def test_co_owners_that_arent_a_list_name_nobody(league: FakeSleeperAPI, co_owners: Any) -> None:
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    league.responses[f"/league/{LEAGUE}/rosters"] = [{**r, "co_owners": co_owners} for r in rosters]
    with _api() as api:
        assert api.get(ROUTE, params={"user": "me_user"}).status_code == 200


def test_rosters_that_arent_a_list_are_bad_data_and_odd_entries_are_skipped(
    league: FakeSleeperAPI,
) -> None:
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    with _api() as api:
        league.responses[f"/league/{LEAGUE}/rosters"] = {"1": rosters[0]}
        assert api.get(ROUTE, params={"user": "me_user"}).status_code == 502
        league.responses[f"/league/{LEAGUE}/rosters"] = [0, "x", *rosters]
        # Refresh: the first answer is otherwise still held for a few seconds
        assert api.get(ROUTE, params={"user": "me_user", "refresh": "true"}).status_code == 200


def test_a_waiver_order_league_has_no_budget(league: FakeSleeperAPI) -> None:
    _league_with(league, settings={"waiver_type": 0, "waiver_budget": 100})
    with _api() as api:
        body = api.get(ROUTE, params={"user": "me_user"}).json()
    assert body["budgetLeft"] is None
    assert all(move["bid"] is None for move in body["moves"])


TRENDING = "/players/nfl/trending/add"


def test_players_trending_across_sleeper_and_free_here(league: FakeSleeperAPI) -> None:
    league.responses[TRENDING] = [
        {"player_id": "theirs", "count": 9000},  # on another team: never shown
        {"player_id": "fa", "count": 4321},
        {"player_id": "r1", "count": 800},  # already mine
        {"player_id": "nobody", "count": 700},  # not in this week's projections
        {"player_id": "fa2", "count": "many"},  # not a count
    ]
    with _api() as api:
        body = api.get(ROUTE, params={"user": "me_user"}).json()
    assert [(t["player"]["playerId"], t["adds"]) for t in body["trending"]] == [("fa", 4321)]
    hot = body["trending"][0]
    first = body["moves"][0]
    assert (hot["gain"], hot["drop"]["playerId"]) == (first["gain"], first["drop"]["playerId"])
    assert hot["worthClaim"] is True
    assert body["trendingAt"] is not None


def test_a_failed_trending_read_never_fails_the_advice(league: FakeSleeperAPI) -> None:
    league.broken[TRENDING] = 500
    with _api() as api:
        response = api.get(ROUTE, params={"user": "me_user"})
    assert response.status_code == 200
    assert response.json()["trending"] == []
    assert response.json()["trendingAt"] is None


def test_ir_and_taxi_players_are_kept_but_never_dropped(league: FakeSleeperAPI) -> None:
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters[0] = rosters[0] | {"reserve": ["r2"], "taxi": ["w2"]}
    with _api() as api:
        body = api.get(ROUTE, params={"user": "me_user"}).json()
    assert {p["playerId"] for p in body["roster"]} == {"q1", "r1", "w1"}
    assert all(
        m["drop"] is None or m["drop"]["playerId"] not in {"r2", "w2"} for m in body["moves"]
    )
    assert all(m["add"]["playerId"] not in {"r2", "w2"} for m in body["moves"])


def _timed(api: TestClient, at: datetime, now: list[float]) -> None:
    """The app's waiver service on a fixed wall clock and a hand-moved monotonic one."""
    api.app.state.waivers = WaiverService(  # type: ignore[attr-defined]
        api.app.state.sleeper_client,  # type: ignore[attr-defined]
        monotonic=lambda: now[0],
        clock=lambda: at,
    )


def _projection_reads(league: FakeSleeperAPI, since: int) -> int:
    return sum(
        1 for c in league.router.calls[since:] if "/projections/nfl/2026/15" in str(c.request.url)
    )


def test_news_is_read_every_five_minutes_the_day_before_the_waiver_run(
    league: FakeSleeperAPI,
) -> None:
    now = [0.0]
    with _api() as api:
        _timed(api, datetime(2026, 12, 15, 20, 0, tzinfo=UTC), now)  # Tuesday: Wednesday run
        body = api.get(ROUTE, params={"user": "me_user"}).json()
        assert body["newsWindow"] == "waiver run"
        assert body["refreshSeconds"] == 300
        player = body["roster"][0]
        assert player["updatedAt"] == "2026-12-11T14:40:00Z"
        calls = len(league.router.calls)
        now[0] = 299
        api.get(ROUTE, params={"user": "me_user"})
        assert _projection_reads(league, calls) == 0
        now[0] = 300
        api.get(ROUTE, params={"user": "me_user"})
        assert _projection_reads(league, calls) == 1


def test_the_leagues_waiver_day_and_calm_days(league: FakeSleeperAPI) -> None:
    wednesday = datetime(2026, 12, 16, 17, 0, tzinfo=UTC)
    friday = datetime(2026, 12, 18, 17, 0, tzinfo=UTC)
    with _api() as api:
        _timed(api, wednesday, [0.0])
        body = api.get(ROUTE, params={"user": "me_user"}).json()
        assert (body["newsWindow"], body["refreshSeconds"]) == (None, 1800)
    _league_with(league, settings={"waiver_type": 2, "waiver_budget": 100,
                                   "waiver_day_of_week": 5})  # fmt: skip
    with _api() as api:
        _timed(api, friday, [0.0])  # Saturday 3 AM run: Friday noon is the day before
        assert api.get(ROUTE, params={"user": "me_user"}).json()["newsWindow"] == "waiver run"
    _league_with(league, settings={"waiver_type": 2, "waiver_budget": 100, "daily_waivers": 1})
    with _api() as api:
        _timed(api, datetime(2026, 12, 19, 3, 0, tzinfo=UTC), [0.0])  # Friday 10 PM ET
        assert api.get(ROUTE, params={"user": "me_user"}).json()["newsWindow"] == "waiver run"


def test_refresh_reads_the_news_again_once_a_minute_old(league: FakeSleeperAPI) -> None:
    now = [0.0]
    with _api() as api:
        _timed(api, datetime(2026, 12, 16, 17, 0, tzinfo=UTC), now)  # calm: 30 minutes
        api.get(ROUTE, params={"user": "me_user"})
        calls = len(league.router.calls)
        now[0] = 59
        api.get(ROUTE, params={"user": "me_user", "refresh": "true"})
        assert _projection_reads(league, calls) == 0
        now[0] = 60
        api.get(ROUTE, params={"user": "me_user"})
        assert _projection_reads(league, calls) == 0  # no Refresh: kept
        api.get(ROUTE, params={"user": "me_user", "refresh": "true"})
        assert _projection_reads(league, calls) == 1


def test_odd_update_stamps_are_no_time() -> None:
    for stamp in (None, 0, -5, live_module.LATEST_STAMP_MS):
        assert live_module._updated(stamp) is None
    assert live_module._updated(1) == datetime(1970, 1, 1, 0, 0, 0, 1000, tzinfo=UTC)
    assert live_module._updated(live_module.LATEST_STAMP_MS - 1) is not None


@pytest.mark.parametrize("week", [0, 19])
def test_weeks_outside_one_to_eighteen_are_not_advised(league: FakeSleeperAPI, week: int) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": week}
    with _api() as api:
        assert api.get(ROUTE, params={"user": "me_user"}).status_code == 409


def test_week_eighteen_is_advised_without_reading_a_nineteenth(league: FakeSleeperAPI) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 18}
    league.router.get(SOURCE_URL).respond(404)  # week 18 reads the schedule: none here
    with _api() as api:
        response = api.get(ROUTE, params={"user": "me_user"})
        assert response.status_code == 200, response.text
        assert response.json()["week"] == 18
    urls = [
        str(c.request.url) for c in league.router.calls if "/projections/" in str(c.request.url)
    ]
    assert urls
    assert not any("/19" in u for u in urls), urls
    assert any("/18" in u for u in urls), urls


@pytest.mark.rule
def test_the_service_timings_and_budget_floor_are_the_documented_ones() -> None:
    from ontheclock.waivers import service

    assert service.PROJECTIONS_TTL_SECONDS == 1800.0
    assert service.STALE_FALLBACK_SECONDS == 3600.0
    assert service.TRENDING_TTL_SECONDS == 900.0
    assert service.TRENDING_RETRY_SECONDS == 300.0
    assert service.MAX_WEEK == 18
    waiver = {"waiver_type": 2.0}
    assert service.budget_left_of(waiver, {}) == 0  # no budget set reads as nothing
    assert service.budget_left_of({**waiver, "waiver_budget": 100.0}, {}) == 100
    over = {"waiver_budget_used": 150}
    assert service.budget_left_of({**waiver, "waiver_budget": 100.0}, over) == 0
    assert service.budget_left_of({"waiver_type": 0.0, "waiver_budget": 100.0}, {}) is None


def test_week_one_is_advised_and_only_this_and_next_week_are_read(league: FakeSleeperAPI) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 1}
    with _api() as api:
        assert api.get(ROUTE, params={"user": "me_user"}).status_code == 200
    urls = [
        str(c.request.url) for c in league.router.calls if "/projections/" in str(c.request.url)
    ]
    ends = sorted(u.split("?")[0].rsplit("/", 1)[-1] for u in urls)
    assert ends == ["1", "2", "2026"], urls
    assert not any(u.split("?")[0].endswith("/3") for u in urls), urls
    assert any(u.split("?")[0].endswith("/2026") for u in urls), urls  # the season's own list


def test_the_leagues_limits_and_defenders_reach_the_answer(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE}"] = {
        "league_id": LEAGUE,
        "season": "2026",
        "roster_positions": ["QB", "RB", "WR", "FLEX", "IDP_FLEX", "BN"],
        "scoring_settings": {"rec": 1.0},
        "settings": {"position_limit_rb": 1},
    }
    league.responses[f"/league/{LEAGUE}/rosters"] = [
        {"roster_id": 1, "owner_id": ME, "players": ["q1", "r1", "r2", "w1", "idp", "x"]},
        {"roster_id": 2, "owner_id": "2", "players": ["theirs"]},
    ]
    with _api() as api:
        body = api.get(ROUTE, params={"user": "me_user"}).json()
    assert body["hasDefenders"] is True
    drops = [m["drop"]["playerId"] for m in body["moves"] if m["drop"]]
    assert "idp" not in drops
    assert "x" not in drops
    adds = [m for m in body["moves"] if m["add"]["playerId"] == "fa"]
    assert adds, body["moves"]
    assert adds[0]["overLimit"] == 1 or adds[0]["drop"]["position"] == "RB"


def test_a_1000_dollar_league_bids_on_its_own_scale(league: FakeSleeperAPI) -> None:
    _league_with(league, settings={"waiver_type": 2, "waiver_budget": 1000})
    with _api() as api:
        body = api.get(ROUTE, params={"user": "me_user"}).json()
    assert body["budgetLeft"] == 970
    first = body["moves"][0]
    assert first["bid"] == min(round(first["gain"] * 10), 485)
    assert first["bid"] > 100


def _sleeper_paths(fake: FakeSleeperAPI, since: int = 0) -> list[str]:
    return [
        c.request.url.path.removeprefix("/v1")
        for c in fake.router.calls[since:]
        if c.request.url.host == "api.sleeper.app" and "/projections/" not in c.request.url.path
    ]


def test_shared_reads_the_second_page_asks_sleeper_for_nothing_it_just_heard(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ONTHECLOCK_SLEEPER_SHARE_READS", "true")
    with _api() as api:
        first = api.get(ROUTE, params={"user": "me_user"})
        assert first.status_code == 200, first.text
        mark = len(league.router.calls)
        second = api.get(ROUTE, params={"user": "me_user"})
        assert second.status_code == 200
        # (transactions: the fake has none, an error, which is never kept)
        heard = [p for p in _sleeper_paths(league, mark) if "/transactions/" not in p]
        assert heard == []  # all kept
        # the answer is the same, field for field
        assert second.json()["roster"] == first.json()["roster"]
        assert second.json()["moves"] == first.json()["moves"]
        # Refresh reads Sleeper again
        mark = len(league.router.calls)
        assert api.get(ROUTE, params={"user": "me_user", "refresh": "true"}).status_code == 200
        again = _sleeper_paths(league, mark)
        assert f"/league/{LEAGUE}/rosters" in again
        assert "/state/nfl" in again


def test_shared_reads_off_every_page_asks_for_itself(league: FakeSleeperAPI) -> None:
    with _api() as api:  # the test default: sharing off
        api.get(ROUTE, params={"user": "me_user"})
        mark = len(league.router.calls)
        api.get(ROUTE, params={"user": "me_user"})
        assert f"/league/{LEAGUE}/rosters" in _sleeper_paths(league, mark)


def test_a_page_request_never_takes_the_servers_own_turn(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every Sleeper call a person's request makes is queued under a name (an account or
    the nameless-request turn), never as the server's own work, which has the better place."""
    from ontheclock.adapters.fair import FairTurns

    seen: list[str | None] = []
    original = FairTurns.acquire

    async def spy(self: FairTurns) -> None:
        seen.append(self._who())
        await original(self)

    monkeypatch.setattr(FairTurns, "acquire", spy)
    with _api() as api:
        assert api.get(ROUTE, params={"user": "me_user"}).status_code == 200
    assert seen, "no call went through the queue"
    assert all(name is not None for name in seen), seen


def test_a_best_ball_league_says_so_and_any_other_leaves_it_out(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert "bestBall" not in api.get(ROUTE, params={"user": "me_user"}).json()
    _league_with(league, settings={"best_ball": 1})
    with _api() as api:
        body = api.get(ROUTE, params={"user": "me_user"}).json()
    assert body["bestBall"] is True
    assert all(alert["bestBall"] is True for alert in body["alerts"])


def test_best_ball_is_read_once_a_league_and_a_slow_read_holds_nothing(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    class Client:
        slow = False

        async def get_raw(self, path: str) -> object:
            asked.append(path)
            if self.slow:
                await asyncio.sleep(60)
            return {"settings": {"best_ball": 1}}

    client = Client()
    monkeypatch.setattr(waivers_service, "BEST_BALL_READ_SECONDS", 0.01)
    service = object.__new__(waivers_service.WaiverService)
    service._client = client  # type: ignore[assignment]
    service._best_ball_kept = OrderedDict()

    async def ask() -> None:
        client.slow = True
        assert await service.is_best_ball("1") is False  # not kept: asked again
        client.slow = False
        assert await service.is_best_ball("1") is True
        assert await service.is_best_ball("1") is True

    asyncio.run(ask())
    assert asked == ["/league/1", "/league/1"]


def test_the_printed_number_changes_nothing_else_in_the_answer(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #1470: ``shown`` sits beside the numbers; moves, gains and bids are unchanged."""
    with _api() as api:
        plain = api.get(ROUTE, params={"user": "me_user"}).json()

        async def other(*args: object, **kwargs: object) -> dict[str, LivePlayer]:
            ids = {p["playerId"] for p in plain["roster"]}
            ids |= {m["add"]["playerId"] for m in plain["moves"]}
            return {i: LivePlayer(i, i, Position.RB, "ATL", None, 99.0, 99.0) for i in ids}

        monkeypatch.setattr(WaiverService, "shown_numbers", other)
        printed = api.get(ROUTE, params={"user": "me_user"}).json()
    assert plain["moves"]
    found: list[dict[str, Any]] = []

    def strip(value: Any) -> Any:
        if isinstance(value, dict):
            if "shown" in value:
                found.append(value["shown"])
            return {k: strip(v) for k, v in value.items() if k != "shown"}
        return [strip(v) for v in value] if isinstance(value, list) else value

    assert strip(printed) == plain
    assert found
    assert all(shown["projected"] == 99.0 for shown in found)
