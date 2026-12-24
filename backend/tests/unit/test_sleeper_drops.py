"""Sleeper pickups must not name a drop Sleeper refuses, or the same drop twice."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest

from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.alerts_push.loop import SleeperWaiverReader
from ontheclock.alerts_push.store import League
from ontheclock.alerts_push.sunday import waiver_lines
from ontheclock.api.waivers import streamed
from ontheclock.domain.enums import Position
from ontheclock.domain.enums import RosterSlot as Slot
from ontheclock.waivers.addable import Add
from ontheclock.waivers.live import LiveMove, LivePlayer, advise
from ontheclock.waivers.matchup import Game, WeekLines
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.spot_pool import SpotPool
from tests.conftest import FakeSleeperAPI
from tests.unit.test_alerts_loop import at
from tests.unit.test_alerts_sunday import Lines as SundayLines
from tests.unit.test_alerts_sunday import _slate, _unlimited
from tests.unit.test_api_waiver_stream import SUNDAY, WEEK
from tests.unit.test_api_waivers import LEAGUE, ROUTE, _api, _row, league  # noqa: F401


class Lines:
    def __init__(self, week: WeekLines, now: datetime) -> None:
        self._week, self._now = week, now

    def now(self) -> datetime:
        return self._now

    async def byes(self, season: int) -> None:
        return None

    async def week(self, season: int, week: int) -> WeekLines:
        return self._week


def _on(pid: str, position: str, points: float, team: str) -> dict[str, Any]:
    row = _row(pid, position, points)
    row["player"]["team"] = team
    return row


def _page(
    fake: FakeSleeperAPI,
    rows: list[dict[str, Any]],
    lines: Lines,
    settings: dict[str, Any],
    slots: list[str],
    **roster: Any,
) -> dict[str, Any]:
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        fake.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=rows)
        )
    info = fake.responses[f"/league/{LEAGUE}"]
    info["settings"] = {"waiver_type": 2, "waiver_budget": 100, **settings}
    info["roster_positions"] = slots
    fake.responses[f"/league/{LEAGUE}/rosters"][0].update(roster)
    with _api() as api:
        api.app.state.game_lines = lines  # type: ignore[attr-defined]
        response = api.get(ROUTE, params={"user": "me_user"})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


@pytest.mark.parametrize("bench_lock", [0, 1])
def test_a_bench_player_who_has_played_is_no_drop_where_benches_lock(
    league: FakeSleeperAPI,  # noqa: F811
    bench_lock: int,
) -> None:
    """KC played at 1 PM Eastern; BUF plays tonight. It is 2 PM."""
    rows = [
        _on("q1", "QB", 20, "KC"), _on("r1", "RB", 14, "BUF"), _on("w1", "WR", 12, "BUF"),
        _on("w3", "WR", 9, "BUF"), _on("w2", "WR", 3, "KC"), _on("fa", "RB", 15, "BUF"),
    ]  # fmt: skip
    games = {
        "KC": Game(-3, 44, True, SUNDAY),
        "BUF": Game(3, 44, True, SUNDAY + timedelta(hours=7)),
    }
    body = _page(
        league, rows, Lines(WeekLines(games, SUNDAY), SUNDAY + timedelta(hours=1)),
        {"bench_lock": bench_lock}, ["QB", "RB", "WR", "FLEX", "BN"],
        players=["q1", "r1", "w1", "w3", "w2"], starters=["q1", "r1", "w1", "w3"],
    )  # fmt: skip
    drops = [m["drop"]["playerId"] for m in body["moves"] if m["drop"]]
    if bench_lock:
        assert "w2" not in drops  # Sleeper refuses it
    else:
        assert drops == ["w2"]


DEFENSES = WeekLines({**WEEK.games, "SF": Game(-9, 44, True, SUNDAY)}, WEEK.read_at)


def test_a_defense_swap_does_not_drop_who_already_went_for_an_ir_return(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    rows = [
        _on("q1", "QB", 20, "KC"), _on("r1", "RB", 14, "KC"), _on("w1", "WR", 12, "KC"),
        _on("r3", "RB", 15, "KC"), _on("ir", "WR", 13, "KC"),
        *(_on(team, "DEF", 7, team) for team in ("KC", "SF", "BUF")),
    ]  # fmt: skip
    body = _page(
        league, rows, Lines(DEFENSES, SUNDAY - timedelta(days=2)), {"reserve_slots": 1},
        ["QB", "RB", "WR", "FLEX", "DEF", "BN"],
        players=["q1", "r1", "w1", "r3", "KC", "SF", "ir"], reserve=["ir"],
    )  # fmt: skip
    gone = {r["drop"]["playerId"] for r in body["irReturns"] if r["drop"]}
    assert gone  # the roster is full, so someone goes for the player leaving IR
    assert not gone & {s["drop"]["playerId"] for s in body["streams"] if s["drop"]}


def test_a_defense_needs_a_drop_when_a_move_above_takes_the_last_spot(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    rows = [
        _on("q1", "QB", 20, "KC"), _on("r1", "RB", 14, "KC"), _on("w1", "WR", 12, "KC"),
        _on("w3", "WR", 3, "KC"), _on("fa", "RB", 15, "KC"), _on("BUF", "DEF", 7, "BUF"),
    ]  # fmt: skip
    body = _page(
        league, rows, Lines(WEEK, SUNDAY - timedelta(days=2)), {},
        ["QB", "RB", "WR", "FLEX", "DEF"], players=["q1", "r1", "w1", "w3"],
    )  # fmt: skip
    [move], [swap] = body["moves"], body["streams"]
    assert move["drop"] is None  # it takes the one open spot
    assert swap["drop"] is not None or swap["needsDrop"]


def _man(pid: str, position: Position, points: float) -> LivePlayer:
    return LivePlayer(pid, pid, position, "KC", None, points, points)


def _sunday(fa_state: Add, fa_points: float) -> list[tuple[str, str | None]]:
    """A full roster whose bench receiver has played; one free running back."""
    mine = {
        "q1": (Position.QB, 20.0), "r1": (Position.RB, 14.0), "w1": (Position.WR, 12.0),
        "w3": (Position.WR, 9.0), "w2": (Position.WR, 3.0),
    }  # fmt: skip
    players = {pid: _man(pid, position, pts) for pid, (position, pts) in mine.items()}
    players["fa"] = _man("fa", Position.RB, fa_points)
    advice = advise(
        week=10, roster_positions=["QB", "RB", "WR", "FLEX", "BN"], roster=list(mine),
        rostered=frozenset(mine), players=players, budget_left=100, projections_at=None,
        started=frozenset({"w2"}), bench_locked=frozenset({"w2"}), locked={},
        addable={"fa": fa_state}, add_now_first=True,
    )  # fmt: skip
    return [(m.add.player_id, None if m.drop is None else m.drop.player_id) for m in advice.moves]


def test_a_claim_may_still_drop_a_bench_player_who_has_played() -> None:
    """A claim runs after the games, when he may be dropped again."""
    assert _sunday(Add.CLAIM, 30) == [("fa", "w2")]


def test_an_add_made_now_may_not_drop_him() -> None:
    moves = _sunday(Add.NOW, 30)
    assert moves
    assert "w2" not in [drop for _, drop in moves]


def test_the_sunday_alert_names_the_next_best_drop(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    rows = [
        _on("q1", "QB", 20, "BUF"), _on("r1", "RB", 14, "BUF"), _on("w1", "WR", 12, "BUF"),
        _on("w3", "WR", 9, "BUF"), _on("w4", "WR", 4, "BUF"), _on("w2", "WR", 3, "KC"),
        _on("fa", "RB", 15, "BUF"),
    ]  # fmt: skip
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        league.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=rows)
        )
    info = league.responses[f"/league/{LEAGUE}"]
    info["settings"] = {
        "waiver_type": 2, "waiver_budget": 100, "bench_lock": 1,
        "waiver_day_of_week": 2, "waiver_clear_days": 2,
    }  # fmt: skip
    info["roster_positions"] = ["QB", "RB", "WR", "FLEX", "BN", "BN"]
    league.responses[f"/league/{LEAGUE}/rosters"][0].update(
        players=["q1", "r1", "w1", "w3", "w4", "w2"], starters=["q1", "r1", "w1", "w3"]
    )
    for number in (14, 15):
        league.responses[f"/league/{LEAGUE}/transactions/{number}"] = []
    now = at("2026-12-20", "14:00")
    games = WeekLines(
        {
            "KC": Game(-3, 44, True, at("2026-12-20", "13:00")),
            "BUF": Game(3, 44, True, at("2026-12-20", "20:20")),
        },
        now,
    )

    class Played(SundayLines):
        async def week(self, season: int, week: int) -> WeekLines:
            return games

    with _api() as api:
        api.app.state.game_lines = Played(now)  # type: ignore[attr-defined]
        api.get(ROUTE, params={"user": "me_user"})
        service: WaiverService = api.app.state.waivers  # type: ignore[attr-defined]
        service._clock = lambda: now
        _unlimited(service)
        reader = SleeperWaiverReader(service, Played(now))  # type: ignore[arg-type]
        assert api.portal is not None
        mine = League("sleeper", LEAGUE, "me_user")
        read = api.portal.call(reader, 1, mine, _slate(15))
    assert read.advice is not None
    first = waiver_lines(read.advice)[0]
    drops = [m.drop.player_id for m in read.advice.moves if m.drop]
    assert drops
    assert "w2" not in drops
    assert read.advice.moves[0].drop is not None
    assert f"drop {read.advice.moves[0].drop.name}" in first


@pytest.mark.parametrize(
    ("day", "clock"),
    [("2026-12-20", "23:30"), ("2026-12-21", "21:30"), ("2026-12-22", "10:00")],
)
def test_a_claim_after_the_last_kickoff_may_drop_a_locked_bench_player(
    league: FakeSleeperAPI,  # noqa: F811
    day: str,
    clock: str,
) -> None:
    """Sunday night, Monday night and Tuesday: the claim runs after the week's games."""
    rows = [
        _on("q1", "QB", 20, "KC"), _on("r1", "RB", 14, "BUF"), _on("w1", "WR", 12, "BUF"),
        _on("w3", "WR", 9, "BUF"), _on("w2", "WR", 3, "KC"), _on("fa", "RB", 25, "KC"),
    ]  # fmt: skip
    for row in rows:  # season totals: the later weeks are per game
        row["stats"] = {key: value * 17 for key, value in row["stats"].items()}
    games = {
        "KC": Game(-3, 44, True, at("2026-12-20", "13:00")),
        "BUF": Game(3, 44, True, at("2026-12-20", "16:25")),
        "SF": Game(3, 44, True, at("2026-12-21", "20:15")),
    }
    for number in (14, 15):
        league.responses[f"/league/{LEAGUE}/transactions/{number}"] = []
    now = at(day, clock)
    body = _page(
        league, rows, Lines(WeekLines(games, now), now),
        {"bench_lock": 1, "waiver_day_of_week": 2, "waiver_clear_days": 2,
         "playoff_week_start": 18},
        ["QB", "RB", "WR", "FLEX", "BN"],
        players=["q1", "r1", "w1", "w3", "w2"], starters=["q1", "r1", "w1", "w3"],
    )  # fmt: skip
    moves = [(m["add"]["playerId"], m["drop"] and m["drop"]["playerId"]) for m in body["moves"]]
    assert moves == [("fa", "w2")]


