"""The trade analyzer's routes, the Sleeper and ESPN league readers, and the store."""

from __future__ import annotations

import gc
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.api import trades as trades_api
from ontheclock.api.trades import _account_lock
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.trades.analysis import analyze_trade, confidence
from ontheclock.trades.espn import espn_trade_league
from ontheclock.trades.finder import Idea
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.sleeper import TradeService, sleeper_league
from ontheclock.trades.store import (
    KEEP_SECONDS,
    MAX_CALLERS,
    MAX_LEAGUES_PER_CALLER,
    TradeLeagueStore,
)
from ontheclock.waivers.espn import EspnWaiverSnapshot
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import read_player_list, whole_list
from tests.trade_helpers import make_league
from tests.unit.test_waiver_espn import LEAGUE as ESPN_LEAGUE
from tests.unit.test_waiver_espn import _snapshot

LEAGUE = "1180000000000000777"
ROUTE = f"/api/v1/sleeper/leagues/{LEAGUE}"
ME = "100000000000000001"
AT = datetime(2026, 12, 15, 12, tzinfo=UTC)


def _row(pid: str, pos: str, pts: float, status: str | None = None) -> dict[str, Any]:
    return {"player_id": pid, "stats": {"pts_std": pts}, "updated_at": 1_797_000_000_000,
            "player": {"first_name": "P", "last_name": pid, "position": pos, "team": "KC",
                       "injury_status": status}}  # fmt: skip


PROJECTED = [
    _row("q1", "QB", 20), _row("r1", "RB", 14), _row("w1", "WR", 12),
    _row("q2", "QB", 18), _row("r2", "RB", 25), _row("w2", "WR", 9),
    _row("fa", "RB", 4), _row("fw", "WR", 3), _row("fq", "QB", 7),
]  # fmt: skip


def _roster(rid: int, owner: str, players: list[str], wins: int, **extra: Any) -> dict[str, Any]:
    return {"roster_id": rid, "owner_id": owner, "players": players,
            "settings": {"wins": wins, "losses": 8 - wins, "fpts": 900 - 10 * rid,
                         "fpts_decimal": 50}, **extra}  # fmt: skip


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    fake_sleeper.responses.update({
        f"/league/{LEAGUE}": {
            "league_id": LEAGUE, "season": "2026",
            "roster_positions": ["QB", "RB", "WR", "FLEX", "BN", "BN"],
            "scoring_settings": {"rec": 1.0},
            "settings": {"playoff_teams": 2, "playoff_week_start": 15},
        },
        f"/league/{LEAGUE}/rosters": [
            _roster(1, ME, ["q1", "r1", "w1"], 6),
            _roster(2, "2", ["q2", "r2", "w2"], 5, reserve=["w2"]),
        ],
        f"/league/{LEAGUE}/users": [
            {"user_id": ME, "display_name": "Me", "metadata": {"team_name": "Mine"}},
            {"user_id": "2", "display_name": "Them"},
        ],
        "/state/nfl": {"season": "2026", "season_type": "regular", "week": 9},
        "/user/me_user": {"user_id": ME, "username": "me_user"},
    })  # fmt: skip
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        fake_sleeper.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=PROJECTED)
        )
    return fake_sleeper


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def test_the_sleeper_league_lists_teams_players_and_points(league: FakeSleeperAPI) -> None:
    with _api() as api:
        body = api.get(f"{ROUTE}/trade-league", params={"user": "me_user"}).json()
    assert body["week"] == 9
    assert body["weeksCounted"] == 6
    mine, theirs = body["teams"]
    assert (mine["label"], mine["mine"], mine["record"]) == ("Mine", True, "6-2")
    assert (theirs["label"], theirs["mine"]) == ("Team 2", False)
    assert theirs["reserve"] == ["w2"]
    assert [p["playerId"] for p in theirs["players"]] == ["r2", "q2", "w2"]  # IR last
    assert theirs["players"][0]["rosPoints"] > theirs["players"][1]["rosPoints"] > 0
    assert body["projectionsAt"] is not None


def test_a_trade_through_the_sleeper_route(league: FakeSleeperAPI) -> None:
    request = {"teamA": "1", "teamB": "2", "aGives": ["r1"], "bGives": ["r2"]}
    with _api() as api:
        response = api.post(f"{ROUTE}/trade-analysis", json=request)
    assert response.status_code == 200, response.text
    body = response.json()
    mine, theirs = body["sides"]
    assert mine["gets"][0]["playerId"] == "r2"
    assert mine["value"] > 0 > theirs["value"]
    assert mine["pointsDelta"] == pytest.approx(-theirs["pointsDelta"], abs=0.2)
    # changes are shown scaled; the raw totals they come from are not
    raw = mine["pointsGot"] - mine["pointsGiven"]
    assert mine["pointsDelta"] == pytest.approx(0.71 * raw, abs=0.11)
    assert mine["pointsGot"] == theirs["pointsGiven"]
    assert "sumWeight" not in body
    assert mine["value"] == pytest.approx(mine["lineupDelta"], abs=0.11)
    assert mine["lineupDelta"] == pytest.approx(
        0.71 * (mine["lineupAfter"] - mine["lineupBefore"]), abs=0.11
    )
    assert not {"oddsBefore", "oddsAfter"} & mine.keys()  # odds stay off
    sure = body["confidence"]
    assert sure["favoured"] == mine["teamId"]
    assert sure["gap"] == pytest.approx(mine["value"] - theirs["value"], abs=0.11)
    assert sure["rate"] == pytest.approx(confidence(sure["gap"] / 0.71, 6, 2), abs=0.001)
    assert body["weeksCounted"] == 6


