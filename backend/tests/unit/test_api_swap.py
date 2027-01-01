"""``swap`` and ``player`` on a (fake) live Sleeper league and on an ESPN snapshot
(issue #1147): the waiver page's own numbers, asked about two named players."""

from __future__ import annotations

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.service import WaiverService
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import LEAGUE, MINE, ROUTE, install
from tests.unit.test_waiver_elimination_sleeper import LEAGUE as CHOP
from tests.unit.test_waiver_elimination_sleeper import live  # noqa: F401

USER = {"user": "me_user"}


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    install(fake_sleeper)
    return fake_sleeper


def _api(**settings: Any) -> TestClient:
    return TestClient(
        create_app(Settings(environment="test", api_requests_per_minute=100_000, **settings))
    )


def _swap(api: TestClient, **query: str) -> dict[str, Any]:
    response = api.get(f"{ROUTE}/swap", params={**USER, **query})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _page(api: TestClient) -> dict[str, Any]:
    response = api.get(f"{ROUTE}/waivers", params=USER)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


# ----------------------------------------------------------------- the same numbers


def _roster(league: FakeSleeperAPI, players: list[str], **team: Any) -> None:
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters[0] = {**rosters[0], "players": players, **team}


def _open_spot(league: FakeSleeperAPI) -> None:
    _roster(league, [p for p in MINE if p != "w2"])


def _ir_room(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE}"]["settings"]["reserve_slots"] = 1
    league.responses[f"/league/{LEAGUE}"]["settings"]["reserve_allow_out"] = 1


@pytest.mark.parametrize("setup", [lambda lg: None, _open_spot, _ir_room],
                         ids=["full roster", "open spot", "open IR slot"])  # fmt: skip
def test_every_first_move_the_page_suggests_gets_the_same_gain_from_swap(
    league: FakeSleeperAPI, setup: Any
) -> None:
    setup(league)
    with _api() as api:
        first = _page(api)["moves"][0]
        query = {"add": first["add"]["playerId"]}
        if first["drop"] is not None:
            query["drop"] = first["drop"]["playerId"]
        asked = _swap(api, **query)
        chosen = _swap(api, add=first["add"]["playerId"])
    assert asked["allowed"] is True, asked
    assert asked["gain"] == first["gain"]
    assert asked["drop"] == first["drop"]
    assert asked["toIr"] == first["toIr"]
    # no drop named: the page's own is picked and gives the same answer
    assert chosen["gain"] == first["gain"]
    assert chosen["drop"] == first["drop"]
    assert chosen["dropChosen"] is (first["drop"] is not None)
    assert chosen["toIr"] == first["toIr"]


def test_the_pages_own_trending_gains_match_too(league: FakeSleeperAPI) -> None:
    league.responses["/players/nfl/trending/add"] = [{"player_id": "fb", "count": 90}]
    with _api() as api:
        page = _page(api)
        trend = next(t for t in page["trending"] if t["player"]["playerId"] == "fb")
        query = {"add": "fb"}
        if trend["drop"] is not None:
            query["drop"] = trend["drop"]["playerId"]
        asked = _swap(api, **query)
    assert asked["gain"] == trend["gain"]
    assert asked["clearsFloor"] is trend["worthClaim"]


def test_the_same_numbers_in_a_chopped_league(live: FakeSleeperAPI) -> None:  # noqa: F811
    with _api() as api:
        route = f"/api/v1/sleeper/leagues/{CHOP}"
        page = api.get(f"{route}/waivers", params=USER).json()
        first = page["moves"][0]
        assert first["add"]["playerId"] == "chopped"  # a chopped team's players are free
        query = {**USER, "add": "chopped"}
        if first["drop"]:
            query["drop"] = first["drop"]["playerId"]
        asked = api.get(f"{route}/swap", params=query).json()
        assert asked["gain"] == first["gain"]
        assert asked["free"] is True
        # his chopped team does not own him
        assert asked["owner"] is None


def test_a_chopped_team_and_a_decided_league_get_no_swaps(live: FakeSleeperAPI) -> None:  # noqa: F811
    with _api() as api:
        route = f"/api/v1/sleeper/leagues/{CHOP}/swap"
        gone = api.get(route, params={"user": "gone", "add": "fa"}).json()
        assert gone["allowed"] is False
        assert gone["reasons"] == ["Your team has been knocked out of this guillotine league."]
        assert gone["gain"] is None
        alive = api.get(route, params={**USER, "add": "fa"}).json()
        assert alive["allowed"] is True


