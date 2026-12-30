"""A person's own calls on players (#3111): counted on their Board and cheat sheet only,
kept for one season, exported and deleted with the account."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from ontheclock.board import tiers
from ontheclock.board.notes import NoteStore
from ontheclock.board.own_calls import (
    MAX_CALLS,
    Call,
    CallLimitError,
    SeasonCalls,
    calls_open,
    changed,
    counting,
    read,
    with_calls,
    without_called,
)
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.sealing import DataKey
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions import findings as findings_module
from ontheclock.valuation.findings import Finding
from ontheclock.valuation.replacement import Demand
from ontheclock.valuation.value import Baseline, value_board
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api import projection_rows, serve_projections
from tests.unit.test_league_imports import imports_api, new_account

BOARD = "/api/v1/board"
SHEET = "/api/v1/sheet"
CALLS = "/api/v1/own-calls"
AUGUST = date(2027, 8, 20)
HIM = "sleeper:p000"
"""The best back: 270 points in full PPR."""

Auth = dict[str, str]


def on(monkeypatch: pytest.MonkeyPatch, day: date, api: TestClient | None = None) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: day)
    monkeypatch.setattr(findings_module, "_today", lambda: day)
    if api is not None:  # made on another day
        monkeypatch.setattr(api.app.state.advice, "_today", lambda: day)  # type: ignore[attr-defined]


@pytest.fixture
def client(
    tmp_path: Path, fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    on(monkeypatch, AUGUST)
    rows = projection_rows()
    for place, row in enumerate(rows, start=1):
        row["stats"]["adp_ppr"] = float(place)
    next(r for r in rows if r["player_id"] == "p007")["player"]["injury_status"] = "PUP"
    serve_projections(fake_sleeper, rows)
    with imports_api(
        tmp_path, advice_projections="sleeper", sleeper_retry_backoff_seconds=0
    ) as api:
        yield api


@pytest.fixture
def auth(client: TestClient) -> Auth:
    return new_account(client)


def call(api: TestClient, auth: Auth, player: str = HIM, **body: Any) -> dict[str, Any]:
    answer = api.put(f"{CALLS}/{player}", json=body, headers=auth)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def board(api: TestClient, auth: Auth, **asked: Any) -> dict[str, Any]:
    answer = api.get(BOARD, params={"own_calls": True, **asked}, headers=auth)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def sheet(api: TestClient, auth: Auth, own: bool = True, **body: Any) -> dict[str, Any]:
    asked = {"teams": 10, "slot": 1, **body}
    answer = api.post(SHEET, params={"own_calls": own}, json=asked, headers=auth)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def players(answer: dict[str, Any], key: str = "players") -> dict[str, dict[str, Any]]:
    return {p["playerId"]: p for p in answer[key]}


# ------------------------------------------------------------------------- rules


def test_games_missed_and_how_good_change_the_points() -> None:
    assert Call(misses=4).points(241.0) == pytest.approx(184.3, abs=0.05)
    assert Call(better="much_better").points(100.0) == pytest.approx(120.0)
    assert Call(misses=17, better="much_better").points(300.0) == 0.0
    assert Call().says_nothing


def test_shared_players_are_never_changed_and_no_call_changes_nothing() -> None:
    listed = tuple(
        Baseline(player_id=p, position=Position.RB, points=points)
        for p, points in (("a", 200.0), ("b", 190.0), ("c", 10.0))
    )
    assert with_calls(listed, {}) == listed
    made = with_calls(listed, {"a": Call(better="worse"), "gone": Call(misses=2)})
    assert [(b.player_id, b.points) for b in made] == [("b", 190.0), ("a", 180.0), ("c", 10.0)]
    assert listed[0].points == 200.0


def test_a_call_that_says_nothing_is_taken_away_and_the_most_holds() -> None:
    kept = SeasonCalls(season="2027", calls={f"p{n}": Call(misses=1) for n in range(MAX_CALLS)})
    with pytest.raises(CallLimitError):
        changed(kept, "2027", "one more", Call(misses=1))
    assert changed(kept, "2027", "p0", Call(misses=2)).calls["p0"].misses == 2
    assert "p0" not in changed(kept, "2027", "p0", Call()).calls
    # Last season's calls are left behind.
    assert list(changed(kept, "2028", "new", Call(misses=1)).calls) == ["new"]


def test_calls_close_when_the_season_starts_and_open_for_the_next_in_october() -> None:
    kept = SeasonCalls(season="2027", calls={"a": Call(misses=1)})
    assert counting(kept, "2027", date(2027, 8, 31)) == kept.calls
    assert counting(kept, "2026", date(2027, 8, 31)) == {}
    assert counting(kept, "2027", date(2027, 9, 1)) == {}
    assert counting(kept, "2027", date(2027, 11, 1)) == {}
    assert counting(None, "2027", AUGUST) == {}
    assert not calls_open(date(2027, 9, 30))
    assert calls_open(date(2027, 10, 1))
    assert calls_open(date(2027, 1, 5))


def test_something_unreadable_is_no_call() -> None:
    assert read("{}") is None
    assert read('{"season":"2027","calls":{"a":{"misses":99}}}') is None


def test_a_call_replaces_our_research_on_him() -> None:
    def finding(player: str) -> Finding:
        return cast(Finding, SimpleNamespace(player_id=player))

    left = without_called([finding("a"), finding("b")], {"a": Call(misses=1)})
    assert [f.player_id for f in left] == ["b"]


def test_a_called_man_is_always_listed_and_his_status_moves_him_nowhere() -> None:
    made = [
        Baseline(player_id=f"p{n}", position=Position.RB, points=200.0 - n * 5) for n in range(30)
    ]
    demand = Demand({RosterSlot.RB: 10})
    valued = value_board(made, (), demand).players
    status = {"p1": "PUP", "p2": "PUP"}
    rows = tiers.build_rows(valued, {}, {}, limit=5, injuries=status, called={"p1", "p29"})
    by_id = {r.player_id: r for r in rows}
    assert by_id["p1"].overall_tier > 0
    assert by_id["p1"].injury == "PUP"
    assert by_id["p29"].value_rank == 29
    assert "p2" not in by_id  # out, and past the limit


# ------------------------------------------------------------------------- the Board


def test_with_no_call_every_byte_is_the_same(client: TestClient, auth: Auth) -> None:
    plain = client.get(BOARD, headers=auth)
    assert client.get(BOARD, params={"own_calls": True}, headers=auth).content == plain.content
    without, asked = sheet(client, auth, own=False), sheet(client, auth)
    for one in (without, asked):  # when each advice was worked out
        one.pop("advice")
        one.pop("snapshot")
    assert asked == without
    assert client.get(CALLS, headers=auth).json() == {
        "season": "2027",
        "open": True,
        "most": MAX_CALLS,
        "calls": [],
        "earlier": None,
    }


def test_the_board_counts_a_call_for_the_one_who_made_it_when_asked(
    client: TestClient, auth: Auth
) -> None:
    other = new_account(client, "friend")
    before = client.get(BOARD, headers=auth).content
    made = call(client, auth, misses=4)
    assert made["calls"] == [{"playerId": HIM, "call": {"misses": 4, "better": "same"}}]
    mine = board(client, auth)
    him = players(mine)[HIM]
    assert him["listedPoints"] == 270.0
    assert him["points"] == pytest.approx(270 * 13 / 17, abs=0.05)
    assert him["call"] == {"misses": 4, "better": "same"}
    assert him["valueRank"] > 1
    assert him["value"] < 0 or him["value"] < players(board(client, other))[HIM]["value"]
    assert [p["playerId"] for p in mine["players"] if "call" in p] == [HIM]
    # Not asked for, and for anyone else: as it was.
    assert client.get(BOARD, headers=auth).content == before
    assert client.get(BOARD, params={"own_calls": True}, headers=other).content == before
    # The season the stand-in list is asked for by name isn't the calls' season.
    call(client, auth)
    assert client.get(BOARD, params={"own_calls": True}, headers=auth).content == before


def test_missing_every_game_leaves_him_listed_with_nothing(client: TestClient, auth: Auth) -> None:
    call(client, auth, misses=17)
    him = players(board(client, auth))[HIM]
    assert him["points"] == 0
    assert him["listedPoints"] == 270.0


def test_a_call_puts_a_man_listed_out_back_among_the_others(client: TestClient, auth: Auth) -> None:
    assert players(board(client, auth))["sleeper:p007"]["overallTier"] == 0
    call(client, auth, "sleeper:p007", misses=4)
    him = players(board(client, auth))["sleeper:p007"]
    assert him["overallTier"] > 0
    assert him["injury"] == "PUP"


def test_a_man_no_longer_listed_harms_nothing(client: TestClient, auth: Auth) -> None:
    before = client.get(BOARD, headers=auth).content
    call(client, auth, "sleeper:retired", misses=4)
    assert client.get(BOARD, params={"own_calls": True}, headers=auth).content == before


def test_bad_calls_are_refused(client: TestClient, auth: Auth) -> None:
    for body in ({"misses": 18}, {"misses": -1}, {"better": "great"}):
        assert client.put(f"{CALLS}/{HIM}", json=body, headers=auth).status_code == 422
    assert client.put(f"{CALLS}/nobody", json={}, headers=auth).status_code == 422
    assert client.get(CALLS).status_code == 401
    for n in range(MAX_CALLS):
        call(client, auth, f"sleeper:x{n}", misses=1)
    more = client.put(f"{CALLS}/{HIM}", json={"misses": 1}, headers=auth)
    assert more.status_code == 409
    assert more.json()["detail"] == "At most 40 players can have your own call."


# ------------------------------------------------------------------------- the sheet


def test_the_sheet_counts_a_call_and_the_advice_does_not(client: TestClient, auth: Auth) -> None:
    before = sheet(client, auth)
    call(client, auth, better="much_worse")
    after = sheet(client, auth)
    was, him = players(before, "board")[HIM], players(after, "board")[HIM]
    assert him["listedPoints"] == was["points"]
    assert him["points"] == pytest.approx(was["points"] * 0.8, abs=0.1)
    assert him["value"] < was["value"]
    assert after["advice"]["advice"]["advice"] == before["advice"]["advice"]["advice"]
    # The worst player's call moves nobody: the levels are worked out as the advice does.
    call(client, auth)
    call(client, auth, "sleeper:p119", misses=1)
    level = players(sheet(client, auth), "board")
    assert {k: v["value"] for k, v in level.items() if k != "sleeper:p119"} == {
        p["playerId"]: p["value"] for p in before["board"] if p["playerId"] != "sleeper:p119"
    }


def test_an_auctions_most_to_bid_follows_a_call_and_the_likely_price_does_not(
    client: TestClient, auth: Auth
) -> None:
    before = players(sheet(client, auth, auction=True), "board")
    call(client, auth, "sleeper:p119", misses=1)
    level = players(sheet(client, auth, auction=True), "board")
    for player, was in before.items():
        assert level[player]["price"] == was["price"]
        assert level[player]["bidUpTo"] == was["bidUpTo"]
    call(client, auth, misses=12)
    him = players(sheet(client, auth, auction=True), "board")[HIM]
    assert him["price"] == before[HIM]["price"]
    assert him["bidUpTo"] < before[HIM]["bidUpTo"]


# ------------------------------------------------------------------------- the year round


def test_calls_close_with_the_season_and_are_gone_the_year_after(
    client: TestClient, auth: Auth, monkeypatch: pytest.MonkeyPatch
) -> None:
    call(client, auth, misses=4)
    assert "callsOver" not in board(client, auth)
    on(monkeypatch, date(2027, 9, 10), client)
    assert not client.get(CALLS, headers=auth).json()["open"]
    late = client.put(f"{CALLS}/{HIM}", json={"misses": 2}, headers=auth)
    assert late.status_code == 409
    assert late.json()["detail"] == "The season has started. Calls are closed."
    begun = board(client, auth)
    assert "call" not in players(begun)[HIM]
    assert begun["callsOver"] == {"season": "2027", "count": 1, "gone": False}
    on(monkeypatch, date(2028, 8, 1), client)
    kept = client.get(CALLS, headers=auth).json()
    assert (kept["season"], kept["calls"]) == ("2028", [])
    assert kept["earlier"] == {"season": "2027", "count": 1}
    told = client.delete(f"{CALLS}/earlier", headers=auth)
    assert told.json()["earlier"] is None
    call(client, auth, misses=1)
    assert client.delete(f"{CALLS}/earlier", headers=auth).json()["calls"]  # this season's stay


# ------------------------------------------------------------------------- kept


def test_calls_are_sealed_kept_across_restarts_and_deleted(tmp_path: Path) -> None:
    path, key = tmp_path / "notes.sqlite3", DataKey("k" * 40)
    text = SeasonCalls(season="2027", calls={HIM: Call(misses=4)}).model_dump_json()
    store = NoteStore(path, key)
    store.change_own_calls("account:1", lambda _: text)
    store.close()
    assert b"p000" not in path.read_bytes()
    again = NoteStore(path, key)
    assert again.own_calls("account:1") == text
    assert again.own_calls("account:2") is None
    assert again.count("account:1") == 1
    assert again.delete_account("account:1") == 1
    assert again.own_calls("account:1") is None
    again.close()


def test_they_are_in_the_accounts_file(client: TestClient, auth: Auth) -> None:
    call(client, auth, misses=4, better="better")
    answer = client.get("/api/v1/account/data", headers=auth)
    assert answer.status_code == 200, answer.text
    data = next(p["data"] for p in answer.json()["kept"] if "myList" in p.get("data", ()))
    found = data["ownCalls"][0]
    assert found["playerId"] == HIM
    assert (found["season"], found["gamesMissed"], found["whenHePlays"]) == ("2027", 4, "better")


def test_two_changes_at_once_lose_nothing() -> None:
    store = NoteStore()

    def add(player: str) -> None:
        store.change_own_calls(
            "a",
            lambda text: changed(read(text), "2027", player, Call(misses=1)).model_dump_json(),
        )

    async def both() -> None:
        await asyncio.gather(*(asyncio.to_thread(add, f"p{n}") for n in range(20)))

    asyncio.run(both())
    kept = read(store.own_calls("a"))
    assert kept is not None
    assert len(kept.calls) == 20
    store.close()