@pytest.mark.parametrize("kind", [0, 1, 2])
def test_the_trade_league_says_whether_the_league_keeps_players(
    league: FakeSleeperAPI, kind: int
) -> None:
    league.responses[f"/league/{LEAGUE}"]["settings"]["type"] = kind
    with _api() as api:
        body = api.get(f"{ROUTE}/trade-league", params={"user": "me_user"}).json()
    assert body["keepsPlayers"] is (kind != 0)


def test_scaling_the_points_shown_changes_no_winner_and_no_confidence() -> None:
    league = make_league()
    result = analyze_trade(league, "1", "2", ["r1"], ["r2"])
    out = trades_api.analysis_out(league, result)
    assert out.confidence.favoured == result.favoured.team_id
    assert out.confidence.rate == result.confidence
    assert out.confidence.gap == round(0.71 * result.gap, 1)
    for side, raw in zip(out.sides, result.sides, strict=True):
        assert side.value == round(0.71 * raw.value, 1)
        assert side.lineup_delta == round(0.71 * raw.lineup_delta, 1)
        assert side.points_delta == round(0.71 * raw.points_delta, 1)


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"teamA": "1", "teamB": "1", "aGives": ["r1"], "bGives": []}, 422),
        ({"teamA": "1", "teamB": "2", "aGives": ["r2"], "bGives": []}, 422),
        ({"teamA": "1", "teamB": "7", "aGives": ["r1"], "bGives": []}, 422),
        ({"teamA": "1", "teamB": "2", "aGives": [], "bGives": []}, 422),
        ({"teamA": "x", "teamB": "2", "aGives": ["r1"], "bGives": []}, 422),
        ({"teamA": "1", "teamB": "2", "aGives": ["r1"], "bGives": [], "extra": 1}, 422),
    ],
)
def test_bad_requests(league: FakeSleeperAPI, body: dict[str, Any], status: int) -> None:
    with _api() as api:
        assert api.post(f"{ROUTE}/trade-analysis", json=body).status_code == status


def test_a_three_team_trade_through_the_route(league: FakeSleeperAPI) -> None:
    body = {
        "sides": [
            {"team": "1", "gives": [{"player": "w1", "to": "2"}]},
            {"team": "2", "gives": [{"player": "r2", "to": "1"}]},
        ]
    }
    with _api() as api:
        # The fake league has two teams, so a third one is not in it.
        assert api.post(f"{ROUTE}/trade-three", json=body).status_code == 422
        third = body["sides"] + [{"team": "3", "gives": [{"player": "q1", "to": "1"}]}]
        refused = api.post(f"{ROUTE}/trade-three", json={"sides": third})
        assert refused.status_code == 422
        assert refused.json()["detail"] == "that team is not in the league"


def test_the_player_who_evens_a_trade(league: FakeSleeperAPI) -> None:
    body = {"teamA": "1", "teamB": "2", "aGives": ["w1"], "bGives": ["r2"], "team": "1"}
    with _api() as api:
        done = api.post(f"{ROUTE}/trade-even", json=body)
        assert done.status_code == 200, done.text
        assert done.json()["weeksCounted"] > 0
        assert api.post(f"{ROUTE}/trade-even", json=body | {"team": "3"}).status_code == 422
        assert api.post(f"{ROUTE}/trade-even", json=body | {"aGives": ["r2"]}).status_code == 422


@pytest.mark.parametrize(
    ("change", "status"),
    [
        # over: the rosters to look back at (#2497)
        ({"/state/nfl": {"season": "2026", "season_type": "post", "week": 18}}, 200),
        ({"/state/nfl": {"season": "2027", "season_type": "regular", "week": 1}}, 200),
        ({f"/league/{LEAGUE}/rosters": {"oops": 1}}, 502),
        ({"/user/me_user": {"user_id": "999", "username": "me_user"}}, 200),
    ],
)
def test_a_league_that_cannot_be_read(
    league: FakeSleeperAPI, change: dict[str, Any], status: int
) -> None:
    league.responses.update(change)
    with _api() as api:
        assert api.get(f"{ROUTE}/trade-league", params={"user": "me_user"}).status_code == status


