"""A Sleeper team holding more players than the league has spots (issue #1634)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.config import Settings
from ontheclock.dynasty.trade_value import Chart, ChartPlayer, TradeFormat, load_chart_file
from ontheclock.lineups.sleeper import LineupService
from ontheclock.main import create_app
from ontheclock.waivers.roster_size import extra_players
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import LEAGUE, ME, ROUTE, _league_with, league

__all__ = ["league"]  # the Sleeper fixture, used by name

LINEUP = f"/api/v1/sleeper/leagues/{LEAGUE}/lineup"
FIVE = ["QB", "RB", "WR", "FLEX", "BN"]


def _row(pid: str, pos: str, pts: float, years: int = 5, status: str | None = None) -> Any:
    return {"player_id": pid, "season": "2026", "stats": {"pts_std": pts},
            "player": {"first_name": "P", "last_name": pid, "position": pos, "team": "KC",
                       "injury_status": status, "years_exp": years}}  # fmt: skip


ROWS = [
    _row("q1", "QB", 20), _row("r1", "RB", 14), _row("r2", "RB", 2, status="IR"),
    _row("w1", "WR", 12), _row("w2", "WR", 3), _row("b1", "RB", 1), _row("b2", "WR", 0.5),
    _row("kid", "WR", 0.2, years=0), _row("old", "WR", 9), _row("fa", "RB", 15),
    _row("k1", "K", 9), _row("k2", "K", 7), _row("d1", "DEF", 8), _row("d2", "DEF", 6),
    _row("lb", "LB", 5),
]  # fmt: skip

FULL = ["q1", "r1", "r2", "w1", "w2"]


def _serve(league: FakeSleeperAPI, players: list[str], settings: Any = None, **mine: Any) -> None:
    _league_with(
        league,
        status="in_season",
        settings={"waiver_type": 2, "waiver_budget": 100, **(settings or {})},
    )
    path = next(k for k in league.responses if k.endswith("/rosters"))
    league.responses[path][0] = {
        "roster_id": 1, "owner_id": ME, "players": players, "settings": {}, **mine
    }  # fmt: skip
    league.responses[f"/league/{LEAGUE}/users"] = []
    league.responses[f"/league/{LEAGUE}/matchups/15"] = []
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        league.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=ROWS)
        )


def _api(*, shared: bool = False) -> TestClient:
    settings = Settings(
        environment="test", api_requests_per_minute=100_000, advice_projections="sleeper",
        sleeper_share_reads=shared,
    )  # fmt: skip
    return TestClient(create_app(settings))


def _get(route: str) -> dict[str, Any]:
    with _api() as api:
        answer = api.get(route, params={"user": "me_user"})
        assert answer.status_code == 200, answer.text
        body: dict[str, Any] = answer.json()
        return body


def _names(rows: list[dict[str, Any]]) -> list[str]:
    return [r["playerId"] for r in rows]


@pytest.mark.parametrize("route", [ROUTE, LINEUP], ids=["waivers", "lineup"])
@pytest.mark.parametrize("players", [FULL, FULL[:-1]], ids=["full", "one-short"])
def test_a_team_within_the_limit_is_told_nothing(
    league: FakeSleeperAPI, route: str, players: list[str]
) -> None:
    _serve(league, players)
    assert "overRoster" not in _get(route)


@pytest.mark.parametrize("route", [ROUTE, LINEUP], ids=["waivers", "lineup"])
def test_one_too_many_names_the_drop(league: FakeSleeperAPI, route: str) -> None:
    _serve(league, [*FULL, "b2"])
    over = _get(route)["overRoster"]
    assert (over["count"], _names(over["drop"]), over["pickupsOnly"]) == (1, ["r2"], False)


def test_three_too_many_names_three_in_order(league: FakeSleeperAPI) -> None:
    _serve(league, [*FULL, "b1", "b2", "kid"])
    over = _get(ROUTE)["overRoster"]
    assert over["count"] == 3
    assert len(set(_names(over["drop"]))) == 3
    assert set(_names(over["drop"])) <= {"b1", "b2", "kid", "r2", "w2"}


def test_players_in_reserve_or_on_the_taxi_squad_do_not_count(league: FakeSleeperAPI) -> None:
    _serve(league, [*FULL, "b1", "b2"], reserve=["r2"], taxi=["b2"])
    assert "overRoster" not in _get(ROUTE)


@pytest.mark.parametrize(
    ("taxi_slots", "season_type", "offered"),
    [(1, "pre", ["kid"]), (0, "pre", []), (1, "regular", [])],
    ids=["room", "none", "season-on"],
)
def test_a_rookie_may_move_to_the_taxi_squad_only_before_week_1(
    league: FakeSleeperAPI, taxi_slots: int, season_type: str, offered: list[str]
) -> None:
    # The league's own deadline isn't documented, so none is offered once games count.
    _serve(league, [*FULL, "kid"], {"taxi_slots": taxi_slots, "taxi_deadline": 4})
    if season_type == "pre":
        state = league.responses["/state/nfl"]
        opener = (datetime.now(UTC) + timedelta(days=3)).date().isoformat()
        league.responses["/state/nfl"] = {
            **state, "season_type": "pre", "week": 1, "season_start_date": opener
        }  # fmt: skip
    over = _get(ROUTE)["overRoster"]
    assert _names(over["taxi"]) == offered


def test_an_injured_player_may_move_to_a_free_reserve_spot(league: FakeSleeperAPI) -> None:
    _serve(league, [*FULL, "b2"], {"reserve_slots": 1, "reserve_allow_out": 1})
    assert _names(_get(ROUTE)["overRoster"]["ir"]) == ["r2"]


def test_nothing_is_said_before_the_league_has_drafted() -> None:
    drafted = {"status": "pre_draft", "roster_positions": ["QB"]}
    assert extra_players(drafted, {"players": ["a", "b"]}) == 0
    assert extra_players({"status": "in_season"}, {"players": ["a", "b"]}) == 0
    assert extra_players({"roster_positions": ["QB", "IR"]}, {"players": None}) == 0


def test_best_ball_speaks_only_of_pickups(league: FakeSleeperAPI) -> None:
    _serve(league, [*FULL, "b2"], {"best_ball": 1})
    assert _get(LINEUP)["overRoster"]["pickupsOnly"] is True


def _chart(monkeypatch: pytest.MonkeyPatch, order: list[str]) -> None:
    """Trade values, best first."""
    curves = load_chart_file().formats[TradeFormat.ONE_QB]
    players = tuple(
        ChartPlayer(pid, pid, "WR", "KC", place, 1000.0 - place)
        for place, pid in enumerate(order, 1)
    )

    async def read(fmt: TradeFormat) -> Chart:
        return Chart(format=fmt, players=players, curves=curves)

    monkeypatch.setattr("ontheclock.api.waivers._dynasty_chart", lambda app: read)


# Two teams with four starting spots: the chart's first eight are kept.
KEPT = ["q1", "r1", "r2", "w1", "w2", "b1", "b2", "fa"]


@pytest.mark.parametrize("route", [ROUTE, LINEUP], ids=["waivers", "lineup"])
def test_a_dynasty_league_drops_by_trade_value_not_this_seasons_points(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch, route: str
) -> None:
    # The kid scores least this season but is worth more than the veteran "old".
    _chart(monkeypatch, [*KEPT, "kid", "old"])
    _serve(league, [*FULL, "kid", "old"], {"type": 2})
    over = _get(route)["overRoster"]
    assert over["count"] == 2
    assert _names(over["drop"]) == ["old", "kid"]


@pytest.mark.parametrize(
    ("spots", "extra", "named"),
    [
        (["K"], ["k1"], ["kid"]),
        (["DEF"], ["d1"], ["kid"]),
        (["K"], ["k1", "k2"], ["k2", "kid"]),
        (["DEF"], ["d1", "d2"], ["d2", "kid"]),
        ([], ["k1"], ["k1", "kid"]),
        (["LB"], ["lb"], ["kid"]),
    ],
    ids=["kicker", "defense", "second-kicker", "second-defense", "no-spot", "defender"],
)
def test_a_dynasty_league_never_names_a_kicker_or_defense_it_needs(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch,
    spots: list[str], extra: list[str], named: list[str],
) -> None:  # fmt: skip
    # None of these are in the trade values. With a fifth starting spot ten are kept.
    _chart(monkeypatch, [*KEPT, "x1", "x2", "kid"])
    _serve(league, [*FULL, "kid", *extra], {"type": 2})
    league.responses[f"/league/{LEAGUE}"]["roster_positions"] = [*FIVE, *spots]
    assert _names(_get(ROUTE)["overRoster"]["drop"]) == named


def test_a_keeper_league_never_names_a_kept_player(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    _chart(monkeypatch, ["r2", "kid", "q1", "r1", "w1", "b2", "w2"])
    _serve(league, [*FULL, "b2"], {"type": 1, "max_keepers": 1})
    assert _names(_get(ROUTE)["overRoster"]["drop"]) != ["r2"]  # the helper's first pick


@pytest.mark.parametrize("kind", [1, 2], ids=["keeper", "dynasty"])
def test_without_trade_values_nobody_is_named(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch, kind: int
) -> None:
    async def read(fmt: TradeFormat) -> None:
        return None

    monkeypatch.setattr("ontheclock.api.waivers._dynasty_chart", lambda app: read)
    _serve(league, [*FULL, "b2"], {"type": kind})
    over = _get(LINEUP)["overRoster"]
    assert (over["count"], over["drop"]) == (1, [])


def test_the_pages_still_come_when_who_to_drop_cannot_be_worked_out(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("no")

    monkeypatch.setattr("ontheclock.waivers.service.WaiverService.advice_inputs", broken)
    _serve(league, [*FULL, "b2"])
    over = _get(LINEUP)["overRoster"]
    assert (over["count"], over["drop"]) == (1, [])


@pytest.mark.parametrize("route", [ROUTE, LINEUP], ids=["waivers", "lineup"])
def test_the_pages_still_come_when_naming_someone_fails(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch, route: str
) -> None:
    def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("no")

    monkeypatch.setattr("ontheclock.waivers.service.over_roster", broken)
    _serve(league, [*FULL, "b2"])
    over = _get(route)["overRoster"]
    assert (over["count"], over["drop"]) == (1, [])


def _never(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The waiver read never answers; how often it was asked."""
    asked: list[int] = []

    async def stuck(*args: Any, **kwargs: Any) -> None:
        asked.append(1)
        await asyncio.Event().wait()

    monkeypatch.setattr("ontheclock.waivers.service.WaiverService.advice_inputs", stuck)
    return asked