# ------------------------------------------------------------------------ questions


def test_a_free_agent_and_a_named_drop(league: FakeSleeperAPI) -> None:
    with _api() as api:
        body = _swap(api, add="Fay Free", drop="Rex Two")
    assert body["allowed"] is True
    assert body["reasons"] == []
    assert (body["add"]["playerId"], body["drop"]["playerId"]) == ("fa", "r2")
    assert body["free"] is True
    assert body["gain"] > 0
    assert body["gainThisWeek"] > 0
    assert body["weeks"] == 4
    assert body["week"] == 11
    assert body["bestDrop"]["playerId"] == "r2"
    assert body["basis"] == "helper"
    assert body["thisWeekSource"] == "Sleeper's projection for this week"
    assert "Sleeper alone" in body["laterWeeksSource"]
    assert body["projectionsAt"] is not None


def test_dropping_the_wrong_player_gains_less_and_says_who_is_better(
    league: FakeSleeperAPI,
) -> None:
    with _api() as api:
        good = _swap(api, add="fa", drop="r2")
        bad = _swap(api, add="fa", drop="q1")
    assert bad["gain"] < good["gain"]
    assert bad["bestDrop"]["playerId"] == "r2"
    assert bad["bestDropGain"] == good["gain"]
    assert bad["clearsFloor"] is False


def test_an_open_roster_spot_needs_no_drop(league: FakeSleeperAPI) -> None:
    _open_spot(league)
    with _api() as api:
        body = _swap(api, add="fa")
    assert body["allowed"] is True
    assert body["drop"] is None
    assert body["dropChosen"] is False
    assert body["bestDrop"] is None
    assert body["gain"] > 0


def test_a_player_on_another_team(league: FakeSleeperAPI) -> None:
    with _api() as api:
        body = _swap(api, add="Theo Theirs", drop="r3")
    assert body["allowed"] is False
    assert body["free"] is False
    assert body["owner"] == "The Rivals"
    assert body["reasons"] == ["Theo Theirs is on The Rivals, so he can't be added."]
    assert body["gain"] is None


def test_a_rival_without_a_team_name_is_a_number(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE}/users"] = []
    with _api() as api:
        assert _swap(api, add="theirs")["owner"] == "Team 2"


def test_my_own_player_given_as_the_add(league: FakeSleeperAPI) -> None:
    with _api() as api:
        body = _swap(api, add="Rex One")
    assert body["allowed"] is False
    assert body["reasons"] == ["Rex One is already on your team."]
    assert body["gain"] is None


def test_a_drop_who_is_not_mine(league: FakeSleeperAPI) -> None:
    with _api() as api:
        body = _swap(api, add="fa", drop="fb")
    assert body["allowed"] is False
    assert body["reasons"] == ["Fab Free is not on your team."]


def test_a_position_limit_is_a_reason(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE}"]["settings"]["position_limit_rb"] = 3
    with _api() as api:
        over = _swap(api, add="fa", drop="w2")
        fine = _swap(api, add="fa", drop="r3")
        waiting = _page(api)
    assert over["allowed"] is False
    assert over["overLimit"] == 3
    assert "at most 3 RB" in over["reasons"][0]
    assert over["gain"] is not None  # priced all the same
    assert fine["allowed"] is True
    page = waiting["moves"][0]
    assert (page["add"]["playerId"], page["drop"]["playerId"]) == ("fa", "r2")  # within it
    assert over["gain"] < page["gain"]


def test_a_player_in_an_ir_slot_is_no_drop(league: FakeSleeperAPI) -> None:
    _roster(league, [p for p in MINE if p != "r2"], reserve=["r2"])
    league.responses[f"/league/{LEAGUE}"]["settings"]["reserve_slots"] = 1
    with _api() as api:
        body = _swap(api, add="fa", drop="r2")
    assert body["allowed"] is False
    assert "IR slot" in body["reasons"][0]


