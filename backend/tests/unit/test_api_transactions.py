"""The transaction report card routes: a (fake) live Sleeper league and an ESPN history."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.api import transactions as transactions_api
from ontheclock.api.transactions import TransactionCard
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.transactions.grade import TeamTotal
from ontheclock.transactions.profiles import Profile
from ontheclock.transactions.regret import RegretCard, TeamRegret, WeekRegret
from ontheclock.transactions.report import Card
from ontheclock.transactions.service import TransactionsNotReadyError
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import read_player_list, whole_list

LEAGUE = "1180000000000000777"
ROUTE = f"/api/v1/sleeper/leagues/{LEAGUE}/transactions"
POINTS = {"star": 20.0, "bad1": 6.0, "bad2": 5.0, "bad3": 5.0, "other": 8.0}
POOL = ["star", "bad1", "bad2", "bad3", "other"]


def _row(pid: str) -> dict[str, Any]:
    return {"player_id": pid, "stats": {"pts_std": 1}, "player": {
        "first_name": "P", "last_name": pid, "position": "RB", "team": "KC"}}  # fmt: skip


def _matchup(roster_id: int, players: list[str]) -> dict[str, Any]:
    by = sorted(players, key=lambda p: -POINTS[p])
    total = sum(POINTS[p] for p in by[:2])
    return {"roster_id": roster_id, "matchup_id": 1, "points": total, "starters": by[:2],
            "players": players, "players_points": {p: POINTS[p] for p in players}}  # fmt: skip


TRADE = {
    "type": "trade", "status": "complete", "leg": 1, "roster_ids": [1, 2],
    "adds": {"star": 1, "bad1": 2, "bad2": 2, "bad3": 2},
    "drops": {"bad1": 1, "bad2": 1, "bad3": 1, "star": 2},
}  # fmt: skip


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    before = (["bad1", "bad2", "bad3", "other"], ["star"])
    after = (["star", "other"], ["bad1", "bad2", "bad3"])
    r = fake_sleeper.responses
    r[f"/league/{LEAGUE}"] = {
        "league_id": LEAGUE, "season": "2026", "total_rosters": 2,
        "roster_positions": ["RB", "RB", "BN"], "scoring_settings": {},
        "settings": {"type": 0, "playoff_week_start": 15, "playoff_teams": 1},
    }  # fmt: skip
    r[f"/league/{LEAGUE}/rosters"] = [
        {"roster_id": 1, "owner_id": "1", "players": after[0], "settings": {}},
        {"roster_id": 2, "owner_id": "2", "players": after[1], "settings": {}},
    ]
    r["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 4}
    for week in (1, 2, 3):
        a, b = before if week == 1 else after
        r[f"/league/{LEAGUE}/matchups/{week}"] = [_matchup(1, a), _matchup(2, b)]
        r[f"/league/{LEAGUE}/transactions/{week}"] = [TRADE] if week == 1 else []
    fake_sleeper.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
        side_effect=lambda request: httpx.Response(200, json=[_row(p) for p in POOL])
    )
    return fake_sleeper


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def test_the_sleeper_three_for_one_is_graded_for_the_star(league: FakeSleeperAPI) -> None:
    with _api() as api:
        response = api.get(ROUTE)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["weeksGraded"] == 3
        trade = body["moves"][0]
        assert trade["kind"] == "trade"
        assert trade["winner"] == 1
        sides = {s["team"]: s for s in trade["sides"]}
        assert sides[1]["gets"] == ["P star"]
        assert sides[1]["gain"] > 0 > sides[2]["gain"]
        # Team 1: star 20 + other 8 against other 8 + bad1 6 = +14 a week for 2 weeks.
        # Team 2: bad1 6 + bad2 5 against star 20 alone = -9 a week.
        assert (sides[1]["gain"], sides[2]["gain"]) == (28.0, -18.0)
        what = body["whatif"]
        assert what["playoffTeams"] == 1
        assert what["regularWeeks"] == 14
        assert [(g["week"], g["homeScore"], g["awayScore"]) for g in what["games"]] == [
            (1, 14.0, 20.0),
            (2, 28.0, 11.0),
            (3, 28.0, 11.0),
        ]
        cell = next(c for c in what["cells"] if (c["team"], c["week"]) == (1, 2))
        assert cell["effects"] == [0.0, -14.0]
        calls = len(league.calls)
        assert api.get(ROUTE).status_code == 200
        assert len(league.calls) == calls  # kept for a few minutes


def test_each_asker_gets_their_own_team_from_one_read_of_the_league(
    league: FakeSleeperAPI,
) -> None:
    league.responses["/user/ann"] = {"user_id": "1", "username": "ann"}
    league.responses["/user/bob"] = {"user_id": "2", "username": "bob"}
    league.responses["/user/visitor"] = {"user_id": "9", "username": "visitor"}
    with _api() as api:
        mine = {u: api.get(ROUTE, params={"user": u}).json().get("mine") for u in ("ann", "bob")}
        assert mine == {"ann": 1, "bob": 2}
        # Not in the league, no such user, and nobody named: no team, never an error.
        for user in ("visitor", "nobody"):
            answer = api.get(ROUTE, params={"user": user})
            assert (answer.status_code, answer.json().get("mine")) == (200, None)
        assert api.get(ROUTE).json().get("mine") is None
        league.broken["/user/broken"] = 500
        assert api.get(ROUTE, params={"user": "broken"}).json().get("mine") is None
        assert api.get(ROUTE, params={"user": "bad name"}).status_code == 422
    assert league.calls.count(f"/league/{LEAGUE}") == 1
    assert league.calls.count(f"/league/{LEAGUE}/rosters") == 1


def test_a_team_with_no_moves_is_still_the_askers(league: FakeSleeperAPI) -> None:
    league.responses["/user/bob"] = {"user_id": "2", "username": "bob"}
    for week in (1, 2, 3):
        league.responses[f"/league/{LEAGUE}/transactions/{week}"] = []
    with _api() as api:
        card = api.get(ROUTE, params={"user": "bob"}).json()
    assert card["teams"] == []
    assert card["mine"] == 2


def test_a_league_before_week_one_has_no_card(league: FakeSleeperAPI) -> None:
    for week in (1, 2, 3):
        league.responses[f"/league/{LEAGUE}/matchups/{week}"] = []
    with _api() as api:
        assert api.get(ROUTE).status_code == 409


def test_odd_league_ids_never_reach_sleeper(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert api.get("/api/v1/sleeper/leagues/abc/transactions").status_code == 422


def _history() -> dict[str, Any]:
    def week(n: int, a: list[int], b: list[int]) -> dict[str, Any]:
        def team(i: int, ps: list[int]) -> dict[str, Any]:
            pts = {str(p): float(p) for p in ps}
            return {"id": i, "players": ps, "starters": sorted(ps, reverse=True)[:2], "points": pts}

        return {"week": n, "teams": [team(1, a), team(2, b)]}

    return {
        "season": 2026,
        "lineupSlotCounts": {"2": 2, "20": 2},
        "weeks": [week(1, [1, 2, 3], [20]), week(2, [20, 3], [1, 2])],
        "moves": [{"kind": "trade", "week": 1, "sides": [
            {"team": 1, "gets": [20], "gives": [1, 2]},
            {"team": 2, "gets": [1, 2], "gives": [20]}]}],
        "players": [{"id": i, "fullName": f"P{i}", "defaultPositionId": 2} for i in (1, 2, 3, 20)],
    }  # fmt: skip


def test_the_espn_history_is_graded_and_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    with _api() as api:
        url = "/api/v1/espn/leagues/555/transactions"
        assert api.get(url).status_code == 404
        response = api.post(url, json=_history())
        assert response.status_code == 200, response.text
        trade = response.json()["moves"][0]
        # Week 2: team 1 starts 20 + 3 = 23 against 3 + 2 = 5 (+18); team 2 starts 1 + 2 = 3
        # against 20 (-17).
        assert trade["winner"] == 1
        assert {s["team"]: s["gain"] for s in trade["sides"]} == {1: 18.0, 2: -17.0}
        assert api.get(url).json()["moves"][0]["winner"] == 1
        # Each team's profile: the trade counts for both, and lineups were known.
        profiles = {p["team"]: p for p in response.json()["profiles"]}
        assert profiles[1]["trades"] == profiles[2]["trades"] == 1
        assert profiles[1]["tradeNet"] == 18.0
        assert profiles[2]["tradeNet"] == -17.0
        assert profiles[1]["lineupEfficiency"] is not None
        assert profiles[1]["dropRegret"] is None


@pytest.mark.parametrize(("team", "mine"), [(2, 2), (77, None), (None, None)])
def test_the_espn_answer_names_the_team_the_read_belongs_to(
    monkeypatch: pytest.MonkeyPatch, team: int | None, mine: int | None
) -> None:
    monkeypatch.setattr(transactions_api, "own_team", lambda app, caller, league: team)
    with _api() as api:
        url = "/api/v1/espn/leagues/555/transactions"
        assert api.post(url, json=_history()).status_code == 200
        assert api.get(url).json().get("mine") == mine


def test_the_espn_history_carries_the_what_if_schedule() -> None:
    history = _history() | {
        "games": [
            {"week": 1, "home": 1, "away": 2, "homeScore": 10.0, "awayScore": 20.0},
            {"week": 2, "home": 1, "away": 2, "homeScore": 23.0, "awayScore": 3.0},
        ],
        "regularWeeks": 14,
        "playoffTeams": 1,
    }
    with _api() as api:
        url = "/api/v1/espn/leagues/555/transactions"
        assert api.get(url).status_code == 404
        card = api.post(url, json=history).json()
        what = card["whatif"]
        assert what["teams"] == [1, 2]
        assert what["playoffTeams"] == 1
        assert len(what["games"]) == 2
        assert len(what["trades"]) == 1
        # Week 2, team 1: real lineup 20 + 3 = 23, without the trade 3 + 2 = 5 (-18).
        cell = next(c for c in what["cells"] if (c["team"], c["week"]) == (1, 2))
        assert cell["effects"] == [0.0, -18.0]
        assert api.get(url).json()["whatif"]["games"][0]["homeScore"] == 10.0
        # An older extension sends no schedule: the card has no what-if.
        assert api.post(url, json=_history()).json()["whatif"] is None


@pytest.mark.parametrize(
    "change",
    [
        {"regularWeeks": 0},
        {"playoffTeams": 99},
        {"games": [{"week": 1, "home": 1, "away": 2, "homeScore": 1e9, "awayScore": 1}]},
        {"games": [{"week": 99, "home": 1, "away": 2, "homeScore": 1, "awayScore": 1}]},
    ],
)
def test_an_unusable_schedule_is_refused(change: dict[str, Any]) -> None:
    with _api() as api:
        response = api.post("/api/v1/espn/leagues/555/transactions", json=_history() | change)
        assert response.status_code == 422


def test_the_espn_history_carries_schedule_luck() -> None:
    history = _history() | {
        "games": [
            {"week": 1, "home": 1, "away": 2, "homeScore": 30, "awayScore": 20},
            {"week": 2, "home": 1, "away": 2, "homeScore": 10, "awayScore": 15},
            {"week": 3, "home": 1, "away": 2, "homeScore": 99, "awayScore": 1},
        ],
        "regularWeeks": 2,
    }
    with _api() as api:
        url = "/api/v1/espn/leagues/555/transactions"
        assert api.post(url, json=history).status_code == 200
        luck = api.get(url).json()["luck"]
        assert luck["weeks"] == [1, 2]  # the playoff week 3 is left out
        assert {t["team"]: (t["wins"], t["expectedWins"], t["luck"]) for t in luck["teams"]} == {
            1: (1, 1.0, 0.0),
            2: (1, 1.0, 0.0),
        }
        assert luck["teams"][0]["byWeek"] == [0.0, 0.0]
        assert api.post(url, json=_history()).json()["luck"] is None  # no schedule sent


def test_espn_team_names_come_back_on_the_card() -> None:
    history = _history() | {"teams": [{"id": 1, "name": " Little Lambs "}, {"id": 2, "name": ""}]}
    with _api() as api:
        url = "/api/v1/espn/leagues/555/transactions"
        assert api.post(url, json=history).json()["teamNames"] == {"1": "Little Lambs"}
        assert api.get(url).json()["teamNames"] == {"1": "Little Lambs"}
        # An older extension sends no names: the card still works.
        assert api.post(url, json=_history()).json()["teamNames"] == {}


def test_an_espn_defense_has_a_negative_id() -> None:
    history = _history()
    for week in history["weeks"]:
        team = week["teams"][0]
        team["players"].append(-16007)
        team["starters"].append(-16007)
        team["points"]["-16007"] = 9.0
    history["players"].append({"id": -16007, "fullName": "Broncos D/ST", "defaultPositionId": 16})
    with _api() as api:
        response = api.post("/api/v1/espn/leagues/555/transactions", json=history)
        assert response.status_code == 200, response.text


@pytest.mark.parametrize(
    "change",
    [
        {"moves": [{"kind": "trade", "week": 1, "sides": []}]},
        {"lineupSlotCounts": {"20": 3}},
        {"weeks": []},
    ],
)
def test_unusable_espn_histories_are_refused(change: dict[str, Any]) -> None:
    with _api() as api:
        response = api.post("/api/v1/espn/leagues/555/transactions", json=_history() | change)
        assert response.status_code == 422


def test_too_many_moves_are_refused_and_grading_runs_one_at_a_time() -> None:
    from ontheclock.transactions.espn import MAX_MOVES

    move = _history()["moves"][0]
    with _api() as api:
        too_many = _history() | {"moves": [move] * (MAX_MOVES + 1)}
        assert api.post("/api/v1/espn/leagues/555/transactions", json=too_many).status_code == 422
        ok = _history() | {"moves": [move] * MAX_MOVES}
        assert api.post("/api/v1/espn/leagues/555/transactions", json=ok).status_code == 200
        from ontheclock.api.transactions import grading_slot

        slot = grading_slot(api.app)  # type: ignore[arg-type]
        assert slot._value == 1  # released after each grading


def test_histories_are_read_by_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ontheclock.api import transactions as module

    monkeypatch.setattr(module, "_caller_key", lambda request: "second")
    with _api() as api:
        url = "/api/v1/espn/leagues/555/transactions"
        module._reading(api.app).add("first")  # type: ignore[arg-type]
        assert api.post(url, json=_history()).status_code == 200


def test_an_account_sends_one_history_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    from ontheclock.api import transactions as module

    monkeypatch.setattr(module, "_caller_key", lambda request: "me")
    with _api() as api:
        url = "/api/v1/espn/leagues/555/transactions"
        module._reading(api.app).add("me")  # type: ignore[arg-type]
        busy = api.post(url, json=_history())
        assert busy.status_code == 429
        assert busy.headers["Retry-After"] == "10"
        module._reading(api.app).discard("me")  # type: ignore[arg-type]
        assert api.post(url, json=_history()).status_code == 200


def test_only_so_many_histories_are_read_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    from ontheclock.api import transactions as module

    monkeypatch.setattr(module, "_caller_key", lambda request: "late")
    with _api() as api:
        url = "/api/v1/espn/leagues/555/transactions"
        reading = module._reading(api.app)  # type: ignore[arg-type]
        reading.update(f"other{n}" for n in range(module.HISTORIES_READ_AT_ONCE))
        assert api.post(url, json=_history()).status_code == 429
        reading.pop()
        assert api.post(url, json=_history()).status_code == 200
        assert len(reading) == module.HISTORIES_READ_AT_ONCE - 1  # its place was given back


def test_a_history_waits_for_the_grading_slot_instead_of_being_turned_away() -> None:
    import asyncio
    import threading

    from ontheclock.api.transactions import grading_slot

    with _api() as api:
        url = "/api/v1/espn/leagues/555/transactions"
        slot = grading_slot(api.app)  # type: ignore[arg-type]
        asyncio.run(slot.acquire())  # one is being graded
        release = threading.Timer(0.3, slot.release)
        release.start()
        try:
            assert api.post(url, json=_history()).status_code == 200
        finally:
            release.cancel()


def test_a_refused_history_gives_the_slot_back() -> None:
    with _api() as api:
        url = "/api/v1/espn/leagues/555/transactions"
        assert api.post(url, json=_history() | {"weeks": []}).status_code == 422
        assert api.post(url, json=_history()).status_code == 200


def test_a_history_that_is_sent_too_slowly_is_cut_off(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from ontheclock.api import transactions as module

    async def never(request: Any, limit: int) -> bytes:
        await asyncio.sleep(60)
        return b""

    monkeypatch.setattr(module, "_body", never)
    monkeypatch.setattr(module, "BODY_SECONDS", 0.05)
    with _api() as api:
        url = "/api/v1/espn/leagues/555/transactions"
        assert api.post(url, json=_history()).status_code == 408
        monkeypatch.undo()
        assert api.post(url, json=_history()).status_code == 200  # the slot was given back


def test_the_card_counts_points_left_on_the_bench() -> None:
    history = _history()
    # Week 1, team 2 holds only player 20 (starts him): no regret. Team 1 holds 1, 2, 3 and
    # starts the best two (3, 2): none. Week 2, team 1 starts 20 and 3 (best); team 2 starts
    # 1 and 2 (best). Force a bad lineup: team 1 starts 1 and 2 in week 1.
    history["weeks"][0]["teams"][0]["starters"] = [1, 2]
    history["games"] = [
        {"week": 1, "home": 1, "away": 2, "homeScore": 3.0, "awayScore": 4.0},
        {"week": 2, "home": 1, "away": 2, "homeScore": 23.0, "awayScore": 3.0},
    ]
    history["regularWeeks"] = 2
    with _api() as api:
        response = api.post("/api/v1/espn/leagues/555/transactions", json=history)
        assert response.status_code == 200, response.text
        regret = response.json()["regret"]
        assert regret["opponentsKnown"] is True
        assert regret["weeks"] == 2
        top = regret["teams"][0]
        assert (top["team"], top["regret"], top["winsLost"]) == (1, 2.0, 0)
        assert regret["blunders"][0]["benched"] == ["P3 3.0"]
        assert api.get("/api/v1/espn/leagues/555/transactions").json()["regret"] == regret


def test_a_history_from_a_newer_extension_is_graded_the_same() -> None:
    """The extension and the server update apart. Fields this server doesn't know yet,
    at the top and deep inside, are read past: the card is the one the known fields give
    (they once got a 422 and left the trades card empty)."""
    newer = _history() | {"schemaVersion": 3, "draftOrder": [1, 2]}
    newer["weeks"][0]["teams"][0]["bench"] = [3]
    newer["moves"][0]["proposedDate"] = 1765000000000
    newer["moves"][0]["sides"][0]["faab"] = 12
    newer["players"][0]["proTeamId"] = 7
    with _api() as api:
        url = "/api/v1/espn/leagues/555/transactions"
        known = api.post(url, json=_history())
        response = api.post(url, json=newer)
        assert response.status_code == 200, response.text
        assert response.json()["moves"] == known.json()["moves"]
        assert response.json()["profiles"] == known.json()["profiles"]


def test_a_history_may_be_one_and_a_half_megabytes() -> None:
    body = json.dumps(_history()).encode()
    url = "/api/v1/espn/leagues/555/transactions"
    headers = {"content-type": "application/json"}
    with _api() as api:
        whole = body + b" " * (1_500_000 - len(body))
        assert api.post(url, content=whole, headers=headers).status_code == 200
        assert api.post(url, content=whole + b" ", headers=headers).status_code == 413


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [
        (NotFoundError("no such league"), 404, "no such league"),
        (TransactionsNotReadyError("no week has been played yet"), 409,
         "no week has been played yet"),
        (UnexpectedPayloadError("odd"), 502, "Unexpected data from Sleeper"),
        (PlatformUnavailableError("down"), 503, "Sleeper is unavailable"),
    ],
)  # fmt: skip
def test_sleeper_failures_have_their_own_status(error: Exception, status: int, detail: str) -> None:
    class Failing:
        async def report(self, league_id: str) -> object:
            raise error

    with _api() as api:
        api.app.state.transactions = Failing()  # type: ignore[attr-defined]
        response = api.get(ROUTE)
        assert response.status_code == status
        assert response.json()["detail"] == detail


def test_an_espn_history_with_no_played_week_is_not_ready() -> None:
    history = _history()
    for week in history["weeks"]:
        for team in week["teams"]:
            team["starters"] = []
    with _api() as api:
        response = api.post("/api/v1/espn/leagues/555/transactions", json=history)
        assert response.status_code == 409
        assert response.json()["detail"] == "no week has been played yet"


def test_an_espn_history_that_cannot_be_read_is_unusable(monkeypatch: pytest.MonkeyPatch) -> None:
    from ontheclock.api import transactions as module

    def broken(snapshot: object) -> object:
        raise ValueError("bad")

    monkeypatch.setattr(module, "espn_input", broken)
    with _api() as api:
        response = api.post("/api/v1/espn/leagues/555/transactions", json=_history())
        assert response.status_code == 422
        assert response.json()["detail"] == "unusable league history"


def test_the_card_rounds_totals_to_tenths_weeks_to_hundredths_and_rates_to_thousandths() -> None:
    card = Card(
        (),
        (TeamTotal(1, trades=1.234, waivers=2.345, moves=3),),
        1,
        profiles=(Profile(1, 0, 0.0, 3, 1, None, 0.12345, 0.0, 1, ()),),
        regret=RegretCard(
            (TeamRegret(1, (WeekRegret(1, 10.0400001, 12.36, 2.32, None, False),)),), (), 1, False
        ),
    )
    out = TransactionCard.of(card).model_dump(by_alias=True)
    team = out["teams"][0]
    assert (team["trades"], team["waivers"], team["total"]) == (1.2, 2.3, 3.6)
    profile = out["profiles"][0]
    assert (profile["hitRate"], profile["lineupEfficiency"]) == (0.333, 0.123)
    regret = out["regret"]["teams"][0]
    assert (regret["regret"], regret["actual"], regret["best"]) == (2.3, 10.0, 12.4)
    week = regret["weeks"][0]
    # A week's score is the score as it was: the yearbook's records print it.
    assert (week["regret"], week["actual"], week["best"]) == (2.3, 10.04, 12.36)


@pytest.mark.parametrize(("finished", "weeks"), [(2, [1, 2]), (0, None)])
def test_the_espn_week_being_played_is_not_in_the_luck_table(
    finished: int, weeks: list[int] | None
) -> None:
    # The history holds weeks 1 and 2; ESPN lists the next week's score so far too. With
    # no finished game at all there is no table, and no error.
    games = [
        {"week": w, "home": 1, "away": 2, "homeScore": 12.0, "awayScore": 45.0}
        for w in [*range(1, finished + 1), 3]
    ]
    with _api() as api:
        url = "/api/v1/espn/leagues/555/transactions"
        response = api.post(url, json=_history() | {"games": games, "regularWeeks": 14})
        assert response.status_code == 200, response.text
        luck = response.json()["luck"]
        assert (None if luck is None else luck["weeks"]) == weeks


def test_a_defender_without_a_projection_is_named_from_sleepers_list(
    league: FakeSleeperAPI,
) -> None:
    league.responses["/players/nfl"] = whole_list({
        "lb1": {"player_id": "lb1", "first_name": "Bobby", "last_name": "Backer",
                "position": "LB", "team": "WAS", "active": True},
    })  # fmt: skip
    pickup = {"type": "free_agent", "status": "complete", "leg": 1, "roster_ids": [1],
              "adds": {"lb1": 1}, "drops": None}  # fmt: skip
    league.responses[f"/league/{LEAGUE}/transactions/1"] = [TRADE, pickup]
    with _api() as api:
        read_player_list(api)
        body = api.get(ROUTE).json()
    shown = json.dumps(body)
    assert '"name": "Bobby Backer"' in shown
    assert "Unknown player" not in shown
