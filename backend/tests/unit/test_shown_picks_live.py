"""The average picks in a draft under way and in its report (#2918), for the owner's
account and for a second one on the same server: the second is never sent a number of
Sleeper's, and everything that isn't an average pick is the same for both."""

from __future__ import annotations

import asyncio
import json
import threading
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.channel import LiveChannels
from ontheclock.api.security import Caller
from ontheclock.board.shown_picks import ShownPicks
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sessions import DraftHub
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions import findings as findings_module
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api import (
    ADVICE,
    CHANNEL,
    FAST,
    FINISHED_ID,
    LIVE_ID,
    finished_projection_rows,
    models_dir,
    read_until,
    serve_projections,
)
from tests.unit.test_expert_ranks_owner import BOSS, accounts_and_keys
from tests.unit.test_keepers_everyone import League, _everyone
from tests.unit.test_shown_picks import NOW, _answer, _Their

__all__ = ["models_dir"]  # the fixture, used by name

ODDS = f"/api/v1/sleeper/drafts/{LIVE_ID}/availability"
SHEET = f"/api/v1/sleeper/drafts/{LIVE_ID}/sheet"
REPORT = f"/api/v1/sleeper/drafts/{FINISHED_ID}/report"
SPOT = {"slot": 3}


@pytest.fixture(autouse=True)
def in_the_fixtures_season(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 9, 5))
    monkeypatch.setattr(findings_module, "_today", lambda: date(2027, 9, 5))


@pytest.fixture(autouse=True)
def numbered_names(monkeypatch: pytest.MonkeyPatch) -> None:
    """The made-up players are told apart by a number, which a real match ignores."""
    monkeypatch.setattr("ontheclock.board.shown_picks.name_key", str.lower)


def two_accounts(tmp_path: Path, models: Path | None = None) -> tuple[TestClient, str, str]:
    path, boss, friend = accounts_and_keys(tmp_path)
    more: dict[str, Any] = {} if models is None else {"models_dir": models, "prediction_runs": 100}
    settings = Settings(
        _env_file=None,
        environment="test",
        accounts_db=path,
        admin_emails=BOSS,
        api_requests_per_minute=100_000,
        sleeper_retry_backoff_seconds=0,
        advice_projections="sleeper",
        **more,
    )
    return TestClient(create_app(settings, polling=FAST)), boss, friend


def show(api: TestClient, their: _Their) -> None:
    api.app.state.shown_picks = ShownPicks(None, their, lambda: NOW)  # type: ignore[attr-defined]


