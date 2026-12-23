"""ESPN waiver advice from the extension's snapshot, the store, and the routes."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.trades.espn import espn_trade_league
from ontheclock.waivers import elimination
from ontheclock.waivers.espn import (
    MAX_PER_SLOT,
    EspnWaiverSnapshot,
    espn_advice,
    live_player,
    roster_positions,
)
from ontheclock.waivers.espn_store import (
    KEEP_SECONDS,
    MAX_CALLERS,
    MAX_LEAGUES_PER_CALLER,
    EspnWaiverStore,
)
from ontheclock.waivers.live import MAX_SEATS

LEAGUE = "1234567"
AT = datetime(2026, 12, 15, 12, tzinfo=UTC)


def _player(pid: int, pos: int, week: float, season: float, **extra: Any) -> dict[str, Any]:
    base = {"id": pid, "fullName": f"Player {pid}", "defaultPositionId": pos, "proTeamId": 12,
            "injuryStatus": "ACTIVE", "projected": week, "seasonProjected": season}  # fmt: skip
    return base | extra


def _snapshot(**changes: Any) -> dict[str, Any]:
    """A 2-team league: QB, RB, WR, FLEX, 2 bench, 1 IR; team 3 is the person's."""
    players = [
        _player(1, 1, 20, 340), _player(2, 2, 14, 238), _player(3, 2, 3, 51),
        _player(4, 3, 12, 204), _player(5, 3, 2, 34),
        _player(6, 2, 0, 200, injuryStatus="INJURY_RESERVE"),  # on IR
        _player(7, 2, 1, 17, injuryStatus="OUT"),
        _player(10, 2, 15, 255),  # a free agent better than the bench
        _player(11, 2, 30, 510),  # on the other team
        _player(-16012, 16, 8, 136, proTeamId=0),  # a free defense
    ]  # fmt: skip
    base = {
        "season": 2026, "period": 14, "teamId": 3,
        "lineupSlotCounts": {"0": 1, "2": 1, "4": 1, "23": 1, "20": 2, "21": 1, "17": 0},
        "faabBudget": 100, "faabSpent": 30,
        "teams": [{"id": 3, "players": [1, 2, 3, 4, 5, 6, 7], "reserve": [6]},
                  {"id": 5, "players": [11]}],
        "players": players,
    }  # fmt: skip
    return base | changes


def test_slots_from_espn_lineup_counts() -> None:
    assert roster_positions({0: 1, 2: 2, 23: 1, 20: 3, 21: 1, 17: 0, 22: 4}) == [
        "QB", "RB", "RB", "BN", "BN", "BN", "IR", "FLEX",
    ]  # fmt: skip


def test_advice_from_a_snapshot() -> None:
    advice = espn_advice(EspnWaiverSnapshot.model_validate(_snapshot()), AT)
    assert advice.week == 14
    assert advice.budget_left == 70
    assert advice.projections_at == AT
    assert set(advice.starters) == {"1", "2", "4", "3"}
    ids = [p.player_id for p in advice.roster]
    assert "6" not in ids  # on IR: kept, but not in the lineup or offered as a drop
    first = advice.moves[0]
    assert first.add.player_id == "10"  # never the other team's player
    assert first.add.team == "KC"
    assert first.drop is not None
    assert first.drop.player_id in {"7", "5", "3"}
    assert first.drop.player_id != "6"
    out = next(p for p in advice.roster if p.player_id == "7")
    assert out.injury == "Out"
    no_faab = espn_advice(EspnWaiverSnapshot.model_validate(_snapshot(faabBudget=None)), AT)
    assert no_faab.budget_left is None
    assert all(m.bid is None for m in no_faab.moves)


def test_an_overspent_budget_has_nothing_left_to_bid() -> None:
    """ESPN can show more spent than the budget (a commissioner cut it mid-season):
    nothing is left, so no bid suggests money the team doesn't have."""
    snapshot = EspnWaiverSnapshot.model_validate(_snapshot(faabBudget=100, faabSpent=130))
    advice = espn_advice(snapshot, AT)
    assert advice.budget_left == 0
    assert advice.moves
    assert all(m.bid == 0 for m in advice.moves)


def test_a_counter_below_zero_adds_to_the_budget() -> None:
    """Budget received in a trade: ESPN's Budget column is the budget less the counter."""
    snapshot = EspnWaiverSnapshot.model_validate(_snapshot(faabBudget=100, faabSpent=-50))
    assert espn_advice(snapshot, AT).budget_left == 150