def test_an_unknown_name_is_a_404(league: FakeSleeperAPI) -> None:
    with _api() as api:
        for key in ("add", "drop"):
            query = {**USER, "add": "fa", key: "Nobody Atall"}
            response = api.get(f"{ROUTE}/swap", params=query)
            assert response.status_code == 404
            assert "Nobody Atall" in response.json()["detail"]


def test_two_matches_are_a_422_with_both_choices(league: FakeSleeperAPI) -> None:
    with _api() as api:
        response = api.get(f"{ROUTE}/swap", params={**USER, "add": "Smith", "drop": "r3"})
        by_id = _swap(api, add="s1", drop="r3")
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert [c["playerId"] for c in detail["choices"]] == ["s1", "s2"]
    assert [c["name"] for c in detail["choices"]] == ["Sam Smith", "Sue Smith"]
    assert "id" in detail["message"]
    assert by_id["add"]["name"] == "Sam Smith"


@pytest.mark.parametrize("query", [{}, {"add": ""}, {"add": "x" * 81}, {"add": "fa", "drop": ""}])
def test_odd_questions_are_refused_before_sleeper(
    league: FakeSleeperAPI, query: dict[str, str]
) -> None:
    with _api() as api:
        assert api.get(f"{ROUTE}/swap", params={**USER, **query}).status_code == 422
        assert api.get(f"{ROUTE}/player", params={**USER, **query}).status_code == 422
        assert api.get(f"{ROUTE}/swap", params={"user": "../x", "add": "fa"}).status_code == 422
        bad = "/api/v1/sleeper/leagues/abc/swap"
        assert api.get(bad, params={**USER, "add": "fa"}).status_code == 422
    assert not any(".." in c for c in league.calls)


# -------------------------------------------------------------------------- player


def test_a_players_points_are_the_ones_on_the_waiver_page(league: FakeSleeperAPI) -> None:
    with _api() as api:
        page = _page(api)
        for mine in page["roster"]:
            answer = api.get(f"{ROUTE}/player", params={**USER, "name": mine["playerId"]}).json()
            assert answer["player"] == mine
            assert answer["status"] == "yours"
            assert answer["weeks"][0] == {
                "week": 11,
                "points": mine["counted"] or mine["projected"],
            }
        moves = {m["add"]["playerId"]: m["add"] for m in page["moves"]}
        free = api.get(f"{ROUTE}/player", params={**USER, "name": "fa"}).json()
    assert free["player"] == moves["fa"]
    assert free["status"] == "free"
    assert free["owner"] is None


def test_a_players_points_are_the_ones_on_the_lineup_page(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE}/matchups/11"] = []
    with _api() as api:
        lineup = api.get(f"{ROUTE}/lineup", params=USER)
        assert lineup.status_code == 200, lineup.text
        seats = [s["player"] for s in lineup.json()["best"] if s["player"] is not None]
        assert seats
        for seat in seats:
            answer = api.get(f"{ROUTE}/player", params={**USER, "name": seat["playerId"]}).json()
            assert answer["player"]["projected"] == seat["projected"]
            assert answer["player"]["counted"] == seat["counted"]
            assert answer["weeks"][0]["points"] == (seat["counted"] or seat["projected"])


def test_a_player_on_another_team_and_the_weeks_ahead(league: FakeSleeperAPI) -> None:
    with _api() as api:
        body = api.get(f"{ROUTE}/player", params={**USER, "name": "Theo Theirs"}).json()
    assert (body["status"], body["owner"]) == ("taken", "The Rivals")
    assert [w["week"] for w in body["weeks"]] == [11, 12, 13, 14]
    assert body["weeks"][0]["points"] == 30.0
    assert body["weeks"][1]["points"] < 30.0  # later weeks come from the season number
    assert "Sleeper alone" in body["laterWeeksSource"]
    assert body["thisWeekSource"] == "Sleeper's projection for this week"


def test_a_player_who_is_out(league: FakeSleeperAPI) -> None:
    with _api() as api:
        body = api.get(f"{ROUTE}/player", params={**USER, "name": "Rex Two"}).json()
    assert body["player"]["injury"] == "Out"
    assert body["weeks"][0]["points"] == 0.0