def key(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def without_picks(answer: Any) -> Any:
    """An answer with every average pick, and all that is made from one, taken out."""
    drop = {"adp", "picksFrom", "market", "steals", "reaches"}
    if isinstance(answer, dict):
        return {k: without_picks(v) for k, v in answer.items() if k not in drop}
    return [without_picks(v) for v in answer] if isinstance(answer, list) else answer


def test_the_live_odds_name_their_picks_to_a_second_account(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, models_dir: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    serve_projections(fake_sleeper)
    client, boss, friend = two_accounts(tmp_path, models_dir)

    def channel(api: TestClient, token: str) -> dict[str, Any]:
        with api.websocket_connect(CHANNEL) as socket:
            socket.send_json({**SPOT, "token": token})
            found: dict[str, Any] = read_until(socket, lambda m: m["type"] == "availability")
            report: dict[str, Any] = found["report"]
            return report

    with client as api:
        show(api, _Their())
        mine = api.get(ODDS, params=SPOT, headers=key(boss)).json()
        assert "picksFrom" not in mine  # the owner's answer is what it was
        assert all(p["adp"] >= 1 for p in mine["players"])
        first, second = mine["players"][:2]
        their = _Their([(first["name"], first["position"], first["nflTeam"] or "", 77.7)])
        show(api, their)
        theirs = api.get(ODDS, params=SPOT, headers=key(friend)).json()
        short = api.get(ODDS, params={**SPOT, "top": 1}, headers=key(friend)).json()
        sheets = [api.get(SHEET, params=SPOT, headers=key(k)).json() for k in (boss, friend)]
        live = channel(api, friend)
        live_mine = channel(api, boss)
        advice = [api.get(ADVICE, params=SPOT, headers=key(k)).json() for k in (boss, friend)]
    for odds in (theirs, live, sheets[1]["availability"]):
        assert odds["picksFrom"] == "ffc"
        assert odds["players"][0]["adp"] == 77.7
        assert odds["players"][1]["playerId"] == second["playerId"]
        assert {p["adp"] for p in odds["players"][1:]} == {0.0}  # not on their list
    assert [p["adp"] for p in short["players"]] == [77.7]
    # The chances, who is listed and in what order are the same.
    assert without_picks(theirs) == without_picks(mine)
    assert live_mine["players"][0]["adp"] == first["adp"]
    assert sheets[0]["availability"]["players"][0]["adp"] == first["adp"]
    assert advice[0]["advice"] == advice[1]["advice"]


@pytest.mark.parametrize("way", ["route", "channel"])
@pytest.mark.parametrize("owner_first", [True, False])
def test_the_report_holds_the_picks_against_their_list_for_a_second_account(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, owner_first: bool, way: str
) -> None:
    fake_sleeper.load_scenario("mock_linear")
    rows = finished_projection_rows()
    for place, row in enumerate(rows, start=1):  # a list of Sleeper's to be kept back
        row["stats"].update(
            dict.fromkeys(("adp_ppr", "adp_half_ppr", "adp_std", "adp_2qb"), place + 0.25)
        )
    serve_projections(fake_sleeper, rows)
    named = [
        (
            r["player"]["last_name"],
            r["player"]["position"],
            "",
            300.5,
        )
        for r in rows[:40]
    ]
    client, boss, friend = two_accounts(tmp_path)

    def report(api: TestClient, token: str) -> dict[str, Any]:
        if way == "route":
            answer = api.get(REPORT, headers=key(token))
            assert answer.status_code == 200, answer.text
            served: dict[str, Any] = answer.json()
            return served
        with api.websocket_connect(f"/api/v1/sleeper/drafts/{FINISHED_ID}/channel") as socket:
            socket.send_json({"slot": 1, "report": True, "token": token})
            found: dict[str, Any] = read_until(socket, lambda m: m["type"] == "report")
            return found

    with client as api:
        show(api, _Their(named))
        order = (boss, friend) if owner_first else (friend, boss)
        seen = {token: report(api, token) for token in order}
        show(api, _Their())  # nobody drafted is on their list
        bare = report(api, friend)
    mine, theirs = seen[boss], seen[friend]
    assert "picksFrom" not in mine
    assert theirs["picksFrom"] == "ffc"
    assert '.25,"' in json.dumps(mine, separators=(",", ":"))

    def places(served: dict[str, Any]) -> set[float]:
        out = served["report"]
        picks = [*out.get("steals", []), *out.get("reaches", [])]
        for team in out["teams"]:
            market = team["market"] or {}
            picks += [p for p in (market.get("bestValue"), market.get("biggestReach")) if p]
        return {p["adp"] for p in picks}

    assert places(mine)
    assert all(place % 1 == 0.25 for place in places(mine))
    assert places(theirs) == {300.5}
    assert places(bare) == set()
    # Grades, chances, ranks and lineups are the same.
    assert without_picks(theirs) == without_picks(mine)


def test_the_keepers_pages_players_who_come_back_show_the_callers_list(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    league = League(fake_sleeper)
    with league.api() as api:
        mine = _everyone(api)
        first = mine["back"][0]
        features = api.app.state.features  # type: ignore[attr-defined]
        features._levels["site_average_picks"] = "off"
        show(api, _Their([(first["name"], first["position"], first["team"] or "", 88.0)]))
        theirs = _everyone(api)
    assert (mine["picksFrom"], theirs["picksFrom"]) == ("sleeper", "ffc")
    assert [p["pick"] for p in theirs["back"]] == [88] + [0] * 19
    assert [p["playerId"] for p in theirs["back"]] == [p["playerId"] for p in mine["back"]]
    assert theirs["teams"] == mine["teams"]


async def test_a_draft_does_not_wait_for_a_slow_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ontheclock.board.shown_picks.SOON_SECONDS", 0.05)
    go = threading.Event()

    def slow(_url: str) -> tuple[int, bytes]:
        go.wait(10)
        return 200, _answer([("Sam Made", "RB", "KC", 1.5)])

    picks = ShownPicks(None, slow, lambda: NOW)
    try:
        assert await picks.soon("2027", "adp_ppr") == ()
        assert await picks.soon("2027", "adp_ppr") == ()  # a second asker starts no read
    finally:
        go.set()
    for _ in range(200):
        if picks.held("2027", "ppr"):
            break
        await asyncio.sleep(0.01)
    assert (await picks.soon("2027", "adp_ppr"))[0].pick == 1.5


# Every answer of the server with an average pick in it. One added to the API must ask
# ``api.shown_picks`` which list the caller may see, with a test, before it is named here.
HOLDS_A_PICK = {
    "BoardPlayer": {"adp", "adpChange", "adpGap"},
    "EarlyPlayer": {"averagePick", "lastAveragePick"},
    "LeaguePick": {"adp"},
    "MarketPick": {"adp"},
    "Moved": {"fromPlace", "toPlace"},
    "PlayerOdds": {"adp"},
    "PracticePlayer": {"adp"},
    "Rookie": {"adp", "adpChange"},
    "SheetPlayer": {"adp"},
}


def test_no_other_answer_holds_an_average_pick() -> None:
    app = create_app(Settings(_env_file=None, environment="test"))
    found = {}
    for name, schema in app.openapi()["components"]["schemas"].items():
        named = {
            field
            for field in schema.get("properties", {})
            if field.lower() in {"adp", "adpgap", "adpchange", "fromplace", "toplace"}
            or "averagepick" in field.lower()
        }
        if named:
            found[name] = named
    assert found == HOLDS_A_PICK


def test_the_channels_of_every_platform_know_whose_picks_to_show(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    client, boss_key, friend_key = two_accounts(tmp_path)
    with client as api:
        state = api.app.state  # type: ignore[attr-defined]
        boss, friend = (state.gate.accounts.authenticate(one) for one in (boss_key, friend_key))
        for name in ("live_channels", "espn_channels", "yahoo_channels", "practice_channels"):
            channels = getattr(state, name)
            assert channels.picks_for(Caller("account:b", boss)) is None, name
            assert channels.picks_for(Caller("account:f", friend)) is state.shown_picks, name


def test_a_channel_told_nothing_shows_an_account_no_picks() -> None:
    channels = LiveChannels(DraftHub.__new__(DraftHub), None, lambda *_: 401)  # type: ignore[arg-type]
    assert channels.picks_for(Caller("1.2.3.4")) is None
    held = channels.picks_for(Caller("account:1", object()))  # type: ignore[arg-type]
    assert held is not None
    assert held.listed("2027", "ppr") == ()
