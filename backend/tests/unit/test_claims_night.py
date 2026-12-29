"""The league's waiver results (issue #2203), worked by hand."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast

from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.waivers.claims import TAKEN, ClaimResult, last_results
from ontheclock.waivers.claims_night import (
    ORDER,
    OTHER,
    OUTBID,
    money_after,
    runs_of,
    would_have_won,
)

TUESDAY = 1_789_000_000_000
FRIDAY = TUESDAY + 3 * 86_400_000
LOST = f"This player was {TAKEN}."
FULL = "Unfortunately, your roster will have too many players after this transaction."


def claim(
    team: int,
    player: str,
    bid: int = 0,
    *,
    status: str = "complete",
    at: int = TUESDAY,
    note: str | None = None,
    drop: str | None = None,
    seq: int = 0,
) -> dict[str, Any]:
    return {
        "type": "waiver",
        "status": status,
        "status_updated": at,
        "roster_ids": [team],
        "adds": {player: team},
        "drops": {drop: team} if drop else None,
        "settings": {"waiver_bid": bid, "seq": seq},
        "metadata": {"notes": note} if note else None,
    }


def lost(team: int, player: str, bid: int = 0, note: str = LOST, **more: Any) -> dict[str, Any]:
    return claim(team, player, bid, status="failed", note=note, **more)


MOVES = [
    claim(1, "100", 27, drop="900"),
    lost(3, "100", 12),
    lost(2, "100", 27),
    lost(3, "100", 8, seq=1),  # the same team again, with another player to drop
    lost(4, "100", 41, FULL),
    claim(2, "200", 3),
    lost(5, "300", 9, FULL),
    claim(6, "400", at=FRIDAY),
    claim(7, "500", 60, status="pending"),
    {**claim(7, "600"), "type": "free_agent"},
]


def test_two_runs_newest_first_and_nothing_waiting_or_free() -> None:
    friday, tuesday = runs_of(MOVES, bids=True)
    assert [p.player_id for p in friday.players] == ["400"]
    assert [p.player_id for p in tuesday.players] == ["100", "200", "300"]
    assert runs_of([], bids=True) == ()
    assert runs_of([claim(1, "100", status="pending")], bids=True) == ()


def test_the_winner_and_who_else_tried() -> None:
    top = runs_of(MOVES, bids=True)[1].players[0]
    assert (top.winner, top.bid, top.dropped) == (1, 27, "900")
    assert [(b.team, b.bid, b.reason) for b in top.others] == [
        (4, 41, OTHER),  # a drop that failed, however high the bid
        (2, 27, ORDER),
        (3, 12, OUTBID),
    ]
    assert top.others[0].note == FULL


def test_a_claim_nobody_won() -> None:
    nobody = runs_of(MOVES, bids=True)[1].players[2]
    assert (nobody.winner, nobody.bid) == (None, None)
    assert [(b.team, b.reason) for b in nobody.others] == [(5, OTHER)]


def test_without_bids_the_order_decided() -> None:
    top = runs_of(MOVES, bids=False)[1].players[0]
    assert top.bid is None
    assert {(b.bid, b.reason) for b in top.others} == {(None, ORDER), (None, OTHER)}


def test_you_would_have_won_with() -> None:
    top = runs_of(MOVES, bids=True)[1].players[0]
    assert would_have_won(top, 2, 100) == 28
    assert would_have_won(top, 3, 28) == 28
    assert would_have_won(top, 3, 27) is None  # not enough money
    assert would_have_won(top, 4, 100) is None  # something else stopped it
    assert would_have_won(top, 1, 100) is None  # got him
    assert would_have_won(top, 9, 100) is None  # didn't try


def test_money_after_an_older_run_gives_back_what_came_later() -> None:
    later = [
        *MOVES,
        claim(1, "700", 5, at=FRIDAY),
        {
            "type": "trade",
            "status": "complete",
            "status_updated": FRIDAY,
            "waiver_budget": [{"sender": 2, "receiver": 3, "amount": 10}],
        },
    ]
    tuesday = datetime.fromtimestamp(TUESDAY / 1000, UTC)
    left = money_after({1: 50, 2: 60, 3: 80}, later, tuesday)
    assert left == {1: 55, 2: 70, 3: 70}
    friday = datetime.fromtimestamp(FRIDAY / 1000, UTC)
    assert money_after({1: 50}, later, friday) == {1: 50}


def test_it_agrees_with_the_claims_line_about_my_own_claims() -> None:
    now = datetime.fromtimestamp(TUESDAY / 1000 + 3600, UTC)
    mine = last_results(MOVES, 3, [], now)
    assert mine is not None
    assert mine.claims == (ClaimResult("100", False, 12, None, 1, 27),)
    top = runs_of(MOVES, bids=True)[1].players[0]
    assert (top.winner, top.bid) == (1, 27)
    assert next(b.bid for b in top.others if b.team == 3) == 12


class League:
    """Sleeper for the route: a FAAB league in week 3, whose run is filed under week 2."""

    status = "in_season"
    kind = 2

    def __init__(self) -> None:
        self.asked: list[str] = []

    async def get_raw_nfl_state(self) -> Any:
        return {"season": "2026", "season_type": "regular", "week": 3}

    async def get_user(self, name: str) -> Any:
        return type("User", (), {"user_id": name})()

    async def get_raw(self, path: str) -> Any:
        self.asked.append(path)
        if path.endswith("/rosters"):
            return [
                {"roster_id": n, "owner_id": f"u{n}", "settings": {"waiver_budget_used": n}}
                for n in range(1, 8)
            ]
        if path.endswith("/users"):
            return [{"user_id": "u1", "metadata": {"team_name": "Mud Hens"}}]
        if path.endswith("/transactions/2"):
            return MOVES
        if "/transactions/" in path:
            return []
        return {
            "season": "2026",
            "status": self.status,
            "settings": {"waiver_type": self.kind, "waiver_budget": 100},
        }


def get(league: League, query: str = "") -> Any:
    app = create_app(Settings(environment="test"))
    with TestClient(app) as api:
        app.state.sleeper_client = cast(SleeperClient, league)
        return api.get(f"/api/v1/sleeper/leagues/123/claims{query}")


def test_the_route_shows_the_latest_week_with_a_run() -> None:
    answer = get(League(), "?user=u2")
    assert answer.status_code == 200
    body = answer.json()
    assert (body["week"], body["currentWeek"], body["bids"], body["myTeam"]) == (2, 3, True, 2)
    assert body["teamNames"] == {"1": "Mud Hens"}
    friday, tuesday = body["runs"]
    assert friday["money"][0] == {"team": 1, "left": 99}
    top = tuesday["players"][0]
    assert top["wouldHaveWon"] == 28
    assert top["player"]["playerId"] == "100"
    assert top["dropped"]["playerId"] == "900"


def test_an_asked_week_is_shown_even_without_a_run() -> None:
    body = get(League(), "?week=1").json()
    assert (body["week"], body["runs"]) == (1, [])


def test_a_league_without_bids_has_no_money() -> None:
    league = League()
    league.kind = 0
    body = get(league).json()
    assert body["bids"] is False
    assert body["runs"][0]["money"] == []


def test_nothing_before_the_draft() -> None:
    league = League()
    league.status = "pre_draft"
    answer = get(league)
    assert answer.status_code == 409
    assert answer.json()["detail"] == "no week of this league has been played yet"
    assert not any("/transactions/" in path for path in league.asked)
