"""The prep pages value the league that "Your league" holds, not a stock one."""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx
import pytest

from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions import findings as findings_module
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_keepers import _api

# 40 of each position: quarterback, back, receiver, tight end. Tight ends catch the most.
CATCHES = {"QB": 0.0, "RB": 40.0, "WR": 70.0, "TE": 80.0}


def _rows() -> list[dict[str, Any]]:
    out = []
    for i, position in enumerate(CATCHES):
        for n in range(40):
            touchdowns = 40.0 - n if position == "QB" else 0.0
            catches = CATCHES[position] - n
            points = 250.0 - 4 * n + 4 * touchdowns
            out.append({
                "player_id": f"{9000 + 40 * i + n}", "season": "2027", "company": "madeup",
                "player": {"position": position, "first_name": "Made", "team": "KC",
                           "last_name": f"{position}{n}"},
                "stats": {"pts_std": points, "rec": max(0.0, catches), "pass_td": touchdowns,
                          **({"bonus_rec_te": max(0.0, catches)} if position == "TE" else {}),
                          "adp_ppr": 4.0 * n + i + 1},
            })  # fmt: skip
    return out


@pytest.fixture(autouse=True)
def in_2027(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 8, 20))
    monkeypatch.setattr(findings_module, "_today", lambda: date(2027, 8, 20))


@pytest.fixture
def api(fake_sleeper: FakeSleeperAPI) -> Any:
    with _api(fake_sleeper) as client:
        fake_sleeper.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=_rows())
        )
        yield client


def _value(players: list[dict[str, Any]], name: str) -> float:
    return float(next(p["value"] for p in players if p["name"].endswith(name)))


def _board(api: Any, **extra: object) -> list[dict[str, Any]]:
    answer = api.get("/api/v1/board", params={"scoring": "ppr", "teams": 12, **extra})
    assert answer.status_code == 200, answer.text
    return list(answer.json()["players"])


def test_the_tier_list_counts_the_tight_end_premium(api: Any) -> None:
    # 80 catches against 80 less eleven: a premium lifts the best above the twelfth.
    assert _value(_board(api, te_premium=1.0), "TE0") > _value(_board(api), "TE0") + 5


def test_the_tier_list_counts_the_leagues_own_lineup_spots(api: Any) -> None:
    two = _board(api, slots="QB,RB,RB,WR,WR,TE,TE,FLEX,K,DEF,BN,BN,BN,BN,BN,BN")
    assert _value(two, "TE0") > _value(_board(api), "TE0") + 5


SHEET = {"platform": "sleeper", "teams": 10, "scoring": "ppr", "slot": 1}


def _sheet(api: Any, **extra: object) -> dict[str, Any]:
    for _ in range(10):
        answer = api.post("/api/v1/sheet", json={**SHEET, **extra})
        if answer.status_code != 503:
            break
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def test_the_cheat_sheet_prices_a_100_dollar_auction(api: Any) -> None:
    sheet = _sheet(api, auction=True, budget=100)
    assert sheet["advice"]["advice"]["auction"]["budgetLeft"] == 100
    assert max(p["price"] or 0 for p in sheet["board"]) < 100


def test_the_cheat_sheet_counts_a_six_point_passing_touchdown(api: Any) -> None:
    six = next(p for p in _sheet(api, passTd=6)["board"] if p["name"].endswith("QB0"))
    four = next(p for p in _sheet(api)["board"] if p["name"].endswith("QB0"))
    assert six["points"] == pytest.approx(four["points"] + 80)


def _keep(api: Any, **league: object) -> dict[str, float]:
    body = {
        "league": {"teams": 12, "scoring": "ppr", "bench": 6, "slot": 3, **league},
        "candidates": [{"playerId": "9120", "round": 5}, {"playerId": "9000", "round": 5}],
    }
    answer = api.post("/api/v1/keepers", json=body)
    assert answer.status_code == 200, answer.text
    return {o["playerId"]: o["value"] for o in answer.json()["options"]}


def test_the_keepers_page_counts_two_tight_end_spots(api: Any) -> None:
    slots = {"QB": 1, "RB": 2, "WR": 2, "TE": 2, "FLEX": 1, "K": 1, "DEF": 1, "BN": 6}
    assert _keep(api, slots=slots)["9120"] > _keep(api)["9120"] + 5


def test_the_keepers_page_counts_a_six_point_passing_touchdown(api: Any) -> None:
    assert _keep(api, passTd=6)["9000"] != _keep(api)["9000"]


@pytest.mark.parametrize(
    "slots",
    ["", "BN", "QB,junk", "QB,DL", ",".join(["WR"] * 200), "QB," + ",".join(["BN"] * 31)],
)
def test_a_lineup_that_cannot_be_is_refused(api: Any, slots: str) -> None:
    answer = api.get("/api/v1/board", params={"slots": slots})
    assert answer.status_code == 422, answer.text


def test_a_100_dollar_sheet_adds_up_and_the_usual_settings_keep_their_answer(api: Any) -> None:
    sheet = _sheet(api, auction=True, budget=100)
    # Ten teams of 16 spots: what the listed prices of the players bought come to.
    bought = sorted((p["price"] or 0 for p in sheet["board"]), reverse=True)[:160]
    assert sum(bought) == pytest.approx(1000, rel=0.15)
    # A field at its usual value makes the same draft as leaving it out.
    assert (
        _sheet(api)["snapshot"]["context"]["draftId"]
        == _sheet(api, budget=200, passTd=4)["snapshot"]["context"]["draftId"]
    )
    assert (
        _sheet(api)["snapshot"]["context"]["draftId"]
        == _sheet(api, budget=50)["snapshot"]["context"]["draftId"]
    )  # not an auction
    assert (
        _sheet(api, auction=True)["snapshot"]["context"]["draftId"]
        != sheet["snapshot"]["context"]["draftId"]
    )