def test_a_player_without_a_name_is_shown_by_his_id() -> None:
    snap = EspnWaiverSnapshot.model_validate(_snapshot())
    nameless = snap.players[0].model_copy(update={"full_name": ""})
    assert live_player(nameless, snap.period).name == str(nameless.id)


def test_a_free_defense_is_named_by_its_team() -> None:
    snap = EspnWaiverSnapshot.model_validate(_snapshot())
    defense = live_player(next(p for p in snap.players if p.id == -16012), snap.period)
    assert defense.team == "KC"
    assert defense.per_game == pytest.approx(136 / 5)  # weeks 14 to 18 are left


def _per_game(period: int = 15, **fields: Any) -> float:
    raw = _player(1, 2, 14, 84, **fields)
    snap = EspnWaiverSnapshot.model_validate(_snapshot(players=[raw], period=period))
    return live_player(snap.players[0], snap.period).per_game


@pytest.mark.parametrize(("period", "weeks_left"), [(1, 18), (15, 4), (18, 1), (19, 1), (25, 1)])
def test_an_older_extensions_total_is_spread_over_the_weeks_left(
    period: int, weeks_left: int
) -> None:
    assert _per_game(period) == pytest.approx(84 / weeks_left)


def test_espns_average_per_game_is_used_when_sent() -> None:
    assert _per_game(seasonPerGame=21.16) == 21.16
    # On IR with a rest-of-season total: still worth his per-game value.
    assert _per_game(seasonPerGame=21.16, injuryStatus="INJURY_RESERVE") == 21.16


@pytest.mark.parametrize("average", [None, 0, -3])
def test_a_useless_average_falls_back_to_the_total(average: float | None) -> None:
    assert _per_game(seasonPerGame=average) == pytest.approx(84 / 4)


@pytest.mark.parametrize("average", [float("nan"), float("inf")])
def test_a_non_finite_average_falls_back_and_is_never_accepted(average: float) -> None:
    snap = EspnWaiverSnapshot.model_validate(_snapshot(players=[_player(1, 2, 14, 85)]))
    player = snap.players[0].model_copy(update={"season_per_game": average})
    assert live_player(player, 14).per_game == pytest.approx(85 / 5)
    with pytest.raises(ValidationError):
        _per_game(seasonPerGame=average)


def test_an_average_below_the_total_over_the_weeks_left_gives_way_to_it() -> None:
    # A team defense: ESPN's average is its total over 17 games, with 4 weeks left.
    assert _per_game(seasonPerGame=84 / 17) == pytest.approx(84 / 4)


def test_an_older_extension_reaches_advice_and_trades_at_the_snapshots_week() -> None:
    """Player 7's total (17) is spread over the 4 weeks left at period 15, in the waiver
    advice and in the trade analyzer alike."""
    snapshot = EspnWaiverSnapshot.model_validate(_snapshot(period=15))
    advised = next(p for p in espn_advice(snapshot, AT).roster if p.player_id == "7")
    assert advised.per_game == pytest.approx(17 / 4)
    assert espn_trade_league(snapshot, AT).players["7"].per_game == pytest.approx(17 / 4)


def test_the_average_reaches_alerts_and_trades() -> None:
    """Later weeks count at ESPN's average: in the news alerts' points at stake and in
    the trade analyzer's player values."""

    def both(average: float) -> tuple[float, float]:
        raw = _snapshot()
        for player in raw["players"]:
            player["seasonPerGame"] = average if player["id"] == 7 else 10
        snapshot = EspnWaiverSnapshot.model_validate(raw)
        alerts = espn_advice(snapshot, AT).alerts
        stake = next(a.points_at_stake for a in alerts if a.player.player_id == "7")
        league = espn_trade_league(snapshot, AT)
        return stake, league.players["7"].per_game

    low, high = both(5.0), both(40.0)  # above 17 points over 5 weeks left
    assert low[1] == 5.0
    assert high[1] == 40.0
    assert high[0] > low[0]


@pytest.mark.parametrize(
    "change",
    [
        {"teamId": 99},  # not one of the teams
        {"period": 0},
        {"players": [_player(1, 1, float("nan"), 0)]},
        {"teams": []},
        {"lineupSlotCounts": {"0": 99}},
        {"lineupSlotCounts": {"0": MAX_PER_SLOT + 1}},  # too many of one starting slot
        # 4 starting slots of 10 is the most; one seat more is refused
        {"lineupSlotCounts": {"0": 10, "2": 10, "4": 10, "6": 10, "23": 1}},
    ],
)
def test_bad_snapshots_are_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError):  # noqa: PT011
        EspnWaiverSnapshot.model_validate(_snapshot(**change))


