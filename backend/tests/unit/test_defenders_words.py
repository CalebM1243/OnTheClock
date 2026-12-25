"""What a league that starts individual defenders is told of players we don't rate (#1538)."""

from __future__ import annotations

import pytest

from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_transactions import LEAGUE as SEASON
from tests.unit.test_api_transactions import ROUTE as MOVES
from tests.unit.test_api_transactions import TRADE
from tests.unit.test_api_transactions import league as season
from tests.unit.test_lineup_api import _api
from tests.unit.test_lineup_defenders import _defenders
from tests.unit.test_trades_api import LEAGUE, ROUTE, league

__all__ = ["league", "season"]  # the Sleeper fixtures, used by name


def test_a_defender_on_a_roster_is_marked_as_not_rated(league: FakeSleeperAPI) -> None:
    _defenders(league)
    with _api() as api:
        body = api.get(f"{ROUTE}/trade-league").json()
    marked = {p["playerId"] for t in body["teams"] for p in t["players"] if p.get("unrated")}
    assert marked == {"9001", "9002", "9003", "9004"}


def test_the_answer_marks_him_and_is_the_same_as_without_him(league: FakeSleeperAPI) -> None:
    _defenders(league)
    asked = {"teamA": "1", "teamB": "2", "aGives": ["9001"], "bGives": ["9003"]}
    with _api() as api:
        answer = api.post(f"{ROUTE}/trade-analysis", json=asked)
    assert answer.status_code == 200, answer.text
    sides = answer.json()["sides"]
    assert [[p.get("unrated") for p in s["gets"]] for s in sides] == [[True], [True]]
    assert [s["value"] for s in sides] == [0.0, 0.0]


def test_a_league_without_defender_spots_marks_nobody(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE}/rosters"][0]["players"].append("9001")
    with _api() as api:
        answer = api.get(f"{ROUTE}/trade-league")
    assert '"9001"' in answer.text
    assert "unrated" not in answer.text


def _with_defenders(fake: FakeSleeperAPI, seats: list[str]) -> None:
    """Two linebackers on the season's rosters, swapped for one another in week 1."""
    base = fake.responses[f"/league/{SEASON}"]
    fake.responses[f"/league/{SEASON}"] = {**base, "roster_positions": seats}
    for week in (1, 2, 3):
        held = ("d1", "d2") if week == 1 else ("d2", "d1")
        for entry, player in zip(
            fake.responses[f"/league/{SEASON}/matchups/{week}"], held, strict=True
        ):
            entry["players"] = [*entry["players"], player]
            entry["players_points"] = {**entry["players_points"], player: 9.0}
    swap = {
        **TRADE,
        "transaction_id": "77",
        "adds": {"d2": 1, "d1": 2},
        "drops": {"d1": 1, "d2": 2},
    }
    fake.responses[f"/league/{SEASON}/transactions/1"] = [TRADE, swap]


@pytest.mark.parametrize(
    ("seats", "marks"),
    [(["RB", "RB", "LB", "BN"], [False, True]), (["RB", "RB", "BN", "BN"], [False, False])],
)
def test_a_trade_of_defenders_alone_has_no_grade(
    season: FakeSleeperAPI, seats: list[str], marks: list[bool]
) -> None:
    _with_defenders(season, seats)
    with _api() as api:
        answer = api.get(MOVES)
    assert answer.status_code == 200, answer.text
    trades = [m for m in answer.json()["moves"] if m["kind"] == "trade"]
    assert [bool(t.get("unrated")) for t in trades] == marks  # the star's trade keeps its grade
    assert trades[0]["winner"] == 1