def test_the_lineup_page_does_not_wait_long_for_whom_to_drop(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = _never(monkeypatch)
    monkeypatch.setattr("ontheclock.waivers.service.OVER_SECONDS", 0.05)
    _serve(league, [*FULL, "b2"])
    over = _get(LINEUP)["overRoster"]
    assert (over["count"], over["drop"], asked) == (1, [], [1])


def test_the_kickoff_alert_asks_only_how_many(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    _serve(league, [*FULL, "b2"])
    with _api() as api:
        api.get(ROUTE, params={"user": "nobody"})  # makes the service
        asked = _never(monkeypatch)
        service = LineupService(api.app.state.waivers)  # type: ignore[attr-defined]
        week = asyncio.run(asyncio.wait_for(service.week(LEAGUE, "me_user", drops=False), 20))
    assert week.over is not None
    assert (week.over.count, list(week.over.drop), asked) == (1, [], [])


def test_an_over_team_costs_no_second_read_of_the_league(league: FakeSleeperAPI) -> None:
    _serve(league, [*FULL, "b2"])
    with _api(shared=True) as api:
        assert api.get(LINEUP, params={"user": "me_user"}).status_code == 200
    paths = [str(c).split("?")[0] for c in league.calls]
    for part in ("", "/rosters"):
        assert sum(p.endswith(f"/league/{LEAGUE}{part}") for p in paths) == 1, paths
