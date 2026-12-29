"""A league's newest moves (issue #2045): each kind of move, what is left out, the
order, and what the two routes read."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from ontheclock.transactions import activity, service
from ontheclock.transactions.activity import ActivityKind, espn_moves, sleeper_moves
from ontheclock.transactions.espn import HistoryMove
from ontheclock.transactions.report import CardPlayer
from tests.conftest import FakeSleeperAPI
from tests.unit import test_api_transactions as cards
from tests.unit.test_api_transactions import LEAGUE, _api, _history

ROUTE = f"/api/v1/sleeper/leagues/{LEAGUE}/activity"
ESPN = "/api/v1/espn/leagues/555"
league = cards.league
RUNNING = f"/league/{LEAGUE}/transactions/4"


def _about(player: str) -> CardPlayer:
    return CardPlayer(player, f"P {player}", "RB", "KC")


def _move(kind: str, at: int = 1_000, **rest: Any) -> dict[str, Any]:
    return {"type": kind, "status": "complete", "status_updated": at} | rest


def _one(item: dict[str, Any], *, bids: bool = False) -> activity.Activity:
    (move,) = sleeper_moves({1: [item]}, _about, bids=bids)
    return move


def _names(players: tuple[CardPlayer, ...]) -> list[str]:
    return [p.player_id for p in players]


@pytest.mark.parametrize(
    ("kind", "moved", "expected"),
    [
        ("waiver", {"adds": {"a": 1}, "drops": {"b": 1}}, ActivityKind.CLAIM),
        ("free_agent", {"adds": {"a": 1}}, ActivityKind.FREE_AGENT),
        ("free_agent", {"adds": None, "drops": {"b": 1}}, ActivityKind.DROP),
        ("waiver", {"drops": {"b": 1}}, ActivityKind.DROP),
        ("commissioner", {"drops": {"b": 1}}, ActivityKind.COMMISSIONER),
    ],
)
def test_each_kind_of_move(kind: str, moved: dict[str, Any], expected: ActivityKind) -> None:
    move = _one(_move(kind, **moved))
    assert move.kind is expected
    assert move.at_ms == 1_000
    (side,) = move.sides
    assert side.team == 1
    assert _names(side.gets) == list(moved.get("adds") or {})
    assert _names(side.gives) == list(moved.get("drops") or {})


def test_a_claim_s_price_shows_only_where_waivers_go_to_the_highest_bid() -> None:
    claim = _move("waiver", adds={"a": 1}, settings={"waiver_bid": 0, "seq": 1})
    assert _one(claim, bids=True).paid == 0
    assert _one(claim).paid is None
    assert _one(_move("free_agent", adds={"a": 1}), bids=True).paid is None


def test_a_three_team_trade_is_one_move_with_its_picks_and_money() -> None:
    trade = _move(
        "trade",
        roster_ids=[1, 2, 3],
        adds={"a": 1, "b": 2},
        drops={"a": 2, "b": 1},
        draft_picks=[
            {"season": "2027", "round": 2, "roster_id": 1, "previous_owner_id": 1, "owner_id": 3},
            {"season": "2027", "round": 5, "roster_id": 2, "previous_owner_id": 2, "owner_id": 2},
            "nonsense",
        ],
        waiver_budget=[{"sender": 2, "receiver": 3, "amount": 15}],
    )
    move = _one(trade)
    assert move.kind is ActivityKind.TRADE
    sides = {s.team: s for s in move.sides}
    assert sorted(sides) == [1, 2, 3]
    assert (_names(sides[1].gets), _names(sides[1].gives)) == (["a"], ["b"])
    assert (sides[3].gets, sides[3].gives, sides[3].money) == ((), (), 15)
    assert [(p.season, p.round, p.from_team) for p in sides[3].picks] == [("2027", 2, 1)]
    assert sides[1].picks == sides[2].picks == ()


@pytest.mark.parametrize(
    "item",
    [
        _move("waiver", adds={"a": 1}) | {"status": "failed"},
        _move("waiver", adds={"a": 1}) | {"status": "pending"},
        _move("something new", adds={"a": 1}),
        _move("commissioner"),
        _move("free_agent", adds={"a": "x"}),
        "not a move",
    ],
)
def test_what_changed_no_roster_is_left_out(item: Any) -> None:
    assert sleeper_moves({1: [item]}, _about, bids=False) == ()


def test_the_newest_come_first_and_only_so_many(monkeypatch: pytest.MonkeyPatch) -> None:
    def add(at: int, tid: str) -> dict[str, Any]:
        return _move("free_agent", at, adds={tid: 1}, transaction_id=tid)

    second = [add(20, "a"), add(20, "b"), add(30, "new")]
    weeks = {1: [add(10, "old")], 2: second, 3: None}
    moves = sleeper_moves(weeks, _about, bids=False)
    assert [m.sides[0].gets[0].player_id for m in moves] == ["new", "b", "a", "old"]
    # Equal times keep one order however Sleeper lists them.
    second.reverse()
    assert sleeper_moves(weeks, _about, bids=False) == moves
    monkeypatch.setattr(activity, "MAX_MOVES", 2)
    assert sleeper_moves(weeks, _about, bids=False) == moves[:2]


def test_espn_moves_are_in_week_order_with_no_times() -> None:
    def add(week: int, player: int, gives: tuple[int, ...] = ()) -> HistoryMove:
        side = {"team": 1, "gets": [player] if player else [], "gives": list(gives)}
        return HistoryMove.model_validate({"kind": "waiver", "week": week, "sides": [side]})

    moves = espn_moves([add(1, 5), add(2, 6), add(2, 0, (7,)), add(1, 8)], _about)
    assert [m.week for m in moves] == [2, 2, 1, 1]
    assert [m.kind for m in moves] == [
        ActivityKind.DROP, ActivityKind.CLAIM, ActivityKind.CLAIM, ActivityKind.CLAIM,
    ]  # fmt: skip
    assert [p.player_id for m in moves for p in m.sides[0].gets] == ["6", "8", "5"]
    assert all(m.at_ms is None and m.paid is None for m in moves)


def test_a_player_dropped_this_morning_is_first_with_who_dropped_him(
    league: FakeSleeperAPI,
) -> None:
    league.responses[RUNNING] = [_move("free_agent", 1_790_000_000_000, drops={"other": 1})]
    with _api() as api:
        response = api.get(ROUTE)
    assert response.status_code == 200, response.text
    first, trade = response.json()["moves"]
    assert (first["kind"], first["week"]) == ("drop", 4)
    assert first["at"].startswith("2026-09-21T")
    (side,) = first["sides"]
    assert side["team"] == 1
    assert [p["name"] for p in side["gives"]] == ["P other"]
    assert trade["kind"] == "trade"


def test_the_page_costs_one_read_more_than_the_report_card_and_keeps_it(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    league.responses[RUNNING] = []
    with _api() as api:
        assert api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/transactions").status_code == 200
        calls = len(league.calls)
        assert api.get(ROUTE).status_code == 200
        assert league.calls[calls:] == [RUNNING]
        assert api.get(ROUTE).status_code == 200
        assert len(league.calls) == calls + 1
    assert service.LATEST_SECONDS == 120


def test_a_player_nobody_lists_and_a_league_with_no_moves(league: FakeSleeperAPI) -> None:
    for week in (1, 2, 3):
        league.responses[f"/league/{LEAGUE}/transactions/{week}"] = []
    league.responses[RUNNING] = []
    with _api() as api:
        assert api.get(ROUTE).json() == {"moves": [], "readAt": None}
    league.responses[RUNNING] = [_move("free_agent", adds={"999": 2})]
    with _api() as api:
        (move,) = api.get(ROUTE).json()["moves"]
    assert move["sides"][0]["gets"][0]["name"] == "Unknown player"


def test_before_week_one_and_odd_answers(league: FakeSleeperAPI) -> None:
    league.responses[RUNNING] = {"not": "a list"}
    with _api() as api:
        assert api.get(ROUTE).status_code == 502
        assert api.get("/api/v1/sleeper/leagues/abc/activity").status_code == 422
    for week in (1, 2, 3):
        league.responses[f"/league/{LEAGUE}/matchups/{week}"] = []
    with _api() as api:
        assert api.get(ROUTE).status_code == 409


def test_espn_reads_its_moves_from_the_kept_history() -> None:
    with _api() as api:
        assert api.get(f"{ESPN}/activity").status_code == 404
        assert api.post(f"{ESPN}/transactions", json=_history()).status_code == 200
        response = api.get(f"{ESPN}/activity")
    assert response.status_code == 200, response.text
    (trade,) = response.json()["moves"]
    assert (trade["kind"], trade["week"], trade["at"], trade["paid"]) == ("trade", 1, None, None)
    sides = {s["team"]: [p["name"] for p in s["gets"]] for s in trade["sides"]}
    assert sides == {1: ["P20"], 2: ["P1", "P2"]}


def test_espn_s_read_time_is_the_extension_s_not_the_upload_s() -> None:
    """The extension sends a kept read again for hours (#2049)."""
    now = datetime.now(UTC)
    five_hours_ago = now - timedelta(hours=5)
    later = now + timedelta(days=1)
    with _api() as api:
        for said in (five_hours_ago, five_hours_ago, later):
            body = _history() | {"readAt": int(said.timestamp() * 1000)}
            assert api.post(f"{ESPN}/transactions", json=body).status_code == 200
            read = datetime.fromisoformat(api.get(f"{ESPN}/activity").json()["readAt"])
            if said == later:
                assert read <= datetime.now(UTC)
            else:
                assert abs((read - said).total_seconds()) < 1


def test_only_the_newest_moves_of_a_league_stay_in_memory(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(activity, "MAX_MOVES", 3)

    def add(at: int) -> dict[str, Any]:
        return _move("free_agent", at, adds={"other": 1}, transaction_id=str(at))

    for week in (1, 2, 3):
        league.responses[f"/league/{LEAGUE}/transactions/{week}"] = [
            add(week * 100 + n) for n in range(5)
        ]
    league.responses[RUNNING] = [add(900 + n) for n in range(2)]
    with _api() as api:
        assert len(api.get(ROUTE).json()["moves"]) == 3
        kept = api.app.state.transactions  # type: ignore[attr-defined]
        assert [m.at_ms for m in kept._seen[LEAGUE].finished] == [304, 303, 302]
        assert len(kept._latest[LEAGUE][0]) == 2