def test_two_open_spots_and_one_move_leave_room_for_the_defense(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    rows = [
        _on("q1", "QB", 20, "KC"), _on("r1", "RB", 14, "KC"), _on("w1", "WR", 12, "KC"),
        _on("w3", "WR", 3, "KC"), _on("fa", "RB", 15, "KC"), _on("BUF", "DEF", 7, "BUF"),
    ]  # fmt: skip
    body = _page(
        league, rows, Lines(WEEK, SUNDAY - timedelta(days=2)), {},
        ["QB", "RB", "WR", "FLEX", "DEF", "BN"], players=["q1", "r1", "w1", "w3"],
    )  # fmt: skip
    [move], [swap] = body["moves"], body["streams"]
    assert move["drop"] is None
    assert (swap["drop"], swap["needsDrop"]) == (None, False)


def test_the_second_of_two_defenses_needs_a_drop_with_one_open_spot(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    rows = [
        _on("q1", "QB", 20, "KC"), _on("r1", "RB", 14, "KC"), _on("w1", "WR", 12, "KC"),
        _on("w3", "WR", 9, "KC"), _on("r3", "RB", 8, "KC"),
        *(_on(team, "DEF", 7, team) for team in ("SF", "BUF")),
    ]  # fmt: skip
    body = _page(
        league, rows, Lines(DEFENSES, SUNDAY - timedelta(days=2)), {},
        ["QB", "RB", "WR", "FLEX", "DEF", "DEF"], players=["q1", "r1", "w1", "w3", "r3"],
    )  # fmt: skip
    assert [s["needsDrop"] for s in body["streams"]] == [False, True]


def test_a_move_to_injured_reserve_takes_no_open_spot() -> None:
    mine = {"r1": _man("r1", Position.RB, 14), "fa": _man("fa", Position.RB, 15)}
    advice = advise(
        week=10, roster_positions=["RB", "DEF", "BN"], roster=["r1"],
        rostered=frozenset({"r1"}), players=mine, budget_left=None, projections_at=None,
    )  # fmt: skip
    defense = LivePlayer("BUF", "BUF", Position.DEF, "BUF", None, 7.0, 7.0)
    move = LiveMove(add=mine["fa"], drop=None, gain=1.0, bid=None, to_ir=mine["r1"])
    pool = SpotPool(1, False, (), (defense,), frozenset(), open_spots=1)
    advice = replace(advice, season=2026, moves=(move,), stream_pool=pool)
    out = asyncio.run(streamed(advice, Lines(DEFENSES, SUNDAY - timedelta(days=2))))  # type: ignore[arg-type]
    assert [s.needs_drop for s in out.streams] == [False]


def test_a_player_who_can_be_added_now_never_comes_back_with_a_locked_drop() -> None:
    mine = {
        "q1": (Position.QB, 20.0), "r1": (Position.RB, 14.0), "w1": (Position.WR, 12.0),
        "w3": (Position.WR, 9.0), "w2": (Position.WR, 3.0),
    }  # fmt: skip
    players = {pid: _man(pid, position, pts) for pid, (position, pts) in mine.items()}
    players["fa"] = _man("fa", Position.RB, 30)
    players["later"] = _man("later", Position.WR, 4)
    starters = {"q1": Slot.QB, "r1": Slot.RB, "w1": Slot.WR, "w3": Slot.FLEX}
    advice = advise(
        week=10, roster_positions=["QB", "RB", "WR", "FLEX", "BN"], roster=list(mine),
        rostered=frozenset(mine), players=players, budget_left=100, projections_at=None,
        started=frozenset({"w2"}), bench_locked=frozenset({"w2"}), locked=starters,
        addable={"fa": Add.NOW, "later": Add.CLAIM}, add_now_first=True,
    )  # fmt: skip
    assert "fa" not in [m.add.player_id for m in advice.moves]