def test_player_names_and_ids(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert api.get(f"{ROUTE}/player", params={**USER, "name": "nobody"}).status_code == 404
        two = api.get(f"{ROUTE}/player", params={**USER, "name": "smith"})
        assert two.status_code == 422
        assert len(two.json()["detail"]["choices"]) == 2
        assert api.get(f"{ROUTE}/player", params={**USER, "name": "s2"}).status_code == 200


# --------------------------------------------------------------------- access, cache


def test_a_user_with_no_team_in_the_league_is_refused_as_on_the_waiver_page(
    league: FakeSleeperAPI,
) -> None:
    league.responses["/user/stranger"] = {"user_id": "999", "username": "stranger"}
    with _api() as api:
        waivers = api.get(f"{ROUTE}/waivers", params={"user": "stranger"})
        asked = api.get(f"{ROUTE}/swap", params={"user": "stranger", "add": "fa"})
        player = api.get(f"{ROUTE}/player", params={"user": "stranger", "name": "fa"})
    assert waivers.status_code == 404
    assert (asked.status_code, asked.json()) == (404, waivers.json())
    assert (player.status_code, player.json()) == (404, waivers.json())


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"/state/nfl": {"season": "2026", "season_type": "post", "week": 18}}, 409),
        ({"/state/nfl": {"season": "2027", "season_type": "regular", "week": 1}}, 409),
    ],
)
def test_when_there_is_nothing_to_ask_about(
    league: FakeSleeperAPI, change: dict[str, Any], status: int
) -> None:
    league.responses.update(change)
    with _api() as api:
        waivers = api.get(f"{ROUTE}/waivers", params=USER)
        swap = api.get(f"{ROUTE}/swap", params={**USER, "add": "fa"})
    assert (swap.status_code, swap.json()) == (status, waivers.json())


