"""Pins found by mutation testing the dynasty code: what the trade chart shows, and the
guards that keep later seasons out of anything fitted or checked on earlier ones."""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

import pytest

from ontheclock.dynasty import aging, drafts
from ontheclock.dynasty.aging import (
    MIN_SPREAD_PAIRS,
    AgeCurves,
    PlayerSeason,
    fit_spread,
    follow,
    load_births,
    load_season,
)
from ontheclock.dynasty.cli import _games
from ontheclock.dynasty.drafts import DraftKind, classify, load_rookie_seasons, rookie_share
from ontheclock.dynasty.rank import Candidate, bars_for, market_points
from ontheclock.dynasty.rookies import RookieSeason, check_class, fit_rookie_map
from ontheclock.dynasty.trade_cli import _cumulative, _tables
from ontheclock.dynasty.trade_value import (
    MarginRow,
    PickCurve,
    PlayerCurve,
    right_share,
)
from ontheclock.dynasty.value import DynastySettings
from ontheclock.prediction.adp import AdpTable
from tests.unit.test_dynasty_drafts import ROOKIES, draft

# ------------------------------------------------------------------------ trade chart


def test_the_curves_follow_their_formulas() -> None:
    players = PlayerCurve(scale=300.0, decay=50.0)
    assert players.at(0.2) == players.at(1.0) == pytest.approx(300 * math.exp(-1 / 50))
    picks = PickCurve(fast_scale=200.0, fast_decay=3.0, slow_scale=50.0, slow_decay=30.0)
    assert picks.at(12) == pytest.approx(200 * math.exp(-12 / 3) + 50 * math.exp(-12 / 30))


def test_one_held_out_trade_is_enough_to_quote_a_rate() -> None:
    rows = [MarginRow(lead=0.0, trades=1, right=0.6), MarginRow(lead=0.5, trades=0, right=0.9)]
    assert right_share(rows, 0.7) == 0.6


def test_margin_rows_count_every_bigger_lead_too() -> None:
    rows = _cumulative({0.1: [5, 4], 0.0: [10, 6], 0.5: [0, 0]})
    assert [(r.lead, r.trades, r.right) for r in rows] == [
        (0.0, 15, 0.667),
        (0.1, 5, 0.8),
        (0.5, 0, 0.0),
    ]


def test_the_fit_reads_only_that_kind_of_table(tmp_path: Path) -> None:
    table = AdpTable(key="startup/2020/ppr", drafts=1, entries=())
    for name in ("startup-2020-ppr", "startup-veterans-2020-ppr", "startup-2021-old-ppr"):
        table.save(tmp_path / f"{name}.json")
    assert list(_tables(tmp_path, "startup", "ppr")) == [2020]


# ----------------------------------------------------------------------------- drafts


def test_a_draft_of_only_kept_players_has_no_rookie_share() -> None:
    assert rookie_share(draft(["r1", "r2"], keepers=frozenset({1, 2})), ROOKIES) == 0.0


def test_exactly_the_startup_share_is_a_startup() -> None:
    ids = ["r1", "r2", "r3", "v1", "v2", "v3", "a", "b", "c", "d"]
    assert classify(draft(ids), ROOKIES) is DraftKind.STARTUP


def test_a_bad_player_list_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "players.json"
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="not Sleeper's player list"):
        load_rookie_seasons(path, 2025)
    monkeypatch.setattr(drafts, "MAX_FILE_BYTES", 1)
    with pytest.raises(ValueError, match="larger than"):
        load_rookie_seasons(path, 2025)


# --------------------------------------------------------------------- bars and ladders


def test_the_bar_is_the_first_player_past_the_starters() -> None:
    wrs = [Candidate(str(n), "WR", points=float(n), age=None) for n in (3, 1, 2)]
    assert bars_for(wrs, {"WR": 2}) == {"WR": 1.0}
    assert bars_for(wrs, {"WR": 3}) == {"WR": 0.0}
    assert bars_for(wrs, {"WR": 0}) == {"WR": 3.0}