def test_fields_a_newer_extension_adds_are_dropped_not_refused_or_kept() -> None:
    # The extension and the server update apart: a field this server doesn't know (here
    # an account id the extension should have stripped) is read past and thrown away,
    # so nothing of it is kept, and the snapshot still gives advice.
    raw = _snapshot(ownerId="{GUID}")
    raw["teams"][0]["logo"] = "https://example.invalid/logo.png"
    raw["players"][0]["ownership"] = {"percentOwned": 50}
    snap = EspnWaiverSnapshot.model_validate(raw)
    assert snap == EspnWaiverSnapshot.model_validate(_snapshot())
    assert "GUID" not in snap.model_dump_json()
    assert espn_advice(snap, AT) is not None


def test_the_store_keeps_ten_leagues_a_week_per_caller() -> None:
    now = [0.0]
    store = EspnWaiverStore(lambda: now[0])
    advice = espn_advice(EspnWaiverSnapshot.model_validate(_snapshot()), AT)
    for i in range(MAX_LEAGUES_PER_CALLER + 1):
        store.put("a", str(i), 2026, advice, AT)
    kept = store.leagues("a")
    assert len(kept) == MAX_LEAGUES_PER_CALLER
    assert kept[0].league_id == str(MAX_LEAGUES_PER_CALLER)  # most recent first
    assert store.get("a", "0") is None  # the oldest went
    assert store.get("b", "1") is None  # never another caller's
    now[0] = KEEP_SECONDS - 1
    assert store.get("a", "1") is not None
    now[0] = KEEP_SECONDS
    assert store.get("a", "1") is None
    assert store.leagues("a") == []


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def test_the_routes_answer_and_keep_the_advice() -> None:
    route = f"/api/v1/espn/leagues/{LEAGUE}/waivers"
    with _api() as api:
        assert api.get(route).status_code == 404
        sent = api.post(route, content=json.dumps(_snapshot()))
        assert sent.status_code == 200, sent.text
        assert sent.json()["moves"][0]["add"]["playerId"] == "10"
        assert sent.json()["trending"] == []
        kept = api.get(route)
        assert kept.status_code == 200
        assert kept.json() == sent.json()
        leagues = api.get("/api/v1/espn/leagues").json()
        assert [(k["leagueId"], k["season"]) for k in leagues] == [(LEAGUE, 2026)]
        bad = api.post(route, content=json.dumps(_snapshot(teamId=99)))
        assert bad.status_code == 422
        assert "Player" not in bad.text  # never echoes the league's values
        big = api.post(route, content=b"x" * 1_000_001)
        assert big.status_code == 413
        assert api.post("/api/v1/espn/leagues/abc/waivers", content=b"{}").status_code == 422


def test_bench_and_ir_are_not_starting_seats() -> None:
    """The caps count starters only: a deep bench and IR are fine, and the most seats
    allowed is exactly MAX_SEATS."""
    counts = {"0": 10, "2": 10, "4": 10, "6": 10, "20": 20, "21": 20, "18": 20}
    assert sum(v for k, v in counts.items() if k in {"0", "2", "4", "6"}) == MAX_SEATS
    EspnWaiverSnapshot.model_validate(_snapshot(lineupSlotCounts=counts))


@pytest.mark.parametrize(
    "counts",
    [{}, {"20": 7}, {"20": 7, "21": 2}, {"22": 1, "24": 3}, {"0": 0, "20": 5}, {"99": 4}],
    ids=["none", "bench-only", "bench-and-ir", "unused-slots", "zero-qbs", "unknown-slot"],
)
def test_a_lineup_with_no_starting_seat_is_refused_not_a_server_error(
    counts: dict[str, int],
) -> None:
    """A league read before its settings loaded has no starting seat: the engine can't
    seat a team, so it is a 422 (it used to raise in the engine: a 500)."""
    with pytest.raises(ValidationError, match="starting seats"):
        EspnWaiverSnapshot.model_validate(_snapshot(lineupSlotCounts=counts))
    with _api() as api:
        sent = api.post(
            f"/api/v1/espn/leagues/{LEAGUE}/waivers",
            content=json.dumps(_snapshot(lineupSlotCounts=counts)),
        )
    assert sent.status_code == 422, sent.text


