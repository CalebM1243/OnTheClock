"""The dynasty trade value chart: fitting its curves, valuing players and picks,
checking trades, and the two routes."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ontheclock import cli
from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.api import dynasty as dynasty_api
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.dynasty.aging import PlayerSeason
from ontheclock.dynasty.trade_fit import (
    FAST_DECAYS,
    HORIZON,
    SLOW_DECAYS,
    STARTERS,
    Followed,
    ScoredTrade,
    bars,
    decay_pairs,
    fair_tests,
    fair_training,
    fit_picks,
    fit_players,
    follow,
    held_out_players,
    horizon_value,
    package_check,
    picks_left_out,
    score_trade,
)
from ontheclock.dynasty.trade_value import (
    CHART_FILE,
    EVEN_LEAD,
    MAX_SIDE_ITEMS,
    Chart,
    ChartFile,
    ChartPlayer,
    FormatCurves,
    MarginRow,
    PickAsset,
    PickCurve,
    PlayerCurve,
    TradeFormat,
    build_chart,
    check_trade,
    load_chart_file,
    right_share,
)
from ontheclock.main import create_app
from ontheclock.prediction.adp import AdpEntry, AdpTable
from ontheclock.sessions.advice import current_draft_season
from tests.conftest import FakeSleeperAPI

CURVES = FormatCurves(
    players=PlayerCurve(scale=300.0, decay=50.0),
    picks=PickCurve(fast_scale=200.0, fast_decay=3.0, slow_scale=50.0, slow_decay=30.0),
    margins=(
        MarginRow(lead=0.0, trades=100, right=0.75),
        MarginRow(lead=0.1, trades=90, right=0.77),
        MarginRow(lead=0.25, trades=80, right=0.8),
        MarginRow(lead=0.5, trades=50, right=0.85),
    ),
)
POSITIONS = ("QB", "RB", "WR", "TE")


def _row(pid: str, position: str, one_qb: float, sf: float | None = None) -> dict[str, Any]:
    return {
        "player_id": pid,
        "stats": {"pts_std": 1, "adp_dynasty_ppr": one_qb, "adp_dynasty_2qb": sf or one_qb},
        "player": {"first_name": "P", "last_name": pid, "position": position, "team": "KC"},
    }


def _rows(count: int = 80) -> list[dict[str, Any]]:
    rows = [_row(f"p{i}", POSITIONS[i % 4], float(i + 1), float(count - i)) for i in range(count)]
    rows.append(_row("kicker", "K", 0.5))  # placed first, but not a QB/RB/WR/TE
    rows.append(_row("nobody", "WR", 999.0))  # not on the list
    return rows


# ---------------------------------------------------------------------------- curves


def test_curves_fall_with_place_and_never_go_below_zero() -> None:
    assert CURVES.players.at(1) > CURVES.players.at(2) > CURVES.players.at(200) > 0
    assert CURVES.players.at(0) == CURVES.players.at(1)  # no place before the first
    assert CURVES.picks.at(1) > CURVES.picks.at(12) > CURVES.picks.at(48) > 0


def test_the_checked_in_chart_file_loads_and_is_sane() -> None:
    chart = load_chart_file(CHART_FILE)
    assert chart.horizon == 3
    assert set(chart.formats) == set(TradeFormat)
    for curves in chart.formats.values():
        # The first player is worth a few hundred points over three seasons; the 150th
        # next to nothing; picks fall the same way.
        assert 150 < curves.players.at(1) < 600
        assert curves.players.at(150) < 0.1 * curves.players.at(1)
        assert curves.picks.at(1) > curves.picks.at(13) > curves.picks.at(48)
        rights = [m.right for m in curves.margins]
        assert rights == sorted(rights)  # bigger leads hold up more often
        assert all(0.5 < r < 1 for r in rights)


# ---------------------------------------------------------------------------- fitting


def _season(points: dict[str, tuple[str, float]]) -> dict[str, PlayerSeason]:
    return {pid: PlayerSeason(position=pos, points=pts) for pid, (pos, pts) in points.items()}


def _league(year_points: dict[str, float]) -> dict[str, PlayerSeason]:
    """Enough players of each position for every bar, plus ``year_points``' players
    (all RBs)."""
    base = {f"{pos}{i}": (pos, 100.0) for pos in POSITIONS for i in range(40)}
    base |= {pid: ("RB", pts) for pid, pts in year_points.items()}
    return _season(base)


def test_bars_are_the_last_starters_points() -> None:
    season = _season({f"Q{i}": ("QB", 400.0 - i) for i in range(30)})
    assert bars(season, superflex=False)["QB"] == 400.0 - (STARTERS[False]["QB"] - 1)
    assert bars(season, superflex=True)["QB"] == 400.0 - (STARTERS[True]["QB"] - 1)
    assert bars(season, superflex=False)["TE"] == 0.0  # no tight ends at all


def test_horizon_value_counts_only_points_above_the_bar_and_needs_every_season() -> None:
    seasons = {2022: _league({"x": 250.0}), 2023: _league({"x": 50.0}), 2024: _league({})}
    season_bars = {s: bars(seasons[s], superflex=False) for s in seasons}
    # 150 above in 2022, below the bar in 2023 (counts 0), gone in 2024 (0).
    assert horizon_value("x", "RB", 2022, seasons, season_bars) == pytest.approx(150.0)
    assert horizon_value("x", "RB", 2023, seasons, season_bars) is None


def _table(ids: list[tuple[str, str]], key: str = "2022/ppr") -> AdpTable:
    entries = tuple(
        AdpEntry(player_id=pid, position=Position(pos), adp=float(i + 1), sd=1.0, drafted_share=1.0)
        for i, (pid, pos) in enumerate(ids)
    )
    return AdpTable(key=key, drafts=100, entries=entries)


def test_follow_places_only_skill_players_and_waits_for_the_horizon() -> None:
    seasons = {y: _league({"a": 300.0, "b": 200.0}) for y in (2022, 2023, 2024)}
    table = _table([("k", "K"), ("a", "RB"), ("b", "RB")])
    rows = follow(table, 2022, seasons, superflex=False, places=10)
    assert [(r.place, r.player_id) for r in rows] == [(1, "a"), (2, "b")]
    assert rows[0].value == pytest.approx(3 * 200.0)
    assert follow(table, 2023, seasons, superflex=False, places=10) == []


def _followed(scale: float, decay: float, season: int = 2022, n: int = 150) -> list[Followed]:
    return [
        Followed(p, f"s{season}p{p}", POSITIONS[p % 4], season, scale * math.exp(-p / decay))
        for p in range(1, n + 1)
    ]


def test_fit_players_recovers_a_known_curve() -> None:
    curve = fit_players(_followed(300.0, 40.0))
    assert curve.decay == pytest.approx(40.0)
    assert curve.scale == pytest.approx(300.0, rel=1e-3)
    with pytest.raises(ValueError, match="too few"):
        fit_players(_followed(300.0, 40.0, n=5))


def test_fit_picks_recovers_a_known_two_decay_curve() -> None:
    truth = PickCurve(fast_scale=250.0, fast_decay=2.5, slow_scale=60.0, slow_decay=30.0)
    rows = [Followed(p, f"r{p}", "WR", 2022, truth.at(p)) for p in range(1, 49)]
    curve = fit_picks(rows)
    for place in (1, 3, 12, 30, 48):
        assert curve.at(place) == pytest.approx(truth.at(place), abs=1.0)


def test_held_out_checks_fit_only_on_drafts_whose_horizon_ended_before() -> None:
    by_season = {y: _followed(300.0, 40.0, season=y) for y in (2019, 2020, 2021, 2022, 2023)}
    held = held_out_players(by_season, 2023)
    assert held.players == 150
    assert held.curve_error < 1.0 < held.flat_error
    with pytest.raises(ValueError, match="no draft whose horizon ended"):
        held_out_players(by_season, 2021)


def test_fair_training_never_takes_a_draft_whose_seasons_reach_the_test() -> None:
    by_season = {y: _followed(300.0, 40.0, season=y) for y in range(2018, 2025)}
    for test in range(2018, 2025):
        used = {r.season for r in fair_training(by_season, test)}
        assert all(s + HORIZON <= test for s in used)
        assert used == {s for s in by_season if s + HORIZON <= test}
    assert fair_tests([2021, 2022, 2023, 2024]) == [2024]
    assert fair_tests([2022, 2023, 2024]) == []


def test_a_leaky_season_would_change_the_check() -> None:
    """Seasons the test scores, put into the draft just before it, must not move the
    held-out result: that draft is left out of the fit."""
    clean = {y: _followed(300.0, 40.0, season=y) for y in (2019, 2020, 2022, 2023)}
    leaky = dict(clean)
    leaky[2022] = _followed(900.0, 10.0, season=2022)  # wildly different, overlaps 2023
    assert held_out_players(clean, 2023) == held_out_players(leaky, 2023)
    assert package_check(clean, 2023, trades=500) == package_check(leaky, 2023, trades=500)


def test_package_check_counts_and_is_repeatable() -> None:
    by_season = {y: _followed(300.0, 40.0, season=y) for y in (2019, 2020, 2023)}
    first = package_check(by_season, 2023, trades=2_000)
    assert first == package_check(by_season, 2023, trades=2_000)  # seeded
    assert first.trades > 1_500
    # The true values are the curve itself: every trade it favors really went that way.
    assert sum(n for _, n, _ in first.margins) == first.trades
    assert all(ok == n for _, n, ok in first.margins)
    assert first.chart_right == first.disagreements


def test_picks_left_out_reports_one_row_per_class() -> None:
    truth = PickCurve(fast_scale=200.0, fast_decay=3.0, slow_scale=50.0, slow_decay=30.0)
    by_class = {
        y: [Followed(p, f"{y}r{p}", "WR", y, truth.at(p)) for p in range(1, 49)]
        for y in (2021, 2022, 2023)
    }
    checks = picks_left_out(by_class)
    assert [c.season for c in checks] == [2021, 2022, 2023]
    for check in checks:
        assert len(check.predicted) == len(check.real) == 4
        assert check.predicted == pytest.approx(check.real, abs=1.0)


# -------------------------------------------------------------------- chart and check


def _chart(fmt: TradeFormat = TradeFormat.ONE_QB, count: int = 80):  # type: ignore[no-untyped-def]
    return build_chart(STAT_ROWS.validate_python(_rows(count)), fmt, CURVES)


def test_build_chart_places_listed_skill_players_in_list_order() -> None:
    chart = _chart()
    assert [p.player_id for p in chart.players[:3]] == ["p0", "p1", "p2"]
    assert chart.player("kicker") is None
    assert chart.player("nobody") is None
    assert chart.players[0].place == 1
    assert chart.players[0].name == "P p0"
    assert chart.players[0].value == round(CURVES.players.at(1), 1)
    # Superflex reads its own list (reversed here).
    assert _chart(TradeFormat.SUPERFLEX).players[0].player_id == "p79"


def test_pick_values_by_slot_and_round_average() -> None:
    chart = _chart()
    assert chart.pick_value(1, 1) == pytest.approx(CURVES.picks.at(1))
    assert chart.pick_value(2, 1) == pytest.approx(CURVES.picks.at(13))
    assert chart.pick_value(2, 1, teams=10) == pytest.approx(CURVES.picks.at(11))
    average = sum(CURVES.picks.at(p) for p in range(1, 13)) / 12
    assert chart.pick_value(1, None) == pytest.approx(average)
    for bad in ((0, 1, 12), (5, 1, 12), (1, 13, 12), (1, 1, 1)):
        with pytest.raises(ValueError, match="must be"):
            chart.pick_value(bad[0], bad[1], teams=bad[2])


def test_check_trade_favors_the_bigger_side_with_its_held_out_rate() -> None:
    chart = _chart()
    verdict = check_trade(chart, [(["p0"], []), (["p60", "p61"], [])])
    assert verdict.favored == 0
    assert 0.25 <= verdict.lead < 0.5
    assert verdict.right_share == 0.8
    assert verdict.sides[0].total == chart.players[0].value


def test_a_close_trade_is_called_even() -> None:
    chart = _chart()
    verdict = check_trade(chart, [(["p10"], []), (["p11"], [])])
    assert verdict.lead < EVEN_LEAD
    assert verdict.favored is None
    assert verdict.right_share is None


def test_picks_and_unknown_players_count() -> None:
    chart = _chart()
    verdict = check_trade(
        chart, [(["p5", "ghost", "p5"], []), ([], [PickAsset(2027, 1, 3), PickAsset(2028, 2)])]
    )
    assert verdict.unknown == ("ghost",)
    assert [i.label for i in verdict.sides[0].items] == ["P p5", "ghost"]  # duplicates once
    assert [i.label for i in verdict.sides[1].items] == ["2027 pick 1.03", "2028 round 2 pick"]
    with pytest.raises(ValueError, match="two sides"):
        check_trade(chart, [([], [])])
    with pytest.raises(ValueError, match="at most"):
        check_trade(chart, [([f"p{i}" for i in range(MAX_SIDE_ITEMS + 1)], []), ([], [])])


def test_nothing_for_nothing_is_even() -> None:
    verdict = check_trade(_chart(), [([], []), ([], [])])
    assert verdict.favored is None
    assert verdict.lead == 0


def test_right_share_takes_the_biggest_bucket_the_lead_reaches() -> None:
    assert right_share(CURVES.margins, 0.3) == 0.8
    assert right_share(CURVES.margins, 0.12) == 0.77
    assert right_share((), 0.3) is None


# ---------------------------------------------------------------------------- routes


@pytest.fixture
def listed(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    fake_sleeper.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
        side_effect=lambda request: httpx.Response(200, json=_rows())
    )
    return fake_sleeper


def _api(projections: Literal["off", "sleeper"] = "sleeper") -> TestClient:
    settings = Settings(
        environment="test", api_requests_per_minute=100_000, advice_projections=projections
    )
    return TestClient(create_app(settings))


def test_trade_values_route(listed: FakeSleeperAPI) -> None:
    with _api() as api:
        response = api.get("/api/v1/dynasty/trade-values", params={"format": "sf"})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["format"] == "sf"
        assert body["horizon"] == 3
        assert body["teams"] == 12
        assert len(body["players"]) == 80
        assert body["players"][0]["playerId"] == "p79"
        assert len(body["picks"]) == 4 * 13
        assert body["picks"][0]["slot"] is None
        assert body["margins"]
        assert body["evenLead"] == EVEN_LEAD
        assert api.get("/api/v1/dynasty/trade-values?format=bad").status_code == 422


def test_trade_values_mark_the_season_s_rookies(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = _rows()
    season = current_draft_season()
    rows[79]["player"]["metadata"] = {"rookie_year": season}
    rows[78]["player"]["metadata"] = {"rookie_year": str(int(season) - 1)}
    fake_sleeper.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
        side_effect=lambda request: httpx.Response(200, json=rows)
    )
    with _api() as api:
        players = api.get("/api/v1/dynasty/trade-values").json()["players"]
    assert [p["playerId"] for p in players if p.get("rookie")] == ["p79"]


def test_trade_check_route(listed: FakeSleeperAPI) -> None:
    trade = {
        "format": "1qb",
        "sides": [
            {"players": ["p0"]},
            {"players": ["p40"], "picks": [{"season": 2027, "round": 2, "slot": 4}]},
        ],
    }
    with _api() as api:
        response = api.post("/api/v1/dynasty/trade-check", json=trade)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["favored"] == 0
        assert body["sides"][1]["items"][1]["label"] == "2027 pick 2.04"
        assert 0.5 < body["rightShare"] < 1
        bad_slot = json.loads(json.dumps(trade))
        bad_slot["teams"] = 10
        bad_slot["sides"][1]["picks"][0]["slot"] = 11
        assert api.post("/api/v1/dynasty/trade-check", json=bad_slot).status_code == 422
        too_many = {"sides": [{"players": [f"p{i}" for i in range(13)]}, {}]}
        assert api.post("/api/v1/dynasty/trade-check", json=too_many).status_code == 422
        one_side = {"sides": [{"players": ["p0"]}]}
        assert api.post("/api/v1/dynasty/trade-check", json=one_side).status_code == 422


def test_routes_say_not_ready_when_the_list_cant_be_read(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
        side_effect=lambda request: httpx.Response(200, json=_rows(10))  # too short a list
    )
    with _api() as api:
        response = api.get("/api/v1/dynasty/trade-values")
        assert response.status_code == 503
    with _api(projections="off") as api:  # no projections read at all
        assert api.get("/api/v1/dynasty/trade-values").status_code == 503


def test_chart_file_round_trips() -> None:
    raw = json.loads(CHART_FILE.read_text(encoding="utf-8"))
    assert ChartFile.model_validate(raw).model_dump(mode="json") == raw


# ------------------------------------------------------------------------------- CLI


def _write_fit_inputs(tmp_path: Path) -> tuple[Path, Path]:
    """Six seasons of stats (falling with player number) and, per season, startup and
    rookie tables in that order, for both formats."""
    stats = tmp_path / "stats"
    stats.mkdir()
    for season in range(2019, 2025):
        rows = [
            {
                "player_id": str(n),
                "stats": {"pts_ppr": 400.0 * math.exp(-n / 40) + 20, "gp": 17},
                "player": {"position": POSITIONS[n % 4]},
            }
            for n in range(240)
        ]
        (stats / f"stats-{season}.json").write_text(json.dumps(rows))
    adp = tmp_path / "adp"
    for season in range(2019, 2023):
        for bucket in ("ppr", "ppr-sf"):
            for kind, count in (("startup", 220), ("rookie", 60)):
                AdpTable(
                    key=f"{kind}/{season}/{bucket}",
                    drafts=50,
                    entries=tuple(
                        AdpEntry(
                            player_id=str(n),
                            position=Position(POSITIONS[n % 4]),
                            adp=float(n + 1),
                            sd=1.0,
                            drafted_share=1.0,
                        )
                        for n in range(count)
                    ),
                ).save(adp / f"{kind}-{season}-{bucket}.json")
    return adp, stats


def test_the_trade_fit_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    adp, stats = _write_fit_inputs(tmp_path)
    out_file = tmp_path / "chart.json"
    args = ["dynasty", "trade-fit", "--adp", str(adp), "--stats", str(stats)]
    assert cli.main([*args, "--out", str(out_file)]) == 0
    printed = capsys.readouterr().out
    assert "1qb (ppr): startups 2019-2022, rookie classes 2019-2022" in printed
    assert "held out 2022 (fit on startups up to 2019)" in printed
    assert "held out 2021" not in printed  # no draft's three seasons ended before 2021
    assert "rookie class 2019 left out" in printed
    chart = ChartFile.model_validate_json(out_file.read_text(encoding="utf-8"))
    assert set(chart.formats) == set(TradeFormat)
    one_qb = chart.formats[TradeFormat.ONE_QB]
    assert one_qb.players.at(1) > one_qb.players.at(50) > 0
    # The margin rows add up the held-out made-up trades (here 2022's alone).
    made_up = int(printed.split("made-up trades: ")[1].split(";")[0])
    assert one_qb.margins[0].trades == made_up > 0
    assert one_qb.margins[0].right > 0.5
    with pytest.raises(SystemExit, match="not a folder"):
        cli.main(["dynasty", "trade-fit", "--adp", str(tmp_path / "none"), "--stats",
                  str(stats), "--out", str(out_file)])  # fmt: skip
    for path in adp.glob("startup-202[12]-*.json"):
        path.unlink()
    with pytest.raises(SystemExit, match="too few seasons"):
        cli.main([*args, "--out", str(out_file)])


# ------------------------------------------------------- pinned details (mutation review)


def _f(place: int, value: float) -> Followed:
    return Followed(place, f"x{place}-{value}", "WR", 2024, value)


def _values(table: dict[int, float]) -> Callable[[float], float]:
    return lambda place: table[int(place)]


def test_score_trade_right_and_wrong() -> None:
    chart = _values({1: 100.0, 2: 50.0})
    right = score_trade(chart, [_f(1, 300.0)], [_f(2, 100.0)])
    wrong = score_trade(chart, [_f(1, 100.0)], [_f(2, 300.0)])
    assert right is not None
    assert right.right
    assert wrong is not None
    assert not wrong.right
    # The other way round: the chart favors theirs.
    assert score_trade(chart, [_f(2, 100.0)], [_f(1, 300.0)]) == ScoredTrade(True, 0.5, False)
    assert score_trade(chart, [_f(2, 300.0)], [_f(1, 100.0)]) == ScoredTrade(False, 0.5, False)


def test_score_trade_ties() -> None:
    chart = _values({1: 100.0, 2: 100.0, 3: 10.0})
    assert score_trade(chart, [_f(1, 50.0)], [_f(3, 50.0)]) is None  # real tie: no answer
    # A chart tie favors theirs: right only when theirs really scored more.
    theirs_more = score_trade(chart, [_f(1, 10.0)], [_f(2, 20.0)])
    mine_more = score_trade(chart, [_f(1, 20.0)], [_f(2, 10.0)])
    assert theirs_more is not None
    assert theirs_more.right
    assert mine_more is not None
    assert not mine_more.right
    assert mine_more.edge == 0.0


def test_score_trade_margin_bucket_edges() -> None:
    def edge(mine: float, theirs: float) -> float:
        scored = score_trade(_values({1: mine, 2: theirs}), [_f(1, 1.0)], [_f(2, 2.0)])
        assert scored is not None
        return scored.edge

    assert edge(100.0, 90.0) == 0.1  # exactly 10% lands in the 10% bucket
    assert edge(100.0, 90.01) == 0.0
    assert edge(100.0, 75.0) == 0.25
    assert edge(100.0, 50.0) == 0.5
    assert edge(100.0, 50.01) == 0.25
    assert edge(0.0, 0.0) == 0.0  # nothing on either side


def test_score_trade_disagreement_with_the_straight_line() -> None:
    star = {1: 300.0, 40: 60.0, 41: 59.0, 10: 200.0, 20: 150.0, 141: 0.0}
    chart = _values(star)
    # The straight line prefers two middling players (110 + 109 vs 150); the chart the star.
    split = score_trade(chart, [_f(1, 10.0)], [_f(40, 1.0), _f(41, 1.0)])
    assert split is not None
    assert split.disagrees
    # Both prefer the star: no disagreement.
    agree = score_trade(chart, [_f(1, 10.0)], [_f(40, 1.0)])
    assert agree is not None
    assert not agree.disagrees
    # A straight-line tie (141 vs 131 + 10) is no disagreement, whatever the chart says.
    tie = score_trade(chart, [_f(10, 1.0)], [_f(20, 1.0), _f(141, 2.0)])
    assert tie is not None
    assert not tie.disagrees


def test_bars_with_exactly_the_starters_and_one_short() -> None:
    exact = _season({f"T{i}": ("TE", 100.0 - i) for i in range(12)})
    assert bars(exact, superflex=False)["TE"] == 89.0
    short = _season({f"T{i}": ("TE", 100.0 - i) for i in range(11)})
    assert bars(short, superflex=False)["TE"] == 0.0


def test_decay_pairs_are_always_ordered() -> None:
    pairs = decay_pairs()
    assert pairs
    assert all(slow > fast for fast, slow in pairs)
    shared = set(FAST_DECAYS) & set(SLOW_DECAYS)
    assert shared  # the two grids overlap, so the skip is what keeps equal pairs out
    assert not any(fast == slow for fast, slow in pairs)


def test_rookie_rounds_are_chunked_by_twelve() -> None:
    curve = PickCurve(fast_scale=0.0, fast_decay=3.0, slow_scale=0.0, slow_decay=30.0)
    rows = {y: [Followed(p, f"{y}-{p}", "WR", y, float(p)) for p in range(1, 49)] for y in (1, 2)}
    checks = picks_left_out(rows)
    assert [c.real for c in checks] == [(6.5, 18.5, 30.5, 42.5)] * 2
    assert curve.at(1) == 0.0


def test_too_few_rows_are_refused_or_skipped() -> None:
    nine = _followed(300.0, 40.0, n=9)
    ten = _followed(300.0, 40.0, n=10)
    with pytest.raises(ValueError, match="too few followed players"):
        fit_players(nine)
    fit_players(ten)
    picks = [Followed(p, f"r{p}", "WR", 2022, 100.0 / p) for p in range(1, 11)]
    with pytest.raises(ValueError, match="too few followed rookies"):
        fit_picks(picks[:9])
    fit_picks(picks)
    by_season = {2019: _followed(300.0, 40.0, season=2019), 2023: _followed(300.0, 40.0, 2023, 9)}
    with pytest.raises(ValueError, match="not enough players"):
        package_check(by_season, 2023, trades=10)  # nine players to trade
    overlapping = {y: _followed(300.0, 40.0, season=y) for y in (2022, 2023)}
    with pytest.raises(ValueError, match="not enough players"):
        package_check(overlapping, 2023, trades=10)  # nothing fair to train on
    with pytest.raises(ValueError, match="no draft whose horizon"):
        held_out_players({2023: _followed(300.0, 40.0, season=2023)}, 2023)
    # A class with too few others to fit on, or with nobody in it, is skipped.
    assert [c.season for c in picks_left_out({2021: picks, 2022: picks[:9]})] == [2022]
    assert [c.season for c in picks_left_out({2021: picks, 2022: picks, 2023: []})] == [
        2021,
        2022,
    ]


def _fixed_chart(*values: float) -> Chart:
    players = tuple(
        ChartPlayer(f"v{i}", f"V{i}", "WR", "KC", i + 1, value) for i, value in enumerate(values)
    )
    return Chart(format=TradeFormat.ONE_QB, players=players, curves=CURVES)


def test_the_even_boundary_is_exactly_ten_percent() -> None:
    chart = _fixed_chart(100.0, 90.0, 90.1)
    at_ten = check_trade(chart, [(["v0"], []), (["v1"], [])])
    assert at_ten.lead == 0.1
    assert at_ten.favored == 0
    assert at_ten.right_share == 0.77
    under = check_trade(chart, [(["v0"], []), (["v2"], [])])
    assert under.favored is None
    assert under.right_share is None
    second = check_trade(chart, [(["v1"], []), (["v0"], [])])
    assert second.favored == 1


def test_right_share_row_choice() -> None:
    rows = (
        MarginRow(lead=0.0, trades=100, right=0.6),
        MarginRow(lead=0.1, trades=100, right=0.7),
        MarginRow(lead=0.25, trades=0, right=0.99),  # no trades: never used
        MarginRow(lead=0.5, trades=10, right=0.9),
    )
    assert right_share(rows, 0.1) == 0.7  # a row exactly at the lead counts
    assert right_share(rows, 0.0999) == 0.6
    assert right_share(rows, 0.3) == 0.7
    assert right_share(rows, 0.5) == 0.9
    assert right_share(rows[2:3], 0.3) is None


def test_the_side_cap_is_twelve_items() -> None:
    chart = _chart()
    picks = [PickAsset(2027, 1)] * 2
    check_trade(chart, [([f"p{i}" for i in range(10)], picks), ([], [])])
    with pytest.raises(ValueError, match="at most 12"):
        check_trade(chart, [([f"p{i}" for i in range(11)], picks), ([], [])])
    with pytest.raises(ValueError, match="at most 12"):
        check_trade(chart, [([], []), ([], [PickAsset(2027, 1)] * 13)])


def test_pick_value_range_boundaries() -> None:
    chart = _chart()
    assert chart.pick_value(4, 12) == pytest.approx(CURVES.picks.at(48))
    assert chart.pick_value(1, 32, teams=32) == pytest.approx(CURVES.picks.at(32))
    assert chart.pick_value(1, 2, teams=2) == pytest.approx(CURVES.picks.at(2))
    for round_, slot, teams in ((0, 1, 12), (5, 1, 12), (1, 0, 12), (1, 13, 12), (1, 1, 33)):
        with pytest.raises(ValueError, match="must be"):
            chart.pick_value(round_, slot, teams=teams)


@pytest.mark.parametrize(
    "change",
    [
        {"scale": -1.0},
        {"decay": 0.0},
        {"extra": 1},
    ],
)
def test_a_bad_chart_file_is_refused(tmp_path: Path, change: dict[str, float]) -> None:
    raw = json.loads(CHART_FILE.read_text(encoding="utf-8"))
    raw["formats"]["1qb"]["players"].update(change)
    path = tmp_path / "chart.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_chart_file(path)


def test_a_chart_file_with_a_bad_pick_curve_or_extra_key_is_refused(tmp_path: Path) -> None:
    raw = json.loads(CHART_FILE.read_text(encoding="utf-8"))
    raw["formats"]["sf"]["picks"]["fast_decay"] = -1
    path = tmp_path / "picks.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_chart_file(path)
    raw = json.loads(CHART_FILE.read_text(encoding="utf-8"))
    raw["surprise"] = True
    other = tmp_path / "extra.json"
    other.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_chart_file(other)


# ------------------------------------------------------------- request bounds, fallback


def _trade(**change: Any) -> dict[str, Any]:
    side: dict[str, Any] = {"players": ["p0"], "picks": [{"season": 2027, "round": 1}]}
    trade: dict[str, Any] = {"format": "1qb", "teams": 12, "sides": [side, {"players": ["p1"]}]}
    trade.update(change)
    return trade


def _with_pick(**pick: Any) -> dict[str, Any]:
    return _trade(sides=[{"picks": [{"season": 2027, "round": 1} | pick]}, {}])


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (_trade(), 200),
        (_with_pick(season=2000), 200),
        (_with_pick(season=2100), 200),
        (_with_pick(season=1999), 422),
        (_with_pick(season=2101), 422),
        (_with_pick(round=4), 200),
        (_with_pick(round=0), 422),
        (_with_pick(round=5), 422),
        (_with_pick(slot=1), 200),
        (_with_pick(slot=12), 200),
        (_with_pick(slot=0), 422),
        (_with_pick(slot=13), 422),  # past the league's 12 teams
        (_with_pick(slot=32) | {"teams": 32}, 200),
        (_with_pick(slot=33) | {"teams": 32}, 422),
        (_trade(teams=2), 200),
        (_trade(teams=1), 422),
        (_trade(teams=33), 422),
        (_trade(sides=[{}]), 422),
        (_trade(sides=[{}, {}, {}]), 422),
        (_trade(sides=[{"players": [""]}, {}]), 422),
        (_trade(sides=[{"players": ["x" * 40]}, {}]), 200),
        (_trade(sides=[{"players": ["x" * 41]}, {}]), 422),
        (_trade(sides=[{"players": [f"p{i}" for i in range(12)]}, {}]), 200),
        (_trade(sides=[{"players": [f"p{i}" for i in range(13)]}, {}]), 422),
        (_trade(sides=[{"picks": [{"season": 2027, "round": 1}] * 13}, {}]), 422),
        # 7 players + 6 picks: each list fits, the side doesn't.
        (
            _trade(
                sides=[
                    {
                        "players": [f"p{i}" for i in range(7)],
                        "picks": [{"season": 2027, "round": 2}] * 6,
                    },
                    {},
                ]
            ),
            422,
        ),
        (
            _trade(
                sides=[
                    {
                        "players": [f"p{i}" for i in range(6)],
                        "picks": [{"season": 2027, "round": 2}] * 6,
                    },
                    {},
                ]
            ),
            200,
        ),
    ],
)
def test_trade_check_request_bounds(
    listed: FakeSleeperAPI, body: dict[str, Any], status: int
) -> None:
    with _api() as api:
        response = api.post("/api/v1/dynasty/trade-check", json=body)
        assert response.status_code == status, response.text


def _by_season(sizes: dict[str, int]) -> Callable[[httpx.Request], httpx.Response]:
    def answer(request: httpx.Request) -> httpx.Response:
        season = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json=_rows(sizes.get(season, 0)))

    return answer


@pytest.mark.parametrize(
    ("sizes", "season"),
    [
        ({"2026": 80, "2027": 80}, "2027"),  # next season's payload first
        ({"2026": 80, "2027": 49}, "2026"),  # too short a list: the other season
        ({"2026": 50, "2027": 0}, "2026"),  # exactly 50 is enough
        ({"2026": 49, "2027": 49}, None),  # neither: not ready
    ],
)
def test_the_list_falls_back_to_the_other_season(
    fake_sleeper: FakeSleeperAPI,
    monkeypatch: pytest.MonkeyPatch,
    sizes: dict[str, int],
    season: str | None,
) -> None:
    monkeypatch.setattr(dynasty_api, "current_draft_season", lambda: "2027")
    fake_sleeper.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
        side_effect=_by_season(sizes)
    )
    with _api() as api:
        response = api.get("/api/v1/dynasty/trade-values")
        if season is None:
            assert response.status_code == 503
        else:
            assert response.status_code == 200, response.text
            assert response.json()["season"] == season


def test_an_unreadable_season_falls_back_too(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dynasty_api, "current_draft_season", lambda: "2027")

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/2027"):
            return httpx.Response(500)
        return httpx.Response(200, json=_rows(80))

    fake_sleeper.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
        side_effect=answer
    )
    with _api() as api:
        response = api.get("/api/v1/dynasty/trade-values")
        assert response.status_code == 200, response.text
        assert response.json()["season"] == "2026"