def test_the_routes_need_a_key_like_the_waiver_page(league: FakeSleeperAPI) -> None:
    token = "t" * 40
    with _api(api_token=token) as api:
        routes = [
            (f"{ROUTE}/waivers", USER),
            (f"{ROUTE}/swap", {**USER, "add": "fa"}),
            (f"{ROUTE}/player", {**USER, "name": "fa"}),
            ("/api/v1/espn/leagues/1/swap", {"add": "fa"}),
            ("/api/v1/espn/leagues/1/player", {"name": "fa"}),
        ]
        for route, query in routes:
            response = api.get(route, params=query)
            assert response.status_code == 401, route
        waivers = api.get(routes[0][0], params=USER)
        for route, query in routes[1:3]:
            assert api.get(route, params=query).json() == waivers.json()
        ok = api.get(
            f"{ROUTE}/swap",
            params={**USER, "add": "fa"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert ok.status_code == 200


def _reads(league: FakeSleeperAPI) -> int:
    """Calls to Sleeper for the league and its numbers (the weekly stats are read in the
    background, on their own schedule)."""
    return sum(1 for c in league.router.calls if "/stats/nfl/" not in str(c.request.url))


def test_a_repeat_question_reads_nothing_new_from_sleeper(league: FakeSleeperAPI) -> None:
    with _api() as api:
        started = time.perf_counter()
        first = _swap(api, add="fa", drop="r2")
        first_took = time.perf_counter() - started
        calls = _reads(league)
        started = time.perf_counter()
        again = _swap(api, add="fb", drop="r3")
        player = api.get(f"{ROUTE}/player", params={**USER, "name": "fa"})
        repeat_took = time.perf_counter() - started
        assert player.status_code == 200
        assert _reads(league) == calls  # the league, its rosters, users and the numbers
    assert first["gain"] != again["gain"]
    assert repeat_took < first_took


def test_a_refresh_after_the_cache_time_reads_the_league_again(league: FakeSleeperAPI) -> None:
    clock = [0.0]
    with _api() as api:
        from ontheclock.waivers.swap_sleeper import CACHE_SECONDS, SwapReads

        api.app.state.swap_reads = SwapReads(monotonic=lambda: clock[0])  # type: ignore[attr-defined]
        _swap(api, add="fa")
        calls = _reads(league)
        clock[0] = CACHE_SECONDS - 1
        _swap(api, add="fa")
        assert _reads(league) == calls
        # a rival's pickup is seen once the kept read is too old
        _roster(league, [p for p in MINE if p != "r3"])
        clock[0] = CACHE_SECONDS + 1
        body = _swap(api, add="fa")
        assert _reads(league) > calls
        assert body["drop"] is None  # he has an open spot now


@pytest.mark.parametrize("level", ["off", "owner"])
def test_the_stand_in_switch_is_read_as_the_waiver_page_reads_it(
    league: FakeSleeperAPI,
    monkeypatch: pytest.MonkeyPatch,
    level: str,
) -> None:
    from ontheclock.waivers.service import WaiverService

    seen: list[bool] = []
    real = WaiverService.advice_inputs

    async def spy(self: WaiverService, *args: Any, **kwargs: Any) -> Any:
        seen.append(kwargs["owner"])
        return await real(self, *args, **kwargs)

    monkeypatch.setattr(WaiverService, "advice_inputs", spy)
    with _api(features=f"stand_in={level}") as api:
        _page(api)
        _swap(api, add="fa")
        assert api.get(f"{ROUTE}/player", params={**USER, "name": "Fay Free"}).status_code == 200
    assert len(seen) == 2  # the page, then one read for swap and player together
    assert seen[0] is seen[1] is (level != "off")


async def test_old_reads_are_let_go_and_only_a_few_are_kept() -> None:
    from types import SimpleNamespace
    from typing import cast

    from ontheclock.waivers.service import WaiverService
    from ontheclock.waivers.swap_sleeper import CACHE_KEPT, CACHE_SECONDS, SwapReads

    clock = [0.0]
    reads = SwapReads(monotonic=lambda: clock[0])

    async def advice_inputs(*args: Any, **kwargs: Any) -> Any:
        return object()

    async def league_users(league_id: str) -> Any:
        return []

    service = cast(
        WaiverService,
        SimpleNamespace(advice_inputs=advice_inputs, league_users=league_users),
    )
    import ontheclock.waivers.swap_sleeper as module

    monkey = pytest.MonkeyPatch()
    monkey.setattr(module, "sleeper_context", lambda read, users: object())
    try:
        for n in range(CACHE_KEPT + 10):
            await reads.context(service, str(n), "me", lines=None, owner=False)
        assert len(reads._kept) == CACHE_KEPT
        assert set(reads._kept) == {(str(n), "me", False) for n in range(10, CACHE_KEPT + 10)}
        clock[0] = CACHE_SECONDS + 1
        await reads.context(service, "new", "me", lines=None, owner=False)
        assert list(reads._kept) == [("new", "me", False)]  # the old ones were let go
        clock[0] = 3 * CACHE_SECONDS
        reads._forget_old()
        assert not reads._kept
    finally:
        monkey.undo()


# ------------------------------------------------- part of a name, and the printed number


@pytest.mark.parametrize(
    ("asked", "names"),
    [
        ("theo the", ["Theo Theirs"]),
        ("sam smi", ["Sam Smith"]),
        ("smit", ["Sam Smith", "Sue Smith"]),
        ("smith", ["Sam Smith", "Sue Smith"]),  # whole words, as before
    ],
)
def test_part_of_a_name_finds_him(league: FakeSleeperAPI, asked: str, names: list[str]) -> None:
    with _api() as api:
        body = api.get(f"{ROUTE}/player", params={**USER, "name": asked}).json()
    found = (
        [c["name"] for c in body["detail"]["choices"]]
        if "detail" in body
        else [body["player"]["name"]]
    )
    assert found == names


@pytest.mark.parametrize("asked", ["sm", "s th", "mith", "theo smi"])
def test_part_of_a_name_needs_three_letters_and_the_start_of_each_word(
    league: FakeSleeperAPI, asked: str
) -> None:
    with _api() as api:
        assert api.get(f"{ROUTE}/player", params={**USER, "name": asked}).status_code == 404


def test_a_players_printed_number_comes_beside_the_advices(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #1470: the card on Waivers prints what the other pages print for this week."""

    async def shown(*args: object, **kwargs: object) -> dict[str, LivePlayer]:
        return {"fa": LivePlayer("fa", "fa", Position.WR, "DEN", None, 99.0, 99.0, share=0.5)}

    with _api() as api:
        before = api.get(f"{ROUTE}/player", params={**USER, "name": "fa"}).json()
        monkeypatch.setattr(WaiverService, "shown_numbers", shown)
        after = api.get(f"{ROUTE}/player", params={**USER, "name": "fa"}).json()
    assert after["player"].pop("shown") == {"projected": 99.0, "counted": 49.5}
    assert after == before