def test_one_starting_seat_is_enough() -> None:
    snapshot = EspnWaiverSnapshot.model_validate(_snapshot(lineupSlotCounts={"0": 1, "20": 6}))
    assert espn_advice(snapshot, AT).starters


def test_the_store_drops_the_least_recently_sending_caller() -> None:
    store = EspnWaiverStore(lambda: 0.0)
    advice = espn_advice(EspnWaiverSnapshot.model_validate(_snapshot()), AT)
    for i in range(MAX_CALLERS):
        store.put(f"c{i}", LEAGUE, 2026, advice, AT)
    store.put("c0", LEAGUE, 2026, advice, AT)  # c0 sends again: now the most recent
    store.put("new", LEAGUE, 2026, advice, AT)  # one caller too many
    assert store.get("c1", LEAGUE) is None  # the least recent went
    assert store.get("c0", LEAGUE) is not None
    assert store.get("new", LEAGUE) is not None
    assert all(store.get(f"c{i}", LEAGUE) is not None for i in range(2, MAX_CALLERS))


def test_each_account_sees_only_its_own_leagues(tmp_path: Any) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as accounts:
        keys = [accounts.create(name)[1] for name in ("one", "two")]
    one, two = ({"Authorization": f"Bearer {key}"} for key in keys)
    route = f"/api/v1/espn/leagues/{LEAGUE}/waivers"
    settings = Settings(environment="test", api_requests_per_minute=100_000, accounts_db=path)
    with TestClient(create_app(settings)) as api:
        assert api.post(route, content=json.dumps(_snapshot()), headers=one).status_code == 200
        assert api.get(route, headers=one).status_code == 200
        assert [k["leagueId"] for k in api.get("/api/v1/espn/leagues", headers=one).json()] == [
            LEAGUE
        ]
        assert api.get(route, headers=two).status_code == 404
        assert api.get("/api/v1/espn/leagues", headers=two).json() == []


def test_a_league_id_is_one_to_twelve_digits() -> None:
    snapshot = json.dumps(_snapshot())
    with _api() as api:
        assert api.post("/api/v1/espn/leagues/1/waivers", content=snapshot).status_code == 200
        twelve = "9" * 12
        assert (
            api.post(f"/api/v1/espn/leagues/{twelve}/waivers", content=snapshot).status_code == 200
        )
        for bad in ("9" * 13, "-1", "1.5"):
            assert (
                api.post(f"/api/v1/espn/leagues/{bad}/waivers", content=snapshot).status_code == 422
            )
            assert api.get(f"/api/v1/espn/leagues/{bad}/waivers").status_code == 422


def test_the_advice_is_worked_out_off_the_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[bool] = []
    real = elimination.league_advice

    def spy(*args: Any, **kwargs: Any) -> Any:
        try:
            asyncio.get_running_loop()
            seen.append(True)  # on the event loop
        except RuntimeError:
            seen.append(False)
        return real(*args, **kwargs)

    monkeypatch.setattr("ontheclock.api.waivers.league_advice", spy)
    with _api() as api:
        route = f"/api/v1/espn/leagues/{LEAGUE}/waivers"
        assert api.post(route, content=json.dumps(_snapshot())).status_code == 200
    assert seen == [False]  # in a worker thread, not holding up other requests


def test_the_regular_season_length_sets_the_alert_weeks() -> None:
    # Period 14; player 7 is Out on the bench of the person's team.
    def weeks(**changes: Any) -> set[int]:
        advice = espn_advice(EspnWaiverSnapshot.model_validate(_snapshot(**changes)), AT)
        assert advice.alerts, "the Out player gives an alert"
        return {a.weeks for a in advice.alerts}

    assert weeks() == {1}  # not sent: ESPN's default 14-week regular season, week 14
    assert weeks(regularWeeks=17) == {4}
    assert weeks(regularWeeks=13) == {1}  # the playoffs: this week alone
    with pytest.raises(ValidationError):
        EspnWaiverSnapshot.model_validate(_snapshot(regularWeeks=19))


def test_a_1000_dollar_espn_league_bids_on_its_own_scale() -> None:
    snapshot = EspnWaiverSnapshot.model_validate(_snapshot(faabBudget=1000, faabSpent=300))
    advice = espn_advice(snapshot, AT)
    assert advice.budget_left == 700
    first = advice.moves[0]
    assert first.bid == min(round(first.gain * 10), 350)
    assert first.bid > 100
