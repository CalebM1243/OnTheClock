"""Waiver advice in a league whose teams keep their players from one season to the next."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.config import Settings
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.dynasty.trade_value import Chart, ChartPlayer, TradeFormat, load_chart_file
from ontheclock.main import create_app
from ontheclock.waivers import keeping
from ontheclock.waivers.addable import Add
from ontheclock.waivers.keeping import kept_players
from ontheclock.waivers.live import LivePlayer, advise
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import ROUTE, _league_with, league

__all__ = ["league"]  # the Sleeper fixture, used by name


def _row(pid: str, pos: str, pts: float, dynasty: float, status: str | None = None) -> Any:
    return {"player_id": pid, "season": "2026", "company": "madeup",
            "stats": {"pts_std": pts, "adp_dynasty_ppr": dynasty},
            "player": {"first_name": "P", "last_name": pid, "position": pos, "team": "KC",
                       "injury_status": status}}  # fmt: skip


# "star" is out for the season and 4th in every dynasty draft list; "w2" is a bench
# receiver nobody keeps, who still scores a little this month.
ROWS = [
    _row("q1", "QB", 20, 30), _row("r1", "RB", 14, 20), _row("star", "WR", 0, 4, "IR"),
    _row("w1", "WR", 12, 40), _row("w2", "WR", 3, 330), _row("fa", "RB", 13, 200),
    _row("theirs", "RB", 30, 1),
    *(_row(f"x{n}", "WR", 0.1, 50 + n) for n in range(320)),
]  # fmt: skip


def _answer(league: FakeSleeperAPI, kind: int) -> dict[str, Any]:
    _league_with(league, settings={"waiver_type": 2, "waiver_budget": 100, "type": kind,
                                   "max_keepers": 3})  # fmt: skip
    league.responses[next(k for k in league.responses if k.endswith("/rosters"))][0]["players"] = [
        "q1", "r1", "star", "w1", "w2"
    ]  # fmt: skip
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        league.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=ROWS)
        )
    settings = Settings(
        environment="test", api_requests_per_minute=100_000, advice_projections="sleeper"
    )
    with TestClient(create_app(settings)) as api:
        answer = api.get(ROUTE, params={"user": "me_user"})
        assert answer.status_code == 200, answer.text
        body: dict[str, Any] = answer.json()
        return body


def _moves(league: FakeSleeperAPI, kind: int) -> list[dict[str, Any]]:
    return list(_answer(league, kind)["moves"])


def test_a_redraft_league_drops_the_star_who_is_out_for_the_year(league: FakeSleeperAPI) -> None:
    """Right today, and must stay: nothing he does next year is worth anything here."""
    assert [m["drop"]["playerId"] for m in _moves(league, 0)][:1] == ["star"]


@pytest.mark.parametrize("kind", [1, 2], ids=["keeper", "dynasty"])
def test_a_league_that_keeps_players_never_drops_him(league: FakeSleeperAPI, kind: int) -> None:
    drops = {(m["drop"] or {}).get("playerId") for m in _moves(league, kind)}
    assert "star" not in drops


@pytest.mark.parametrize("kind", [0, 1, 2])
def test_the_answer_says_whether_the_league_keeps_players(
    league: FakeSleeperAPI, kind: int
) -> None:
    body = _answer(league, kind)
    assert body["keepsPlayers"] is (kind != 0)


def test_a_kept_player_who_is_out_may_still_go_to_injured_reserve() -> None:
    mine = {"q1": Position.QB, "star": Position.RB, "r2": Position.RB}
    players = {
        p: LivePlayer(
            p, p, pos, "KC", "IR" if p == "star" else None, 0.0 if p == "star" else 9.0, 9
        )
        for p, pos in mine.items()
    }
    players["fa"] = LivePlayer("fa", "fa", Position.RB, "KC", None, 30.0, 30.0)
    advice = advise(
        week=10, roster_positions=["QB", "RB", "FLEX"], roster=list(mine),
        rostered=frozenset(mine), players=players, budget_left=None, projections_at=None,
        stash=["star"], open_ir=1, keep=frozenset(mine),
    )  # fmt: skip
    [move] = advice.moves
    assert (move.add.player_id, move.drop) == ("fa", None)
    assert move.to_ir is not None
    assert move.to_ir.player_id == "star"


def test_when_everyone_is_kept_there_is_no_move() -> None:
    players = {"r1": LivePlayer("r1", "r1", Position.RB, "KC", None, 2.0, 2.0)}
    players["fa"] = LivePlayer("fa", "fa", Position.RB, "KC", None, 30.0, 30.0)
    advice = advise(
        week=10, roster_positions=["RB"], roster=["r1"], rostered=frozenset(["r1"]),
        players=players, budget_left=None, projections_at=None, keep=frozenset(["r1"]),
    )  # fmt: skip
    assert advice.moves == ()
    assert advice.lock_hold == ""


def _read_of(chart: Chart | None, *, slow: bool = False) -> Any:
    async def read(fmt: TradeFormat) -> Chart | None:
        if slow:
            await asyncio.sleep(60)
        return chart

    return read


@pytest.mark.parametrize(
    ("kind", "max_keepers", "expected"), [(1, None, 6), (1, 1, 2), (2, None, 4)]
)
def test_how_many_players_are_worth_keeping(
    kind: int, max_keepers: int | None, expected: int
) -> None:
    curves = load_chart_file().formats[TradeFormat.ONE_QB]
    players = tuple(ChartPlayer(str(n), "x", "RB", None, n, 1.0) for n in range(1, 40))
    chart = Chart(format=TradeFormat.ONE_QB, players=players, curves=curves)
    settings = {"type": kind} | ({} if max_keepers is None else {"max_keepers": max_keepers})
    kept = asyncio.run(
        kept_players(_read_of(chart), settings, teams=2, seats=[RosterSlot.RB, RosterSlot.WR])
    )
    assert len(kept) == expected


def test_a_chart_that_is_slow_or_missing_keeps_nobody(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(keeping, "CHART_SECONDS", 0.01)
    for read in (None, _read_of(None), _read_of(None, slow=True)):
        assert asyncio.run(kept_players(read, {"type": 2}, teams=12, seats=[])) == frozenset()


def test_a_kept_player_on_a_locked_bench_is_still_never_the_drop() -> None:
    mine = {"r1": 9.0, "k": 0.5, "w": 8.0}
    players = {p: LivePlayer(p, p, Position.RB, "KC", None, pts, pts) for p, pts in mine.items()}
    players["fa"] = LivePlayer("fa", "fa", Position.RB, "KC", None, 30.0, 30.0)
    advice = advise(
        week=10, roster_positions=["RB", "RB", "BN"], roster=list(mine),
        rostered=frozenset(mine), players=players, budget_left=None, projections_at=None,
        started=frozenset({"k"}), bench_locked=frozenset({"k"}), keep=frozenset({"k"}),
        addable={"fa": Add.CLAIM}, claims_after=True,
    )  # fmt: skip
    assert advice.moves
    assert all(m.drop is not None and m.drop.player_id != "k" for m in advice.moves)


def test_it_does_not_blame_locked_players_when_only_kept_ones_are_in_the_way() -> None:
    players = {"r1": LivePlayer("r1", "r1", Position.RB, "KC", None, 2.0, 2.0)}
    players["fa"] = LivePlayer("fa", "fa", Position.RB, "KC", None, 30.0, 30.0)
    advice = advise(
        week=10, roster_positions=["RB"], roster=["r1"], rostered=frozenset(["r1"]),
        players=players, budget_left=None, projections_at=None, keep=frozenset(["r1"]),
        frozen=frozenset(["r1"]),
    )  # fmt: skip
    assert (advice.moves, advice.lock_hold) == ((), "")


@pytest.mark.parametrize(
    ("seats", "fmt"),
    [
        ([RosterSlot.QB, RosterSlot.RB], TradeFormat.ONE_QB),
        ([RosterSlot.QB, RosterSlot.SUPER_FLEX], TradeFormat.SUPERFLEX),
    ],
)
def test_a_second_quarterback_spot_reads_the_superflex_list(
    seats: list[RosterSlot], fmt: TradeFormat
) -> None:
    asked: list[TradeFormat] = []

    async def read(wanted: TradeFormat) -> Chart | None:
        asked.append(wanted)
        return None

    asyncio.run(kept_players(read, {"type": 2}, teams=12, seats=seats))
    assert asked == [fmt]
