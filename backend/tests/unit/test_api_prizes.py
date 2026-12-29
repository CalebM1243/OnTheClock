"""``prizes`` on a (fake) live Sleeper league and on ESPN (issue #2207)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.api.prizes import places_of_bracket
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.prize_store import MAX_PER_ACCOUNT, PrizeLimitError, PrizeStore
from ontheclock.sealing import DataKey
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_transactions import LEAGUE, _api, _history, league

__all__ = ["league"]

ROUTE = f"/api/v1/sleeper/leagues/{LEAGUE}/prizes"
ESPN = "/api/v1/espn/leagues/555/prizes"
SETUP: dict[str, Any] = {
    "fee": 50,
    "currency": "£",
    "paid": [1, 1, 9],
    "prizes": [
        {"kind": "champion", "amount": 60},
        {"kind": "most_points", "amount": 20},
        {"kind": "weekly", "amount": 5},
    ],
}


def test_nothing_is_kept_until_it_is_saved(league: FakeSleeperAPI) -> None:
    with _api() as api:
        body = api.get(ROUTE).json()
    assert (body["setup"], body["teams"], body["rows"]) == (None, [1, 2], [])


def test_what_is_saved_comes_back_with_who_has_won(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE}/winners_bracket"] = [{"p": 1, "w": 2, "l": 1}]
    with _api() as api:
        saved = api.put(ROUTE, json=SETUP)
        assert saved.status_code == 200, saved.text
        body = api.get(ROUTE).json()
    assert body == saved.json()
    assert body["setup"]["paid"] == [1, 9]  # listed once
    assert (body["paidIn"], body["expectedIn"]) == (50, 100)  # team 9 is not in the league
    assert body["offered"] == 60 + 20 + 5 * 14
    assert body["finishKnown"] is True
    champion, points, *weeks = body["rows"]
    assert (champion["winners"], champion["open"]) == ([2], False)
    assert points["open"] is True
    assert [w["week"] for w in weeks] == [1, 2, 3]
    assert body["totals"][0]["team"] == 2


def test_a_league_before_week_one_can_still_be_set_up(league: FakeSleeperAPI) -> None:
    for week in (1, 2, 3):
        league.responses[f"/league/{LEAGUE}/matchups/{week}"] = []
    with _api() as api:
        body = api.put(ROUTE, json=SETUP).json()
    assert body["teams"] == [1, 2]
    assert [r["open"] for r in body["rows"]] == [True, True]


def test_a_setup_that_makes_no_sense_is_refused(league: FakeSleeperAPI) -> None:
    with _api() as api:
        for wrong in (
            {"prizes": [{"kind": "weekly", "amount": 1}] * 2},
            {"prizes": [{"kind": "other", "amount": 1}]},
            {"currency": "BTC"},
            {"fee": -1},
            {"fee": 1.5},
            {"paid": list(range(41))},
        ):
            assert api.put(ROUTE, json={**SETUP, **wrong}).status_code == 422, wrong


def test_two_devices_of_one_account_see_the_same_and_another_nothing(
    league: FakeSleeperAPI, tmp_path: Path
) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as accounts:
        keys = {n: {"Authorization": f"Bearer {accounts.create(n)[1]}"} for n in ("jake", "sam")}
    settings = Settings(environment="production", accounts_db=path, data_key="k" * 32)  # type: ignore[arg-type]
    with TestClient(create_app(settings)) as phone:
        assert phone.put(ROUTE, json=SETUP, headers=keys["jake"]).status_code == 200
        assert phone.get(ROUTE, headers=keys["sam"]).json()["setup"] is None
    with TestClient(create_app(settings)) as laptop:
        assert laptop.get(ROUTE, headers=keys["jake"]).json()["setup"]["fee"] == 50
    assert "champion" not in (tmp_path / "prizes.sqlite3").read_bytes().decode("latin-1")


def test_an_espn_league_is_set_up_and_the_finish_typed() -> None:
    with _api() as api:
        assert api.get(ESPN).status_code == 404
        posted = api.post("/api/v1/espn/leagues/555/transactions", json=_history())
        assert posted.status_code == 200, posted.text
        body = api.put(ESPN, json={**SETUP, "finish": {"champion": 2}}).json()
        assert api.get(ESPN).json() == body
    assert body["finishKnown"] is False
    assert body["rows"][0]["winners"] == [2]


@pytest.mark.parametrize(
    ("bracket", "places"),
    [
        (None, {}),
        ([{"p": 1, "w": None, "l": None}, {"w": 3}, "x"], {}),
        (
            [{"p": 1, "w": 4, "l": 2}, {"p": 3, "w": 7, "l": 1}],
            {"champion": 4, "second": 2, "third": 7},
        ),
    ],
)
def test_the_places_of_a_bracket(bracket: Any, places: dict[str, int]) -> None:
    assert places_of_bracket(bracket) == places


def test_the_store_keeps_a_limited_number_of_leagues(tmp_path: Path) -> None:
    store = PrizeStore(tmp_path / "prizes.sqlite3", DataKey("k" * 32))
    for n in range(MAX_PER_ACCOUNT):
        store.put("1", "sleeper", str(n), "{}")
    store.put("1", "sleeper", "0", '{"fee": 1}')  # changing one is fine
    with pytest.raises(PrizeLimitError):
        store.put("1", "sleeper", "one more", "{}")
    assert store.get("1", "sleeper", "0") == '{"fee": 1}'
    assert store.get("2", "sleeper", "0") is None
    assert store.delete_account("1") == MAX_PER_ACCOUNT
    assert store.count("1") == 0
    store.close()