def test_odd_input_never_reaches_sleeper(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert api.get("/api/v1/sleeper/leagues/abc/trade-league").status_code == 422
        assert api.get(f"{ROUTE}/trade-league", params={"user": "a b"}).status_code == 422
    assert league.router.calls.call_count == 0


# ---------------------------------------------------------------------------- ESPN


def _espn_snapshot() -> dict[str, Any]:
    snapshot = _snapshot()
    snapshot["teams"][0] |= {"wins": 6, "losses": 2, "ties": 1, "pointsFor": 1000.5}
    snapshot["teams"][1] |= {"wins": 3, "losses": 6}
    return snapshot | {"regularWeeks": 14, "playoffTeams": 4}


def test_an_espn_league_is_kept_for_the_analyzer() -> None:
    waivers = f"/api/v1/espn/leagues/{ESPN_LEAGUE}/waivers"
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    with _api() as api:
        assert api.get(f"{route}/trade-league").status_code == 404
        assert api.post(waivers, content=json.dumps(_espn_snapshot())).status_code == 200
        body = api.get(f"{route}/trade-league").json()
        assert [t["label"] for t in body["teams"]] == ["Team 3", "Team 5"]
        assert body["teams"][0]["mine"] is True
        assert body["teams"][0]["record"] == "6-2-1"
        names = {p["name"] for p in body["teams"][0]["players"]}
        assert "Player 2" in names
        trade = {"teamA": "3", "teamB": "5", "aGives": ["2"], "bGives": ["11"]}
        done = api.post(f"{route}/trade-analysis", json=trade)
        assert done.status_code == 200, done.text
        assert done.json()["sides"][0]["gets"][0]["playerId"] == "11"
        assert (
            api.post(f"{route}/trade-analysis", json=trade | {"aGives": ["99"]}).status_code == 422
        )
        other = "/api/v1/espn/leagues/999/trade-analysis"
        assert api.post(other, json=trade).status_code == 404
        mine = trade | {"team": "3"}
        assert api.post(f"{route}/trade-even", json=mine).status_code == 200
        # The server's copy of that league is gone.
        gone = "/api/v1/espn/leagues/999/trade-even"
        assert api.post(gone, json=mine).status_code == 404


def test_an_espn_snapshot_without_records_still_makes_a_league() -> None:
    snapshot = EspnWaiverSnapshot.model_validate(_snapshot())
    league = espn_trade_league(snapshot, AT)
    assert (league.regular_weeks, league.playoff_teams) == (14, 6)
    assert all(t.wins == 0 for t in league.teams)
    assert league.week == 14
    assert league.projections_at == AT
    assert "10" in league.free
    assert "11" not in league.free


# --------------------------------------------------------------------- the readers


def test_sleeper_settings_decide_the_season() -> None:
    raw = {"roster_positions": ["QB", "RB", "BN"],
           "settings": {"playoff_teams": 4, "playoff_week_start": 16}}  # fmt: skip
    rosters = [{"roster_id": 1, "owner_id": "a", "players": ["x"]},
               {"roster_id": 2, "owner_id": "b", "players": [], "co_owners": ["c"]},
               {"roster_id": 3, "owner_id": "d", "players": []}]  # fmt: skip
    users = [{"user_id": "c", "display_name": "Co", "metadata": {"team_name": "Co"}},
             {"user_id": "d", "display_name": "SecretName"}]  # fmt: skip
    league = sleeper_league(
        league=raw, rosters=rosters, users=users,
        week=3, players={}, projections_at=None, user_id="c",
    )  # fmt: skip
    assert (league.regular_weeks, league.playoff_teams, league.playoff_weeks) == (15, 4, 2)
    assert [t.label for t in league.teams] == ["Team 1", "Co", "Team 3"]
    assert [t.mine for t in league.teams] == [False, True, False]
    assert "SecretName" not in repr(league.teams)  # a manager's own name is never a label
    assert league.roster_cap == 3
    assert league.last_week == 17


@pytest.mark.parametrize(
    ("rosters", "positions"),
    [
        ({"not": "a list"}, ["QB"]),
        ([{"roster_id": 1}], ["QB"]),
        ([{"roster_id": 1}, {"roster_id": 2}], ["BN"]),
        ([{"roster_id": 1}, {"roster_id": "2"}], ["QB"]),
    ],
)
def test_odd_sleeper_data_is_refused(rosters: object, positions: list[str]) -> None:
    with pytest.raises(UnexpectedPayloadError):
        sleeper_league(
            league={"roster_positions": positions}, rosters=rosters, users=[], week=3,
            players={}, projections_at=None, user_id=None,
        )  # fmt: skip


def test_the_store_keeps_expires_and_forgets() -> None:
    now = [0.0]
    store = TradeLeagueStore(lambda: now[0])
    league = make_league()
    store.put("a", "1", league)
    assert store.get("a", "1") is league
    assert store.count("a") == 1
    assert store.get("a", "2") is None
    assert store.get("b", "1") is None
    now[0] = KEEP_SECONDS + 1
    assert store.get("a", "1") is None
    assert store.count("a") == 0
    for n in range(MAX_LEAGUES_PER_CALLER + 2):
        store.put("a", str(n), league)
    assert store.count("a") == MAX_LEAGUES_PER_CALLER
    assert store.get("a", "0") is None  # the oldest went
    for n in range(MAX_CALLERS + 1):
        store.put(f"c{n}", "1", league)
    assert store.get("c0", "1") is None
    assert store.get(f"c{MAX_CALLERS}", "1") is league
    assert store.forget(f"c{MAX_CALLERS}") == 1
    assert store.forget("nobody") == 0


def test_the_store_keeps_a_league_until_exactly_seven_days() -> None:
    now = [0.0]
    store = TradeLeagueStore(lambda: now[0])
    league = make_league()
    store.put("a", "1", league)
    now[0] = KEEP_SECONDS - 0.001
    assert store.get("a", "1") is league
    now[0] = KEEP_SECONDS
    assert store.get("a", "1") is None


def test_a_caller_whose_leagues_all_expired_is_dropped() -> None:
    now = [0.0]
    store = TradeLeagueStore(lambda: now[0])
    store.put("a", "1", make_league())
    now[0] = KEEP_SECONDS
    assert store.get("a", "1") is None
    assert "a" not in store._by_caller  # no empty entry left taking a caller's place


def test_the_store_holds_max_callers_and_evicts_the_least_recent() -> None:
    store = TradeLeagueStore(lambda: 0.0)
    league = make_league()
    for n in range(MAX_CALLERS):
        store.put(f"c{n}", "1", league)
    assert store.get("c0", "1") is league  # exactly MAX_CALLERS: nobody evicted
    store.put("c0", "2", league)  # c0 is now the most recent
    store.put("new", "1", league)
    assert store.count("c0") == 2
    assert store.get("c1", "1") is None  # the least recent went
    assert store.get("new", "1") is league


@pytest.mark.parametrize(
    ("setting", "expected"),
    [(None, None), (0, None), (99, None), (-1, None), (11, 11), (18, 18)],
)
def test_a_sleeper_trade_deadline_is_a_week_or_nothing(
    setting: int | None, expected: int | None
) -> None:
    settings = {} if setting is None else {"trade_deadline": setting}
    made = sleeper_league(
        league={"roster_positions": ["QB", "BN"], "settings": settings},
        rosters=[{"roster_id": 1}, {"roster_id": 2}],
        users=[],
        week=9,
        players={},
        projections_at=None,
        user_id=None,
    )
    assert made.deadline_week == expected
    assert made.deadline_at is None


def test_an_espn_trade_deadline_reaches_the_page() -> None:
    path = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    with _api() as api:
        for sent, expected in (
            (1_796_230_800_000, "2026-12-02T17:00:00Z"),
            (None, None),
            (0, None),
        ):
            snapshot = _espn_snapshot()
            if sent is not None:
                snapshot["tradeDeadline"] = sent
            assert api.post(f"{path}/waivers", json=snapshot).status_code == 200
            out = api.get(f"{path}/trade-league").json()
            assert out["deadlineAt"] == expected
            assert out["deadlineWeek"] is None


def test_a_record_with_ties_reads_as_the_platforms_write_it(league: FakeSleeperAPI) -> None:
    """A 4-9-1 team read "4.5-9.5" here and "4-9-1" on every other page."""
    rosters: Any = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters[0]["settings"].update(wins=4, losses=9, ties=1)
    with _api() as api:
        body = api.get(f"{ROUTE}/trade-league").json()
    assert [t["record"] for t in body["teams"]] == ["4-9-1", "5-3"]


def test_an_espn_record_with_ties_reads_the_same_way() -> None:
    raw = _snapshot()
    raw["teams"][0].update(wins=4, losses=9, ties=1)
    read = espn_trade_league(EspnWaiverSnapshot.model_validate(raw), AT)
    assert read.teams[0].record == "4-9-1"
    assert (read.teams[0].wins, read.teams[0].losses) == (4.5, 9.5)


# --------------------------------------------------------------------- trade ideas


def test_trade_ideas_say_why_there_are_none(league: FakeSleeperAPI) -> None:
    with _api() as api:
        body = api.post(f"{ROUTE}/trade-ideas", json={"team": "1"}).json()
    assert body["ideas"] == []
    assert body["hidden"] is False
    assert "stats" in body["unavailable"]  # no weekly stats could be read


def test_a_dynasty_league_hides_trade_ideas(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE}"]["settings"]["type"] = 2
    with _api() as api:
        body = api.post(f"{ROUTE}/trade-ideas", json={"team": "1"}).json()
    assert (body["hidden"], body["ideas"]) == (True, [])


def test_trades_switched_off_are_said_and_get_no_ideas(
    league: FakeSleeperAPI,
) -> None:
    raw = league.responses[f"/league/{LEAGUE}"]
    raw["settings"]["trade_deadline"] = 18
    with _api() as api:
        on = api.get(f"{ROUTE}/trade-league").json()
    raw["settings"]["disable_trades"] = 1
    with _api() as api:
        off = api.get(f"{ROUTE}/trade-league").json()
        ideas = api.post(f"{ROUTE}/trade-ideas", json={"team": "1"}).json()
    on["projectionsAt"] = off["projectionsAt"]  # when each was read
    assert "tradesOff" not in on
    assert on["deadlineWeek"] == 18
    assert off == {**on, "tradesOff": True, "deadlineWeek": None}
    assert (ideas["hidden"], ideas["ideas"]) == (True, [])
    assert ideas["unavailable"] == "Your league has trades switched off."


@pytest.mark.parametrize("body", [{"team": "7"}, {"team": "x"}, {"team": "1", "extra": 1}, {}])
def test_bad_trade_idea_requests(league: FakeSleeperAPI, body: dict[str, Any]) -> None:
    with _api() as api:
        assert api.post(f"{ROUTE}/trade-ideas", json=body).status_code == 422


def test_trade_ideas_are_worked_out_once_until_something_changes(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    mine, theirs = analyze_trade(make_league(), "1", "2", ["r1"], ["r2"]).sides
    sides = (replace(mine, dropped=("w1",)), theirs)

    def found(league: TradeLeague, team: str, *, until: float) -> list[Idea]:
        asked.append(team)
        return [Idea("2", "Them", sides, 7)]

    monkeypatch.setattr(trades_api, "unavailable", lambda _: None)
    monkeypatch.setattr(trades_api, "find_trades", found)
    with _api() as api:
        first = api.post(f"{ROUTE}/trade-ideas", json={"team": "1"}).json()
        again = api.post(f"{ROUTE}/trade-ideas", json={"team": "1"}).json()
        assert first == again
        assert asked == ["1"]
        [idea] = first["ideas"]
        assert (idea["teamId"], idea["label"]) == ("2", "Them")
        assert [p["playerId"] for p in idea["drops"]] == ["w1"]
        assert idea["yourWeekly"] == round(0.71 * sides[0].value / 7, 1)
        assert idea["theirWeekly"] == round(0.71 * sides[1].value / 7, 1)
        league.responses[f"/league/{LEAGUE}/rosters"][0]["players"].append("fa")
        api.post(f"{ROUTE}/trade-ideas", json={"team": "1"})
        assert asked == ["1", "1"]


def test_ideas_from_stand_in_numbers_are_not_served_to_anyone_else(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Same league, team and rosters: only where the numbers came from differs."""
    asked: list[str] = []
    owner = [True]
    real = TradeService.league

    async def read(self: TradeService, league_id: str, user: str | None, **kw: Any) -> Any:
        made = await real(self, league_id, user)
        return replace(made, weekly_source="own" if kw["owner"] else "sleeper")

    def found(league: TradeLeague, team: str, *, until: float) -> list[Idea]:
        asked.append(league.weekly_source)
        return []

    monkeypatch.setattr(TradeService, "league", read)
    monkeypatch.setattr(trades_api, "feature_on", lambda _request, _name: owner[0])
    monkeypatch.setattr(trades_api, "unavailable", lambda _: None)
    monkeypatch.setattr(trades_api, "find_trades", found)
    with _api() as api:
        api.post(f"{ROUTE}/trade-ideas", json={"team": "1"})
        owner[0] = False
        api.post(f"{ROUTE}/trade-ideas", json={"team": "1"})
    assert asked == ["own", "sleeper"]


def test_looking_for_trades_has_a_time_limit(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    def slow(league: TradeLeague, team: str, *, until: float) -> list[Idea]:
        raise TimeoutError

    monkeypatch.setattr(trades_api, "unavailable", lambda _: None)
    monkeypatch.setattr(trades_api, "find_trades", slow)
    with _api() as api:
        answer = api.post(f"{ROUTE}/trade-ideas", json={"team": "1"})
    assert answer.status_code == 503


def test_an_account_lock_is_shared_while_in_use_and_then_dropped() -> None:
    app = FastAPI()
    held = _account_lock(app, "me")
    assert _account_lock(app, "me") is held
    assert _account_lock(app, "you") is not held
    del held
    gc.collect()
    assert len(app.state.trade_idea_locks) == 0


# ------------------------------------------------------------------ marked offers (#780)

OFFERS = f"{ROUTE}/trade-offers"


def _accounts(tmp_path: Path, *, key: bool = True) -> tuple[TestClient, dict[str, dict[str, str]]]:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        keys = {n: {"Authorization": f"Bearer {store.create(n)[1]}"} for n in ("jake", "sam")}
    settings = Settings(
        environment="production",
        accounts_db=path,
        admin_token="a" * 40,  # type: ignore[arg-type]
        data_key="d" * 43 if key else None,  # type: ignore[arg-type]
        api_requests_per_minute=100_000,
    )
    return TestClient(create_app(settings)), keys


def _mark_body(**change: Any) -> dict[str, Any]:
    return {
        "teamId": "2", "label": "Them", "gives": ["r1"], "gets": ["r2"], "week": 9,
        "yourWeekly": 1.4, "theirWeekly": -0.6, "status": "offered",
    } | change  # fmt: skip


def _fake_ideas(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """The finder answers one idea, r1 for r2, unless it is told to skip that one."""
    seen: list[Any] = []
    mine, theirs = analyze_trade(make_league(), "1", "2", ["r1"], ["r2"]).sides

    def found(league: TradeLeague, team: str, *, until: float, exclude: Any = ()) -> list[Idea]:
        seen.append(set(exclude))
        if (frozenset({"r1"}), frozenset({"r2"})) in set(exclude):
            return []
        return [Idea("2", "Them", (mine, theirs), 7)]

    monkeypatch.setattr(trades_api, "unavailable", lambda _: None)
    monkeypatch.setattr(trades_api, "find_trades", found)
    return seen


def test_offers_are_for_signed_in_accounts_on_a_server_with_a_data_key(
    league: FakeSleeperAPI, tmp_path: Path
) -> None:
    with _api() as api:  # no accounts: the shared key
        assert api.get(OFFERS, params={"team": "1"}).json() == {"available": False, "offers": []}
        assert api.put(OFFERS, json=_mark_body()).status_code == 403
        assert api.delete(f"{OFFERS}/{'a' * 64}").status_code == 403
    keyless, keys = _accounts(tmp_path, key=False)
    with keyless:
        mine = keys["jake"]
        assert keyless.get(OFFERS, params={"team": "1"}, headers=mine).json()["available"] is False
        assert keyless.put(OFFERS, json=_mark_body(), headers=mine).status_code == 403


def test_a_marked_idea_is_listed_skipped_and_brought_back_by_undo(
    league: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = _fake_ideas(monkeypatch)
    client, keys = _accounts(tmp_path)
    with client:
        jake = keys["jake"]
        first = client.post(f"{ROUTE}/trade-ideas", json={"team": "1"}, headers=jake).json()
        assert [i["teamId"] for i in first["ideas"]] == ["2"]
        assert first["offers"] == {"available": True, "offers": []}
        assert seen == [set()]  # nothing marked: the finder is asked as before
        saved = client.put(OFFERS, json=_mark_body(), headers=jake)
        assert saved.status_code == 200, saved.text
        after = client.post(f"{ROUTE}/trade-ideas", json={"team": "1"}, headers=jake).json()
        assert after["ideas"] == []
        [offer] = after["offers"]["offers"]
        assert offer["status"] == "offered"
        assert [p["playerId"] for p in offer["gives"]] == ["r1"]
        assert [p["playerId"] for p in offer["gets"]] == ["r2"]
        assert (offer["yourWeekly"], offer["theirWeekly"], offer["label"]) == (1.4, -0.6, "Them")
        assert seen[-1] == {(frozenset({"r1"}), frozenset({"r2"}))}
        listed = client.get(OFFERS, params={"team": "1"}, headers=jake).json()
        assert listed["offers"][0]["id"] == offer["id"]
        # changing the status keeps one row; undo brings the idea back
        client.put(OFFERS, json=_mark_body(status="refused"), headers=jake)
        listed = client.get(OFFERS, params={"team": "1"}, headers=jake).json()
        assert [o["status"] for o in listed["offers"]] == ["refused"]
        assert client.delete(f"{OFFERS}/{offer['id']}", headers=jake).status_code == 204
        back = client.post(f"{ROUTE}/trade-ideas", json={"team": "1"}, headers=jake).json()
        assert [i["teamId"] for i in back["ideas"]] == ["2"]
        assert back["offers"]["offers"] == []


def test_one_account_does_not_see_or_undo_anothers_offers(
    league: FakeSleeperAPI, tmp_path: Path
) -> None:
    client, keys = _accounts(tmp_path)
    with client:
        client.put(OFFERS, json=_mark_body(), headers=keys["jake"])
        [offer] = client.get(OFFERS, params={"team": "1"}, headers=keys["jake"]).json()["offers"]
        sam = client.get(OFFERS, params={"team": "1"}, headers=keys["sam"]).json()
        assert sam == {"available": True, "offers": []}
        client.delete(f"{OFFERS}/{offer['id']}", headers=keys["sam"])
        again = client.get(OFFERS, params={"team": "1"}, headers=keys["jake"]).json()
        assert len(again["offers"]) == 1


def test_an_offered_idea_turns_accepted_when_the_rosters_show_the_trade(
    league: FakeSleeperAPI, tmp_path: Path
) -> None:
    client, keys = _accounts(tmp_path)
    with client:
        jake = keys["jake"]
        client.put(OFFERS, json=_mark_body(), headers=jake)
        rosters = league.responses[f"/league/{LEAGUE}/rosters"]
        assert (
            client.get(OFFERS, params={"team": "1"}, headers=jake).json()["offers"][0]["status"]
            == "offered"
        )
        rosters[0]["players"] = ["q1", "r2", "w1"]
        rosters[1]["players"] = ["q2", "r1", "w2"]
        done = client.get(OFFERS, params={"team": "1"}, headers=jake).json()
        assert done["offers"][0]["status"] == "accepted"


@pytest.mark.parametrize(
    "change",
    [
        {"status": "sent"},
        {"teamId": "x"},
        {"gives": ["p"] * 11},
        {"week": 0},
        {"yourWeekly": 99999},
        {"extra": 1},
    ],
)
def test_bad_marks_are_refused(
    league: FakeSleeperAPI, tmp_path: Path, change: dict[str, Any]
) -> None:
    client, keys = _accounts(tmp_path)
    with client:
        answer = client.put(OFFERS, json=_mark_body(**change), headers=keys["jake"])
    assert answer.status_code == 422


def test_a_mark_with_no_players_is_refused(league: FakeSleeperAPI, tmp_path: Path) -> None:
    client, keys = _accounts(tmp_path)
    with client:
        body = _mark_body(gives=[], gets=[])
        assert client.put(OFFERS, json=body, headers=keys["jake"]).status_code == 422


def test_deleting_the_account_removes_its_marks(league: FakeSleeperAPI, tmp_path: Path) -> None:
    client, keys = _accounts(tmp_path)
    with client:
        client.put(OFFERS, json=_mark_body(), headers=keys["jake"])
        client.put(OFFERS, json=_mark_body(), headers=keys["sam"])
        holders = client.app.state.account_data  # type: ignore[attr-defined]
        assert holders.counts(1)["trade-offers"] == 1
        assert holders.forget(1).counts["trade-offers"] == 1
        assert holders.counts(1)["trade-offers"] == 0
        assert holders.counts(2)["trade-offers"] == 1  # the other account keeps its own


# ------------------------------------------------------------- review of PR 885


def test_reserve_players_count_for_both_teams_when_offers_are_settled() -> None:
    league = make_league(rosters={"1": ("q1", "r1"), "2": ("q2", "r2"), "3": (), "4": ()})
    mine, other = league.team("1"), league.team("2")
    assert mine is not None
    assert other is not None
    league = replace(
        league,
        teams=(
            replace(mine, players=("q1",), reserve=("r1",)),
            replace(other, players=("q2",), reserve=("r2",)),
            *league.teams[2:],
        ),
    )
    me = league.team("1")
    assert me is not None
    held, others = trades_api.rosters_of(league, me)
    assert set(held) == {"q1", "r1"}
    assert set(others["2"]) == {"q2", "r2"}
    assert "1" not in others


def test_a_player_the_league_no_longer_lists_keeps_the_name_saved_with_the_mark() -> None:
    from ontheclock.trades.offers import Offer, Status

    offer = Offer(
        "i" * 64, "2", "Them", ("r1", "gone1"), ("gone2",), 9, 1.0, -1.0, Status.OFFERED, AT,
        {"gone1": ("Old Guy", "RB"), "r1": ("Stale Name", "WR")},
    )  # fmt: skip
    [out] = trades_api.offers_out(make_league(), [offer])
    by_id = {p.player_id: p for p in out.gives + out.gets}
    assert (by_id["gone1"].name, by_id["gone1"].position) == ("Old Guy", "RB")
    assert by_id["r1"].name == "R1"  # a player the league has is read from it
    assert by_id["gone2"].name == "gone2"  # nothing saved: the id, as before


@pytest.mark.parametrize(
    ("team", "saved", "shown"),
    [
        ("2", "Team 2", "Now"),  # marked while ideas still came without names
        ("2", "", "Now"),
        ("2", "Then", "Then"),  # as it was named when it was marked
        ("2", "Team 3", "Team 3"),  # a name someone gave the team
        ("9", "Team 9", "Team 9"),  # no longer in the league
    ],
)
def test_an_offer_marked_without_the_teams_name_goes_by_the_leagues(
    team: str, saved: str, shown: str
) -> None:
    from ontheclock.trades.offers import Offer, Status

    league = make_league()
    named = tuple(replace(t, label="Now") if t.team_id == "2" else t for t in league.teams)
    offer = Offer("i" * 64, team, saved, ("r1",), ("r2",), 9, 1.0, -1.0, Status.OFFERED, AT)
    [out] = trades_api.offers_out(replace(league, teams=named), [offer])
    assert out.label == shown


def test_the_names_saved_come_from_the_league_not_the_request(
    league: FakeSleeperAPI, tmp_path: Path
) -> None:
    client, keys = _accounts(tmp_path)
    with client:
        body = _mark_body(gives=["r1", "ghost"], gets=["r2"])
        assert client.put(OFFERS, json=body, headers=keys["jake"]).status_code == 200
        assert (
            client.put(OFFERS, json=body | {"names": {"r1": "x"}}, headers=keys["jake"]).status_code
            == 422
        )
        [saved] = client.app.state.trade_offers.offers("account:1")  # type: ignore[attr-defined]
    assert set(saved.names) == {"r1", "r2"}  # ghost isn't in the league
    assert saved.names["r1"][0] == "P r1"
    assert saved.names["r1"][1] == "RB"


def test_a_caller_with_the_shared_key_keeps_no_offers_even_with_a_data_key(
    league: FakeSleeperAPI,
) -> None:
    settings = Settings(
        environment="test",
        api_requests_per_minute=100_000,
        data_key="d" * 43,  # type: ignore[arg-type]
    )
    with TestClient(create_app(settings)) as api:
        assert api.get(OFFERS, params={"team": "1"}).json() == {"available": False, "offers": []}
        assert api.put(OFFERS, json=_mark_body()).status_code == 403
        assert api.delete(f"{OFFERS}/{'a' * 64}").status_code == 403


def test_a_mark_is_dropped_again_when_the_account_was_deleted_meanwhile(
    league: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[object] = []

    async def after(app: Any, account: Any) -> bool:
        asked.append(account)
        return False

    monkeypatch.setattr(trades_api, "forget_if_deleted", after)
    client, keys = _accounts(tmp_path)
    with client:
        client.put(OFFERS, json=_mark_body(), headers=keys["jake"])
    assert len(asked) == 1
    assert getattr(asked[0], "name", None) == "jake"


def test_the_offers_come_with_the_answer_when_there_can_be_no_ideas(
    league: FakeSleeperAPI, tmp_path: Path
) -> None:
    client, keys = _accounts(tmp_path)
    with client:
        jake = keys["jake"]
        client.put(OFFERS, json=_mark_body(), headers=jake)
        # no weekly stats could be read: "unavailable"
        none = client.post(f"{ROUTE}/trade-ideas", json={"team": "1"}, headers=jake).json()
        assert none["ideas"] == []
        assert none["unavailable"] is not None
        assert none["offers"]["available"] is True
        assert [o["status"] for o in none["offers"]["offers"]] == ["offered"]
        # a dynasty league hides the ideas altogether
        league.responses[f"/league/{LEAGUE}"]["settings"]["type"] = 2
        hidden = client.post(f"{ROUTE}/trade-ideas", json={"team": "1"}, headers=jake).json()
        assert hidden["hidden"] is True
        assert [o["status"] for o in hidden["offers"]["offers"]] == ["offered"]


# ------------------------------------------------------------ a player named (issue #778)


@pytest.mark.parametrize(
    "body",
    [
        {"team": "1", "get": "r2", "give": "r1"},  # both
        {"team": "1", "get": "r1"},  # my own player to get
        {"team": "1", "give": "r2"},  # his player to give
        {"team": "1", "get": "nobody"},
        {"team": "1", "give": "nobody"},
        {"team": "1", "get": ""},
        {"team": "1", "get": "x" * 41},
    ],
)
def test_a_named_player_who_cannot_be_in_the_trade_is_refused(
    league: FakeSleeperAPI, body: dict[str, Any]
) -> None:
    with _api() as api:
        assert api.post(f"{ROUTE}/trade-ideas", json=body).status_code == 422


def test_a_named_player_reaches_the_finder_and_is_kept_apart_from_the_usual_ideas(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[str | None, str | None]] = []
    mine, theirs = analyze_trade(make_league(), "1", "2", ["r1"], ["r2"]).sides

    def found(
        league: TradeLeague,
        team: str,
        *,
        until: float,
        get: str | None = None,
        give: str | None = None,
    ) -> list[Idea]:
        asked.append((get, give))
        return [Idea("2", "Them", (mine, theirs), 7)]

    monkeypatch.setattr(trades_api, "unavailable", lambda _: None)
    monkeypatch.setattr(trades_api, "find_trades", found)
    with _api() as api:
        api.post(f"{ROUTE}/trade-ideas", json={"team": "1"})
        api.post(f"{ROUTE}/trade-ideas", json={"team": "1", "get": "r2"})
        api.post(f"{ROUTE}/trade-ideas", json={"team": "1", "get": "r2"})  # kept
        api.post(f"{ROUTE}/trade-ideas", json={"team": "1", "give": "r1"})
        api.post(f"{ROUTE}/trade-ideas", json={"team": "1"})  # kept
    assert asked == [(None, None), ("r2", None), (None, "r1")]


def test_a_defender_is_shown_by_name(league: FakeSleeperAPI) -> None:
    league.responses["/players/nfl"] = whole_list({
        "4148": {"player_id": "4148", "first_name": "Bobby", "last_name": "Backer",
                 "position": "LB", "team": "WAS", "active": True},
    })  # fmt: skip
    league.responses[f"/league/{LEAGUE}/rosters"] = [
        _roster(1, ME, ["q1", "r1", "w1", "4148"], 6),
        _roster(2, "2", ["q2", "r2", "w2"], 5),
    ]
    with _api() as api:
        read_player_list(api)
        teams = api.get(f"{ROUTE}/trade-league", params={"user": "me_user"}).json()["teams"]
    backer = next(p for t in teams for p in t["players"] if p["playerId"] == "4148")
    assert (backer["name"], backer["team"]) == ("Bobby Backer", "WAS")
    assert (backer["position"], backer["rosPoints"]) == (None, 0)
