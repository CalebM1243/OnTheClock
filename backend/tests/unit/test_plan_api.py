"""A person's own draft plan (#2712): saved, kept apart by account, exported and deleted."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.plan import _out
from ontheclock.board.notes import MAX_PLANS_PER_ACCOUNT, NoteStore, PlanLimitError
from ontheclock.sealing import DataKey
from ontheclock.sessions import advice as advice_module
from tests.conftest import FakeSleeperAPI, load_sleeper
from tests.unit.test_accounts import ADMIN
from tests.unit.test_api import live_api, projection_rows, serve_projections
from tests.unit.test_league_imports import imports_api, new_account

PATH = "/api/v1/plans/sleeper:123"


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with imports_api(tmp_path) as api:
        yield api


@pytest.fixture
def auth(client: TestClient) -> dict[str, str]:
    return new_account(client)


def player(n: int) -> dict[str, Any]:
    return {"playerId": f"sleeper:{n}", "name": f"Player {n}", "position": "RB", "team": "DAL"}


def plan(*rounds: dict[str, Any], base: str | None = None) -> dict[str, Any]:
    return {"spot": 5, "rounds": list(rounds), "base": base}


def test_each_account_has_its_own_plan_and_takes_it_along(tmp_path: Path) -> None:
    with imports_api(tmp_path) as api:
        mine, theirs = new_account(api, "one"), new_account(api, "two")
        api.put(PATH, json=plan({"round": 1, "players": [player(1)]}), headers=mine)
        assert api.get(PATH, headers=theirs).json()["rounds"] == []
        export = api.get("/api/v1/account/data", headers=mine)
        assert export.status_code == 200
        assert "Player 1" in export.text
        assert "Player 1" not in api.get("/api/v1/account/data", headers=theirs).text
        gone = api.request("DELETE", "/api/v1/account", json={"confirm": "one"}, headers=mine)
        assert gone.status_code < 300, gone.text


def test_a_plan_is_saved_read_and_removed(client: TestClient, auth: dict[str, str]) -> None:
    assert client.get(PATH, headers=auth).json()["updatedAt"] is None
    body = plan(
        {"round": 2, "players": [player(2)]},
        {"round": 1, "players": [player(1), player(3)], "note": "a back"},
    )
    saved = client.put(PATH, json=body, headers=auth)
    assert saved.status_code == 200
    assert [r["round"] for r in saved.json()["rounds"]] == [1, 2]
    assert not saved.json()["replaced"]
    assert client.get(PATH, headers=auth).json()["spot"] == 5
    emptied = client.put(PATH, json=plan(base=saved.json()["updatedAt"]), headers=auth)
    assert emptied.json() == {"spot": None, "rounds": [], "updatedAt": None, "replaced": False}


def test_the_newest_save_wins_and_says_so(client: TestClient, auth: dict[str, str]) -> None:
    first = client.put(PATH, json=plan({"round": 1, "players": [player(1)]}), headers=auth).json()
    second = client.put(
        PATH, json=plan({"round": 1, "players": [player(2)]}, base=first["updatedAt"]), headers=auth
    ).json()
    assert not second["replaced"]
    late = client.put(
        PATH, json=plan({"round": 1, "players": [player(3)]}, base=first["updatedAt"]), headers=auth
    ).json()
    assert late["replaced"]
    assert client.get(PATH, headers=auth).json()["rounds"][0]["players"][0]["name"] == "Player 3"


@pytest.mark.parametrize(
    "rounds",
    [
        [{"round": 26, "players": [player(1)]}],
        [{"round": 1, "players": [player(n) for n in range(5)]}],
        [{"round": 1, "note": "x" * 201}],
        [{"round": 1, "players": [player(1)]}, {"round": 1, "players": [player(2)]}],
    ],
)
def test_limits(client: TestClient, auth: dict[str, str], rounds: list[dict[str, Any]]) -> None:
    assert client.put(PATH, json=plan(*rounds), headers=auth).status_code == 422


def test_plans_for_five_leagues_and_no_sixth(tmp_path: Path) -> None:
    store = NoteStore(tmp_path / "notes.sqlite3", key=DataKey("k" * 43))
    for n in range(MAX_PLANS_PER_ACCOUNT):
        store.put_plan("a", f"sleeper:{n}", "{}")
    with pytest.raises(PlanLimitError):
        store.put_plan("a", "sleeper:9", "{}")
    store.put_plan("a", "sleeper:0", '{"spot": 1}')  # changing one is always allowed
    assert store.plan("b", "sleeper:0") is None
    assert store.count("a") == MAX_PLANS_PER_ACCOUNT
    assert store.delete_account("a") == MAX_PLANS_PER_ACCOUNT
    assert store.plans("a") == []
    store.close()
    assert b"spot" not in (tmp_path / "notes.sqlite3").read_bytes()


def spot(name: str, dollars: int, *players: dict[str, Any]) -> dict[str, Any]:
    return {"id": name, "dollars": dollars, "players": list(players)}


def auction(*spots: dict[str, Any], money: int | None = 200, **more: Any) -> dict[str, Any]:
    return {"spot": None, "rounds": [], "spots": list(spots), "money": money, "base": None, **more}


def test_an_auction_plan_is_saved_read_and_removed(
    client: TestClient, auth: dict[str, str]
) -> None:
    spots = [spot("RB1", 60, player(1), player(2)), spot("SUPER_FLEX1", 40), spot("BN10", 1)]
    saved = client.put(PATH, json=auction(*spots), headers=auth)
    assert saved.status_code == 200, saved.text
    got = client.get(PATH, headers=auth).json()
    assert (got["money"], got["spots"]) == (200, spots)
    # Players alone, before the dollars are chosen: no money is said.
    client.put(PATH, json=auction(spot("RB1", 0, player(1)), money=None), headers=auth)
    assert "money" not in client.get(PATH, headers=auth).json()
    emptied = client.put(PATH, json=auction(), headers=auth).json()
    assert emptied["updatedAt"] is None
    assert "spots" not in emptied
    assert "money" not in emptied


def test_a_snake_plan_says_nothing_of_an_auction(client: TestClient, auth: dict[str, str]) -> None:
    client.put(PATH, json=plan({"round": 1, "players": [player(1)]}), headers=auth)
    assert set(client.get(PATH, headers=auth).json()) == {"spot", "rounds", "updatedAt", "replaced"}


def test_a_plan_saved_before_auctions_still_reads(tmp_path: Path) -> None:
    store = NoteStore(tmp_path / "notes.sqlite3", key=DataKey("k" * 43))
    old = '{"spot": 3, "rounds": [{"round": 1, "players": [], "note": "a back"}]}'
    out = _out(store.put_plan("a", "sleeper:0", old))
    assert (out.spot, out.rounds[0].note, out.spots, out.money) == (3, "a back", None, None)
    store.close()


def test_an_auction_plan_is_in_the_export_and_goes_with_the_account(tmp_path: Path) -> None:
    with imports_api(tmp_path) as api:
        mine = new_account(api, "one")
        api.put(PATH, json=auction(spot("RB1", 61, player(7))), headers=mine)
        export = api.get("/api/v1/account/data", headers=mine).text
        assert "Player 7" in export
        assert "61" in export
        gone = api.request("DELETE", "/api/v1/account", json={"confirm": "one"}, headers=mine)
        assert gone.status_code < 300, gone.text


@pytest.mark.parametrize(
    "body",
    [
        auction(spot("RB0", 1)),
        auction(spot("LB1", 1)),
        auction(spot("RB1", -1)),
        auction(spot("RB1", 100_001)),
        auction(spot("RB1", 1), spot("RB1", 2)),
        auction(spot("RB1", 1, *(player(n) for n in range(5)))),
        auction(*(spot(f"BN{n}", 1) for n in range(1, 82))),
        auction(spot("RB1", 1), money=0),
    ],
)
def test_auction_limits(client: TestClient, auth: dict[str, str], body: dict[str, Any]) -> None:
    assert client.put(PATH, json=body, headers=auth).status_code == 422


def test_the_advice_in_an_auction_never_reads_the_plan(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same draft gets the same prices, most to bid and order, planned for or not."""
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 8, 20))
    fake_sleeper.load_scenario("league_auction")
    draft = load_sleeper("league_auction", "draft")
    rows = projection_rows()
    for place, row in enumerate(rows, start=1):
        for field in ("adp_ppr", "adp_half_ppr", "adp_std"):  # the lists an auction prices by
            row["stats"][field] = float(place)
    serve_projections(fake_sleeper, rows)

    def advice(folder: str, *spots: dict[str, Any]) -> Any:
        db = tmp_path / folder / "accounts.sqlite3"
        db.parent.mkdir()
        with live_api(advice_projections="sleeper", accounts_db=db, admin_token=ADMIN) as api:
            mine = new_account(api)
            if spots:
                path = f"/api/v1/plans/sleeper:{draft['league_id']}"
                assert api.put(path, json=auction(*spots), headers=mine).status_code == 200
            answer = api.get(
                f"/api/v1/sleeper/drafts/{draft['draft_id']}/sheet",
                params={"slot": 3},
                headers=mine,
            )
            assert answer.status_code == 200, answer.text
            return answer.json()["advice"]["advice"]

    without = advice("without")
    assert without["auction"]["options"]
    last = without["auction"]["options"][-1]["playerId"]
    wanted = {"playerId": last, "name": "Wanted", "position": "RB", "team": None}
    assert advice("with", spot("RB1", 190, wanted), spot("WR1", 1)) == without