def test_the_market_ladder_is_sorted_whatever_order_last_season_came_in() -> None:
    last = {str(n): PlayerSeason("RB", p) for n, p in enumerate((50.0, 200.0, 100.0))}
    order = [("x", "RB"), ("y", "RB")]
    assert market_points(order, last) == {"x": 200.0, "y": 100.0}


def test_the_matched_dynasty_settings() -> None:
    assert (DynastySettings().horizon, DynastySettings().weight) == (3, 0.75)


# ---------------------------------------------------------------------------- rookies


def _class(drafted: int, career: int, points: float, n: int = 8) -> list[RookieSeason]:
    return [
        RookieSeason(f"{drafted}-{career}-{i}", "WR", drafted, float(i + 1), career, points)
        for i in range(n)
    ]


def test_eight_rookies_make_a_line_and_later_seasons_stay_out() -> None:
    rows = _class(2021, 0, 100.0) + _class(2021, 1, 100.0)
    assert set(fit_rookie_map(rows, until=2021).lines) == {("WR", 0)}


def test_the_class_check_never_learns_from_the_season_it_scores() -> None:
    rows = _class(2020, 1, 100.0) + _class(2021, 1, 200.0)
    check = check_class(rows, 2021, 1)
    assert check.map_error == pytest.approx(100.0)
    assert check.flat_error == pytest.approx(100.0)


def test_too_little_history_for_a_line_is_said_plainly() -> None:
    rows = _class(2020, 0, 100.0, n=7) + _class(2021, 0, 200.0)
    with pytest.raises(ValueError, match="nothing to check"):
        check_class(rows, 2021, 0)


# ------------------------------------------------------------------------------ aging


def _births(players: int) -> dict[str, date]:
    return {str(i): date(1995, 1, 1) for i in range(players)}


def test_a_player_with_no_points_that_season_is_not_followed() -> None:
    seasons = {y: {"0": PlayerSeason("RB", 0.0 if y == 2021 else 50.0)} for y in range(2020, 2023)}
    assert follow(seasons, _births(1), first=2021, last=2021, top={"RB": 5}) == []


def test_the_spread_needs_enough_pairs_and_stops_at_until() -> None:
    seasons = {
        y: {str(i): PlayerSeason("RB", 100.0) for i in range(MIN_SPREAD_PAIRS)}
        for y in (2020, 2021, 2022)
    }
    births = _births(MIN_SPREAD_PAIRS)
    curves = AgeCurves(curves={}, until=2022, pairs=0)
    assert fit_spread(curves, seasons, births, top={"RB": MIN_SPREAD_PAIRS - 1}) == {}
    top = {"RB": MIN_SPREAD_PAIRS}
    assert fit_spread(curves, seasons, births, top=top) == {"RB": 0.0}
    later = {**seasons, 2023: {p: PlayerSeason("RB", 0.0) for p in seasons[2022]}}
    assert fit_spread(curves, later, births, top=top) == {"RB": 0.0}


def test_stats_files_with_gaps_or_too_big(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "stats.json"
    path.write_text(
        json.dumps([{"player_id": "1", "stats": {}, "player": {"position": "RB"}}]), "utf-8"
    )
    assert load_season(path) == {"1": PlayerSeason("RB", 0.0, 0.0)}
    monkeypatch.setattr(aging, "MAX_FILE_BYTES", 1)
    with pytest.raises(ValueError, match="too large"):
        load_season(path)
    with pytest.raises(ValueError, match="too large"):
        load_births(path)


# ------------------------------------------------------------------------------- CLI


def test_games_played_must_fit_in_a_season() -> None:
    assert _games(["2026=17", "2020=1"]) == {2026: 17, 2020: 1}
    for bad in ("2026=18", "2026=0"):
        with pytest.raises(SystemExit, match="weeks 1 to 17"):
            _games([bad])
