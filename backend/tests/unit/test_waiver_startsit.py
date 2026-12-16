"""Weekly start/sit advice: the best lineup, changes to the set one, close calls, the
API field, where the set lineup comes from, and the backtest against real lineups."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock import cli
from ontheclock.config import Settings
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.inseason.seasons import write_seasons
from ontheclock.main import create_app
from ontheclock.waivers.backtest import REAL, WaiverBacktestConfig
from ontheclock.waivers.espn import EspnWaiverSnapshot, espn_advice
from ontheclock.waivers.knowledge import Knowledge, News
from ontheclock.waivers.live import LivePlayer, advise
from ontheclock.waivers.replay import ReplayLeague, real_season
from ontheclock.waivers.service import _set_lineup
from ontheclock.waivers.startsit import (
    CLOSE_POINTS,
    CONFIDENT_GAIN,
    MAX_ROSTER,
    TIE_POINTS,
    start_sit,
)
from ontheclock.waivers.startsit_backtest import ADVICE, advised_season, run_startsit_backtest
from tests.waiver_helpers import make_season, make_stats

QB, RB, WR, TE, FLEX, SF = (
    RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.TE, RosterSlot.FLEX,
    RosterSlot.SUPER_FLEX,
)  # fmt: skip
SEATS = (QB, RB, WR, FLEX)
POS = {
    "qa": Position.QB, "qb": Position.QB,
    "ra": Position.RB, "rb": Position.RB, "rc": Position.RB,
    "wa": Position.WR, "wb": Position.WR, "te": Position.TE,
}  # fmt: skip
WORTH = {"qa": 20.0, "qb": 15.0, "ra": 14.0, "rb": 9.0, "rc": 8.5, "wa": 12.0, "wb": 4.0,
         "te": 7.0}  # fmt: skip


def test_the_best_lineup_fills_flex_from_any_position() -> None:
    plan = start_sit(SEATS, list(POS), POS, WORTH)
    assert plan.starters == ("qa", "ra", "wa", "rb")  # best first
    assert plan.total == pytest.approx(55.0)
    assert plan.set_lineup is None
    assert plan.set_total is None
    assert plan.start == plan.sit == ()
    assert plan.gain == 0.0
    assert not plan.confident


def test_superflex_takes_the_second_quarterback() -> None:
    plan = start_sit((QB, RB, SF), list(POS), POS, WORTH)
    assert set(plan.starters) == {"qa", "qb", "ra"}


def test_changes_against_the_set_lineup() -> None:
    plan = start_sit(SEATS, list(POS), POS, WORTH, ["qb", "ra", "wb", "te"])
    assert plan.set_total == pytest.approx(15 + 14 + 4 + 7)
    assert set(plan.start) == {"qa", "wa", "rb"}
    assert set(plan.sit) == {"qb", "wb", "te"}
    assert plan.start[0] == "qa"  # best first; sits worst first
    assert plan.sit[0] == "wb"
    assert plan.gain == pytest.approx(55 - 40)
    assert plan.confident


def test_a_set_lineup_as_good_is_kept_not_churned() -> None:
    worth = {**WORTH, "rc": 9.0}  # rb and rc tie for the flex
    plan = start_sit(SEATS, list(POS), POS, worth, ["qa", "ra", "wa", "rc"])
    assert set(plan.starters) == {"qa", "ra", "wa", "rc"}
    assert plan.start == plan.sit == ()
    near = {**WORTH, "rc": 9.0 - TIE_POINTS / 2}
    plan = start_sit(SEATS, list(POS), POS, near, ["qa", "ra", "wa", "rc"])
    assert plan.start == ()


def test_a_small_gain_is_shown_but_not_confident() -> None:
    plan = start_sit(SEATS, list(POS), POS, WORTH, ["qa", "ra", "wa", "rc"])
    assert plan.start == ("rb",)
    assert plan.sit == ("rc",)
    assert plan.gain == pytest.approx(0.5)
    assert plan.gain < CONFIDENT_GAIN
    assert not plan.confident


def test_keep_within_keeps_the_set_lineup_under_a_floor() -> None:
    held = ["qb", "ra", "wa", "rb"]
    assert start_sit(SEATS, list(POS), POS, WORTH, held, keep_within=5.0).start == ()
    assert start_sit(SEATS, list(POS), POS, WORTH, held, keep_within=6.0).start == ()
    assert start_sit(SEATS, list(POS), POS, WORTH, held, keep_within=4.9).start == ("qa",)


def test_empty_seats_and_players_off_the_roster_in_the_set_lineup() -> None:
    plan = start_sit(SEATS, list(POS), POS, WORTH, ["qa", "0", "gone", "wa"])
    assert plan.set_lineup == ("qa", "wa")
    assert set(plan.start) == {"ra", "rb"}
    assert plan.sit == ()
    assert plan.gain == pytest.approx(14 + 9)


def test_an_injured_or_bye_player_sits_and_questionable_counts_his_projection() -> None:
    # Out / bye: the live knowledge gives 0; a player of no known position can't start.
    worth = {**WORTH, "ra": 0.0, "wa": 0.0}
    positions = {p: v for p, v in POS.items() if p != "rc"}
    plan = start_sit(SEATS, list(POS), positions, worth, ["qa", "ra", "wa", "rb"])
    assert "ra" in plan.sit
    assert "wa" in plan.sit
    assert "rc" not in plan.starters
    assert set(plan.starters) == {"qa", "rb", "wb", "te"}
    players = {
        "q": LivePlayer("q", "Q", Position.QB, "KC", "Questionable", 18.0, 17.0),
        "o": LivePlayer("o", "O", Position.QB, "KC", "Out", 25.0, 20.0),
        "b": LivePlayer("b", "B", Position.QB, "KC", None, 5.0, 15.0),
    }
    advice = advise(
        week=5, roster_positions=["QB", "BN", "BN"], roster=["q", "o", "b"],
        rostered=frozenset(players), players=players, budget_left=None, projections_at=None,
        set_lineup=["o"],
    )  # fmt: skip
    assert advice.start_sit is not None
    assert advice.start_sit.starters == ("q",)
    assert advice.start_sit.sit == ("o",)
    assert advice.start_sit.start == ("q",)


def test_a_set_lineup_that_cant_be_seated_is_never_kept() -> None:
    # Two QBs set with one QB seat: not legal, so the best lineup is advised even on a tie.
    seats = (QB, RB)
    worth = {"qa": 10.0, "qb": 10.0, "ra": 0.0}
    plan = start_sit(seats, ["qa", "qb", "ra"], POS, worth, ["qa", "qb"])
    assert len(plan.starters) == 1


def test_close_calls_name_who_starts_instead_and_the_margin() -> None:
    plan = start_sit(SEATS, list(POS), POS, WORTH)
    calls = {c.player: c for c in plan.calls}
    assert plan.calls[0].player == "rb"  # closest first
    assert calls["rb"].instead == "rc"
    assert calls["rb"].margin == pytest.approx(0.5)
    assert calls["rb"].close
    assert CLOSE_POINTS > 0.5
    # Sitting ra moves rb to RB and rc into the flex.
    assert calls["ra"].margin == pytest.approx(14 - 8.5)
    assert calls["ra"].instead == "rc"
    assert calls["qa"].instead == "qb"
    assert calls["qa"].margin == pytest.approx(5.0)
    assert not calls["qa"].close


def test_a_starter_nobody_can_replace() -> None:
    plan = start_sit((QB,), ["qa", "ra"], POS, WORTH)
    assert plan.calls[0].instead is None
    assert plan.calls[0].margin == pytest.approx(20.0)


def test_the_roster_size_is_capped() -> None:
    many = [f"p{i}" for i in range(MAX_ROSTER + 1)]
    with pytest.raises(ValueError, match="at most"):
        start_sit(SEATS, many, {}, {})


# ------------------------------------------------------------------ data sources


def test_sleeper_starters_are_the_set_lineup_only_when_listed() -> None:
    assert _set_lineup({"starters": ["1", "0", 7]}) == ["1", "0", "7"]
    assert _set_lineup({"players": ["1"]}) is None
    assert _set_lineup({"starters": None}) is None


def _espn(starters: list[int] | None) -> EspnWaiverSnapshot:
    def player(pid: int, pos: int, week: float) -> dict[str, Any]:
        return {"id": pid, "fullName": f"P{pid}", "defaultPositionId": pos, "projected": week,
                "seasonProjected": week * 17}  # fmt: skip

    team: dict[str, Any] = {"id": 3, "players": [1, 2, 3], "reserve": []}
    if starters is not None:
        team["starters"] = starters
    return EspnWaiverSnapshot.model_validate(
        {"season": 2026, "period": 14, "teamId": 3, "lineupSlotCounts": {"0": 1, "2": 1, "20": 1},
         "teams": [team], "players": [player(1, 1, 20), player(2, 2, 14), player(3, 2, 9)]}
    )  # fmt: skip


def test_espn_starters_are_the_set_lineup() -> None:
    from datetime import UTC, datetime

    advice = espn_advice(_espn([1, 3]), datetime(2026, 12, 14, tzinfo=UTC))
    assert advice.start_sit is not None
    assert advice.start_sit.set_lineup == ("1", "3")
    assert advice.start_sit.start == ("2",)
    assert advice.start_sit.sit == ("3",)
    old = espn_advice(_espn(None), datetime(2026, 12, 14, tzinfo=UTC))
    assert old.start_sit is not None
    assert old.start_sit.set_lineup is None


def test_the_api_sends_the_start_sit_advice() -> None:
    body = _espn([1, 3]).model_dump(by_alias=True)
    with TestClient(
        create_app(Settings(environment="test", api_requests_per_minute=100_000))
    ) as api:
        answer = api.post("/api/v1/espn/leagues/123/waivers", json=body)
        assert answer.status_code == 200, answer.text
        plan = answer.json()["startSit"]
    assert plan["starters"] == ["1", "2"]
    assert plan["setLineup"] == ["1", "3"]
    assert plan["start"] == ["2"]
    assert plan["sit"] == ["3"]
    assert plan["gain"] == 5.0
    assert plan["confident"] is False
    assert plan["calls"][0] == {"playerId": "2", "margin": 5.0, "instead": "3", "close": False}


# ------------------------------------------------------------------- backtest


def test_the_backtest_keeps_the_real_lineup_unless_advice_is_confident() -> None:
    stats = make_stats()
    league = ReplayLeague.build(make_season(stats), stats)
    knowledge = Knowledge(stats, news=News.INACTIVES)
    real = real_season(league, 1)
    kept = advised_season(league, 1, knowledge, keep_within=1000.0)
    assert kept.points == real.points
    # The helpers' real lineup starts a bench RB at flex over the second WR: advice
    # trades it for the better player when it may.
    free = advised_season(league, 1, knowledge, keep_within=0.0)
    assert sum(free.points) >= sum(real.points)


def test_the_backtest_report_and_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    stats = make_stats(missing={w: {"w1", "w3"} for w in (1, 2, 3, 4)})
    seasons = [make_season(stats, league_hash=f"{i:016x}") for i in range(12)]
    report = run_startsit_backtest(seasons, lambda _: stats, WaiverBacktestConfig())
    assert report.leagues + report.skipped["sealed"] == 12
    assert report.results
    assert set(report.results[0].seasons) == {REAL, ADVICE}
    assert "startsit - real" in report.summary()

    from tests.unit.test_waiver_backtest import _stats_payloads

    write_seasons(tmp_path / "seasons", seasons[:6])
    projections = _stats_payloads(tmp_path / "weekly")
    out = tmp_path / "report.json"
    args = ["backtest", "waivers", "--seasons", str(tmp_path / "seasons"), "--season", "2025",
            "--weekly-stats", str(tmp_path / "weekly"), "--projections", str(projections),
            "--lineups", "--out", str(out)]  # fmt: skip
    assert cli.main(args) == 0
    assert "startsit - real" in capsys.readouterr().out
    assert json.loads(out.read_text())["seats"]


# ------------------------------------------------------------- boundaries (review)


def test_a_change_worth_exactly_the_floor_is_confident() -> None:
    worth = {"qa": 10.0 + CONFIDENT_GAIN, "qb": 10.0, "ra": 5.0, "wa": 5.0}
    plan = start_sit((QB, RB, WR), list(worth), POS, worth, ["qb", "ra", "wa"])
    assert plan.gain == pytest.approx(CONFIDENT_GAIN)
    assert plan.confident
    just_under = {**worth, "qa": 10.0 + CONFIDENT_GAIN - 0.01}
    assert not start_sit((QB, RB, WR), list(worth), POS, just_under, ["qb", "ra", "wa"]).confident


def test_a_margin_of_exactly_the_close_line_is_not_close() -> None:
    worth = {"qa": 10.0 + CLOSE_POINTS, "qb": 10.0}
    plan = start_sit((QB,), list(worth), POS, worth)
    assert plan.calls[0].margin == pytest.approx(CLOSE_POINTS)
    assert not plan.calls[0].close
    nearer = {"qa": 10.0 + CLOSE_POINTS - 0.01, "qb": 10.0}
    assert start_sit((QB,), list(nearer), POS, nearer).calls[0].close


def test_an_illegal_set_lineup_scoring_more_gains_nothing() -> None:
    # Two QBs set in one QB seat: they add up to more than any legal lineup.
    worth = {"qa": 20.0, "qb": 15.0, "ra": 1.0}
    plan = start_sit((QB, RB), list(worth), POS, worth, ["qa", "qb"])
    assert plan.set_total == pytest.approx(35.0)
    assert plan.total == pytest.approx(21.0)
    assert plan.gain == 0.0
    assert plan.start == ("ra",)
    assert plan.sit == ("qb",)


def test_a_repeated_id_in_the_set_lineup_counts_once() -> None:
    plan = start_sit(SEATS, list(POS), POS, WORTH, ["qa", "qa", "ra", "wa", "rb"])
    assert plan.set_lineup == ("qa", "ra", "wa", "rb")
    assert plan.set_total == pytest.approx(55.0)
    assert plan.start == ()


def test_a_negative_projection_counts_as_nothing_and_is_never_advised_in() -> None:
    worth = {"qa": 20.0, "dst": -2.0}
    positions = {"qa": Position.QB, "dst": Position.DEF}
    # Set: kept as is (no point telling anyone to empty a seat), totals count him as 0.
    plan = start_sit((QB, RosterSlot.DEF), list(worth), positions, worth, ["qa", "dst"])
    assert plan.starters == ("qa", "dst")
    assert plan.set_total == pytest.approx(20.0)
    assert plan.total == pytest.approx(20.0)
    assert plan.start == plan.sit == ()
    # Not set: the search never starts him.
    assert start_sit((QB, RosterSlot.DEF), list(worth), positions, worth).starters == ("qa",)


def test_margins_never_go_below_zero_when_a_near_tie_is_kept() -> None:
    # The set flex (rc) is 0.02 behind rb: kept, so sitting another starter can let
    # the search do better than the kept total; the margin is still at least 0.
    worth = {**WORTH, "rc": 9.0 - 0.02, "ra": 9.0}
    plan = start_sit(SEATS, list(POS), POS, worth, ["qa", "ra", "wa", "rc"])
    assert plan.start == ()
    calls = {c.player: c for c in plan.calls}
    assert calls["rc"].margin == 0.0
    assert all(c.margin >= 0.0 for c in plan.calls)
