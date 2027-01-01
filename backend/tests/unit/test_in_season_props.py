"""Question 6 of the in-season run (issue #715): which prices are read and when, how they
move Sleeper's number, and how lineups are set."""

# ruff: noqa: F811 - `world` is a fixture imported from the other test file
from __future__ import annotations

import csv
import json
import math
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from scipy.stats import norm

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.backtest.in_season import inputs, props, run
from ontheclock.backtest.in_season import ranges as rg
from ontheclock.domain.enums import Position, RosterSlot
from tests.unit.test_in_season import world  # noqa: F401 - the made-up crawls, a fixture
from tests.unit.test_trade_finder import made_season

KICK = 1_000_000.0
HOUR = 3600.0


def _quote(**more: Any) -> props.Quote:
    base: dict[str, Any] = {
        "week": 1,
        "event": "e1",
        "book": "fanduel",
        "market": "player_rush_yds",
        "player": "g1",
        "value": 50.0,
        "fair": True,
        "snapshot": KICK - HOUR,
        "kickoff": KICK,
    }
    return props.Quote(**(base | more))


def test_what_each_price_says_to_expect() -> None:
    even = props.price("player_rush_yds", 60.0, -110, -110)
    assert even == pytest.approx((60.0, True))
    over = props.price("player_receptions", 4.5, -150, 120)
    assert over is not None
    p = 0.6 / (0.6 + 100 / 220)
    assert over[0] == pytest.approx(4.5 + norm.ppf(p) * (0.7 + 0.33 * 4.5))
    assert props.price("player_rush_yds", 60.0, -110, None) is None
    assert props.price("player_rush_yds", 60.0, -900, 600) is None  # too one-sided to read
    tds = props.price("player_pass_tds", 1.5, -110, -110)
    assert tds is not None
    assert 1.5 < tds[0] < 1.8
    # one-sided touchdown odds keep the books' cut in; two-sided ones are fair
    assert props.price("player_anytime_td", 0.0, 100, None) == (0.5, False)
    assert props.price("player_anytime_td", 0.0, -110, -110) == (0.5, True)


def test_only_quotes_half_an_hour_old_count_and_the_last_snapshot_of_each_game() -> None:
    quotes = [
        _quote(value=10.0, snapshot=KICK - 5 * HOUR),
        _quote(value=20.0, snapshot=KICK - 2 * HOUR),
        _quote(value=40.0, snapshot=KICK - 2 * HOUR, book="draftkings"),
        _quote(value=90.0, snapshot=KICK - 0.4 * HOUR),  # too close to the kickoff
    ]
    assert props.shown(quotes, KICK)["g1"].values == {"player_rush_yds": 30.0}
    assert props.shown(quotes, KICK - 4 * HOUR)["g1"].values == {"player_rush_yds": 10.0}
    assert props.shown(quotes, KICK - 6 * HOUR) == {}
    # a later game's decision still never reads a quote taken after this one kicked off
    after = _quote(value=99.0, snapshot=KICK + HOUR)
    assert props.shown([after], KICK + 5 * HOUR) == {}


def test_a_thinner_later_copy_does_not_hide_what_an_earlier_one_priced() -> None:
    """Issue #1838: the last copy is read per game, book and market."""
    full = [
        _quote(player="qb", market="player_pass_yds", value=250.0, snapshot=KICK - 5 * HOUR),
        _quote(player="wr", market="player_reception_yds", value=60.0, snapshot=KICK - 5 * HOUR),
        _quote(player="wr", market="player_receptions", value=5.0, snapshot=KICK - 5 * HOUR),
    ]
    thin = _quote(player="qb", market="player_pass_yds", value=270.0, snapshot=KICK - 2 * HOUR)
    found = props.shown([*full, thin], KICK)
    assert found["wr"].values == {"player_reception_yds": 60.0, "player_receptions": 5.0}
    assert found["qb"].values == {"player_pass_yds": 270.0}  # its newer copy still wins
    # before the thin copy could be read, the full one is all there is
    assert props.shown([*full, thin], KICK - 2 * HOUR)["qb"].values == {"player_pass_yds": 250.0}


def test_a_player_a_books_last_copy_of_a_market_leaves_out_stays_unpriced() -> None:
    early = [
        _quote(player="a", value=40.0, snapshot=KICK - 5 * HOUR),
        _quote(player="b", value=70.0, snapshot=KICK - 5 * HOUR),
    ]
    late = _quote(player="a", value=45.0, snapshot=KICK - 2 * HOUR)
    found = props.shown([*early, late], KICK)
    assert set(found) == {"a"}  # a pulled price is information
    assert found["a"].values == {"player_rush_yds": 45.0}
    # ... by that book: another book's last copy that still holds him prices him
    other = _quote(player="b", value=80.0, snapshot=KICK - 3 * HOUR, book="betmgm")
    assert props.shown([*early, late, other], KICK)["b"].values == {"player_rush_yds": 80.0}


def test_two_books_whose_last_copies_have_different_times_are_both_read() -> None:
    quotes = [
        _quote(value=10.0, snapshot=KICK - 30 * HOUR),
        _quote(value=20.0, snapshot=KICK - 20 * HOUR),
        _quote(value=40.0, snapshot=KICK - 2 * HOUR, book="draftkings"),
        _quote(value=70.0, snapshot=KICK - 9 * HOUR, book="betmgm"),
    ]
    # the median of each book's own last copy: 20, 40 and 70
    assert props.shown(quotes, KICK)["g1"].values == {"player_rush_yds": 40.0}
    # one book's copies of two games are told apart, and so are a book's markets
    twice = [
        _quote(event="e1", value=10.0, snapshot=KICK - 5 * HOUR),
        _quote(event="e2", player="g2", value=30.0, snapshot=KICK - 2 * HOUR),
    ]
    assert {p: s.values["player_rush_yds"] for p, s in props.shown(twice, KICK).items()} == {
        "g1": 10.0,
        "g2": 30.0,
    }


def test_a_copy_too_late_is_not_read_even_when_it_is_a_books_only_copy_of_a_market() -> None:
    early = _quote(value=10.0, snapshot=KICK - 5 * HOUR)
    for late in (KICK - props.EARLY_S + 1, KICK, KICK + HOUR):
        for more in ({}, {"book": "draftkings"}, {"market": "player_receptions"}):
            found = props.shown([early, _quote(value=99.0, snapshot=late, **more)], KICK + 5 * HOUR)
            if late < KICK:  # readable by the later game's decision, older than its kickoff
                continue
            assert found["g1"].values == {"player_rush_yds": 10.0}
            assert found["g1"].fair_td is None
        at_this_look = props.shown([early, _quote(value=99.0, snapshot=late)], KICK)
        assert at_this_look["g1"].values == {"player_rush_yds": 10.0}


def test_two_sided_and_one_sided_touchdown_prices_are_each_books_last_copy() -> None:
    quotes = [
        _quote(market=props.ANY_TD, value=0.5, fair=True, snapshot=KICK - 5 * HOUR),
        _quote(market=props.ANY_TD, value=0.4, fair=False, snapshot=KICK - 2 * HOUR),
        _quote(market=props.ANY_TD, value=0.3, fair=True, snapshot=KICK - 3 * HOUR, book="betmgm"),
    ]
    found = props.shown(quotes, KICK)["g1"]
    assert found.fair_td == 0.3  # the first book's newer copy is one-sided
    assert found.values == {props.ANY_TD: 0.4}


def test_the_edges_of_what_can_be_read() -> None:
    # a chance of exactly 0.2 or 0.8 is already too one-sided
    assert props.price("player_rush_yds", 60.0, 400, -400) is None
    assert props.price("player_rush_yds", 60.0, -400, 400) is None
    assert props.price("player_rush_yds", 60.0, 390, -390) is not None
    assert props.price("player_rush_yds", 60.0, -390, 390) is not None
    # passing touchdowns: the Poisson rate with that chance of going over, 0.1 to 4
    even = props.price("player_pass_tds", 1.5, -110, -110)
    assert even is not None
    assert even[0] == pytest.approx(1.678, abs=0.005)
    low = props.price("player_pass_tds", 1.5, 100_000, -100_000)
    high = props.price("player_pass_tds", 1.5, -100_000, 100_000)
    assert low == pytest.approx((0.1, True))
    assert high == pytest.approx((4.0, True))


def test_the_half_hour_and_the_kickoff_are_exact() -> None:
    at_the_edge = _quote(snapshot=KICK - props.EARLY_S)
    assert "g1" in props.shown([at_the_edge], KICK)
    assert props.shown([_quote(snapshot=KICK - props.EARLY_S + 1)], KICK) == {}
    # taken as its own game kicked off: never read, however late the decision
    assert props.shown([_quote(snapshot=KICK)], KICK + 5 * HOUR) == {}


def test_touchdown_cuts_are_only_for_one_sided_prices() -> None:
    raw = props.Shown({"player_anytime_td": 0.5})
    fair = props.Shown({}, fair_td=0.5)
    projected = {"rec_td": 0.2, "rush_td": 0.1}
    assert props.gap(Position.RB, raw, projected, 0.8) == pytest.approx(
        6 * (-math.log(1 - 0.4) - 0.3)
    )
    assert props.gap(Position.RB, fair, projected, 0.8) == pytest.approx(6 * (-math.log(0.5) - 0.3))


def test_a_missing_market_keeps_sleepers_own_part() -> None:
    seen = props.Shown({"player_reception_yds": 70.0, "player_receptions": 6.0})
    projected = {"rec_yd": 50.0, "rec": 5.0, "rush_yd": 30.0}
    assert props.gap(Position.WR, seen, projected, 0.8) == pytest.approx(0.1 * 20 + 1)


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = list(_row())
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fields)
        writer.writeheader()
        writer.writerows(rows)


def _row(**more: Any) -> dict[str, Any]:
    base = {
        "season": "2025",
        "week": "1",
        "event_id": "e1",
        "bookmaker": "fanduel",
        "market": "player_rush_yds",
        "player_id": "g1",
        "line": "60.5",
        "over_odds": "-110",
        "under_odds": "-110",
        "commence_time": "2025-09-07T17:00:00Z",
        "snapshot_time": "2025-09-07T12:00:00Z",
    }
    return base | more


def test_only_the_named_weeks_books_and_markets_are_read(tmp_path: Path) -> None:
    _write(
        tmp_path / "a.csv",
        [
            _row(),
            _row(season="2026"),
            _row(week="2"),
            _row(bookmaker="elsewhere"),
            _row(market="player_rush_attempts"),
            _row(over_odds=""),
        ],
    )
    found = props.read_quotes(tmp_path, "2025", frozenset({1}))
    assert [q.book for q in found] == ["fanduel"]
    assert found[0].value == pytest.approx(60.5)
    assert found[0].snapshot == datetime(2025, 9, 7, 12, tzinfo=UTC).timestamp()
    with pytest.raises(SystemExit, match=r"no 2025 quotes for weeks \[3\]"):
        props.read_quotes(tmp_path, "2025", frozenset({1, 3}))
    _write(tmp_path / "a.csv", [_row(snapshot_time="2025-09-07T12:00:00")])
    with pytest.raises(ValueError, match="time zone"):
        props.read_quotes(tmp_path, "2025", frozenset({1}))
    with pytest.raises(SystemExit, match=r"no \*.csv"):
        props.read_quotes(tmp_path / "none", "2025", frozenset({1}))


def test_weeks_are_named() -> None:
    assert props.parse_weeks("2-4,9") == (2, 3, 4, 9)
    for wrong in ("0-3", "16-18"):
        with pytest.raises(SystemExit):
            props.parse_weeks(wrong)


def test_the_weights_must_cover_the_four_positions(tmp_path: Path) -> None:
    path = tmp_path / "frozen.json"
    four = ("QB", "RB", "WR", "TE")
    good: dict[str, Any] = {
        "cut": dict.fromkeys(four, 0.8),
        "coef": {p: [1, 2, 3, 4] for p in four},
    }
    path.write_text(json.dumps(good))
    assert props.Frozen.read(path).coef[Position.WR] == (1.0, 2.0, 3.0, 4.0)
    for bad in ({**good, "cut": {"QB": 0.8}}, {**good, "coef": {**good["coef"], "QB": [1]}}):
        path.write_text(json.dumps(bad))
        with pytest.raises(SystemExit):
            props.Frozen.read(path)


# ----------------------------------------------------------------------- numbers


class _Reports:
    """Every player's team, and who is out."""

    def __init__(self, teams: Mapping[str, str], out: set[str] | None = None) -> None:
        self.teams = teams
        self.outs = out or set()

    def team(self, player: str, week: int) -> str | None:
        return self.teams.get(player)

    def on_bye(self, player: str, read: int, week: int) -> bool:
        return False

    def roster(self, player: str, week: int) -> None:
        return None

    def report(self, player: str, week: int) -> Any:
        return SimpleNamespace(status="Out") if player in self.outs else None


def _data(quotes: list[props.Quote], reports: Any, **more: Any) -> props.Inputs:
    frozen = props.Frozen(
        dict.fromkeys(props.PRICED, 0.8), dict.fromkeys(props.PRICED, (1.0, 0.0, 1.0, 2.0))
    )
    base: dict[str, Any] = {
        "weeks": (1,),
        "frozen": frozen,
        "quotes": {1: quotes},
        "projections": {1: []},
        "ppr": {1: {"a": 10.0, "b": 10.0, "c": 10.0}},
        "kickoffs": {1: {"AAA": KICK, "BBB": KICK}},
        "gsis": {"g1": "a"},
        "reports": reports,
    }
    return props.Inputs(**(base | more))


def _numbers(data: props.Inputs, league: Mapping[str, float]) -> props.Numbers:
    numbers = props.Numbers.__new__(props.Numbers)
    numbers.data = data
    numbers.positions = dict.fromkeys(league, Position.RB)
    numbers.league = {1: dict(league)}
    numbers.projected = {1: {p: {"rush_yd": 40.0} for p in league}}
    numbers._memo = {}
    return numbers


def test_a_game_without_a_price_keeps_sleepers_number() -> None:
    reports = _Reports({"a": "AAA", "b": "AAA", "c": "BBB"})
    numbers = _numbers(_data([_quote(value=60.0)], reports), {"a": 20.0, "b": 10.0, "c": 10.0})
    found = numbers.priced(1, KICK)
    # a: level 1 + gap 2 + priced 2, twice as much in a league that scores him double
    assert found["a"] == pytest.approx(20.0 + 2 * 5.0)
    assert found["b"] == pytest.approx(11.0)  # same game, no price of his own
    assert found["c"] == 10.0  # his game has none
    assert numbers.priced(1, KICK - 9 * HOUR) == {"a": 20.0, "b": 10.0, "c": 10.0}


def test_the_frozen_rule_to_the_decimal() -> None:
    # level 1, 0.5 per ten Sleeper points, gap counted twice, 3 for having a price
    weights = dict.fromkeys(props.PRICED, (1.0, 0.5, 2.0, 3.0))
    frozen = props.Frozen(dict.fromkeys(props.PRICED, 0.8), weights)
    #        player: (the league's number, the PPR number)
    given = {
        "a": (12.0, 8.0),  # priced
        "b": (12.0, 8.0),
        "high": (30.0, 10.0),  # the league's scoring counts for at most double
        "low": (2.0, 10.0),  # and at least half
        "tiny": (1.8, 0.9),  # under a PPR point it isn't scaled
        "one": (2.0, 1.0),
        "zero": (0.0, 8.0),
        "no_ppr": (5.0, 0.0),
        "kicker": (8.0, 8.0),
    }
    reports = _Reports(dict.fromkeys(given, "AAA"))
    data = _data(
        [_quote(value=60.0)], reports, frozen=frozen, ppr={1: {p: v[1] for p, v in given.items()}}
    )
    numbers = _numbers(data, {p: v[0] for p, v in given.items()})
    numbers.positions = dict(numbers.positions, kicker=Position.K, zero=Position.QB)
    assert numbers.priced(1, KICK) == pytest.approx(
        {
            "a": 12.0 + (1.0 + 0.4 + 2.0 * 2.0 + 3.0) * 1.5,  # gap: 20 yards, 2 points
            "b": 12.0 + 1.4 * 1.5,
            "high": 30.0 + 1.5 * 2.0,
            "low": 2.0 + 1.5 * 0.5,
            "tiny": 1.8 + 1.045,
            "one": 2.0 + 1.05 * 2.0,
            "zero": 0.0,
            "no_ppr": 5.0,
            "kicker": 8.0,
        }
    )


def test_the_dummy_gives_each_correction_to_someone_near() -> None:
    reports = _Reports({p: "AAA" for p in "abcdefgh"})
    names = dict.fromkeys("abcdefgh", 10.0)
    data = _data([_quote(value=140.0)], reports, ppr={1: names})
    numbers = _numbers(data, names)
    real, dealt = numbers.priced(1, KICK), numbers.dealt(1, KICK)
    assert sorted(dealt.values()) == pytest.approx(sorted(real.values()))
    assert dealt != real


# ----------------------------------------------------------------------- lineups


def test_a_player_who_has_played_is_locked_in_or_out() -> None:
    seats = (RosterSlot.RB,)
    positions = [Position.RB, Position.RB]
    early, late = 1.0, 2.0
    # at the early kickoff the first looks better, so he starts and stays
    worth = {early: [10.0, 8.0], late: [1.0, 20.0]}
    assert props.walk(seats, positions, [early, late], worth.__getitem__) == [True, False]
    # sat down at the early kickoff, he can't come back for a late scratch
    worth = {early: [5.0, 8.0], late: [5.0, 0.0]}
    assert props.walk(seats, positions, [early, late], worth.__getitem__) == [False, False]
    # and the late news is read when the late game is set
    worth = {early: [5.0, 8.0], late: [5.0, 9.0]}
    assert props.walk(seats, positions, [early, late], worth.__getitem__) == [False, True]
    assert props.walk(seats, positions, [0.0, 0.0], worth.__getitem__) == [False, False]


def test_a_zeroed_player_nobody_knew_to_be_out_keeps_last_weeks_number() -> None:
    week = props._Week(
        ["a", "b", "c"],
        [5.0, 5.0, 1.0],
        [False, True, False],
        {"a": 7.0, "b": 7.0, "c": 7.0},
        {"a"},
    )
    at = props._valued(lambda time: {}, 1.0, week)
    assert at(2.0) == [8.0, 0.0, 0.0]  # c has kicked off, b is known out


def test_a_game_kicking_off_now_and_a_zero_get_nothing_added() -> None:
    week = props._Week(
        ["own", "other"], [5.0, 5.0], [False, False], {"own": 7.0, "other": 7.0}, {"own"}
    )
    # at its own kickoff a 0 is what is known, and the margin is only for a number
    assert props._valued(lambda time: {}, 1.0, week)(5.0) == [0.0, 0.0]
    assert props._valued(lambda time: {"own": 3.0, "other": 3.0}, 1.0, week)(5.0) == [4.0, 3.0]


# ------------------------------------------------------------------ a whole seat


def _season_inputs(league: Any, stats: Any) -> tuple[props.Inputs, props.Numbers]:
    team = {p: "AAA" for t in league.weeks[0].teams for p in t.players}
    reports = _Reports(team)
    projected = {w: {p: stats.week_points(w).get(p, 0.0) + 1 for p in team} for w in range(1, 15)}
    data = _data(
        [],
        reports,
        weeks=(1, 2, 3),
        ppr=projected,
        kickoffs={w: {"AAA": KICK} for w in range(1, 15)},
    )
    numbers = props.Numbers.__new__(props.Numbers)
    numbers.data = data
    numbers.positions = stats.positions
    numbers.league = projected
    numbers.projected = {w: {} for w in projected}
    numbers._memo = {}
    return data, numbers


def test_a_seats_weeks_are_added_up_for_each_arm() -> None:
    league, stats = made_season("0" * 16)
    _, numbers = _season_inputs(league, stats)
    seat = league.weeks[0].teams[0].roster_id
    row = props.seat_row(league, seat, numbers, lambda s: stats)  # type: ignore[arg-type]
    assert row is not None
    assert [w for w, _ in row["weekly"]] == [1, 2, 3]
    assert set(row["arms"]) == set(props.ARMS)
    # no prices anywhere: the props arm is Sleeper's
    assert row["arms"]["props"] == row["arms"]["sleeper"]
    assert all(gain == 0 for _, gain in row["weekly"])
    assert sum(row["arms"]["sleeper"].values()) > 0


def _rows(gain: float, other: float = 0.0) -> list[dict[str, Any]]:
    def seat(league: int) -> dict[str, Any]:
        base = {f"p{league}": 10.0}
        arms = dict.fromkeys(("own", "sleeper", "sleeper_m1", "props_m1"), base)
        arms["props"] = {**base, f"q{league}": gain}
        arms["dummy"] = {**base, f"r{league}": other}
        starts = {a: {p: 1.0 for p in found} for a, found in arms.items()}
        return {
            "seat": 1,
            "weekly": [[1, gain], [2, gain]],
            "arms": arms,
            "starts": starts,
            "positions": {},
        }

    return [{"league": f"{n:03d}", "seats": [seat(n)]} for n in range(30)]


def test_the_verdict_and_its_dummy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rg, "DRAWS", 100)
    passing = props.text(_rows(1.0), (1, 2), sealed=False)
    assert "VERDICT: PASS. So issue #707 may be built." in passing
    assert "fails, as it must" in passing
    assert "chance to pass" in passing
    assert "chance to pass" not in props.text(_rows(1.0), (1,), sealed=True)
    assert "the lead is closed" in props.text(_rows(-1.0), (1,), sealed=False)
    open_ = [*_rows(5.0)[:2], *_rows(-5.0)[2:4]]
    assert "does not disprove" in props.text(open_, (1,), sealed=False)
    assert "   VERDICT: NOT SHOWN. So the lead is closed (the range ends below +0.3)." in (
        props.text(_rows(-1.0), (1,), sealed=False)
    )
    with pytest.raises(SystemExit, match="no league gave question 6"):
        props.text([{"league": "a", "skipped": "x"}], (1,), sealed=False)


def test_a_passing_dummy_makes_question_6_void(monkeypatch: pytest.MonkeyPatch) -> None:
    """Issue #1839: as in question 7, a broken test decides nothing."""
    monkeypatch.setattr(rg, "DRAWS", 100)
    for gain in (1.0, -1.0):
        for sealed in (False, True):
            void = props.text(_rows(gain, 1.0), (1,), sealed=sealed)
            assert (
                "   VERDICT: VOID. The dummy passed, so this question's test is broken and "
                "decides nothing.\n"
            ) in void
            assert void.count("VERDICT") == 1
            assert "PASSES, so this question's test is broken" in void
            for action in ("PASS.", "NOT SHOWN", "#707", "lead", "So "):
                assert action not in void
    # a dummy that fails leaves every line as it was
    fails, broken = (props.text(_rows(1.0, d), (1,), sealed=False).splitlines() for d in (0.0, 1.0))
    assert len(fails) == len(broken)
    assert [i for i, (a, b) in enumerate(zip(fails, broken, strict=True)) if a != b] == [4, 5]
    assert fails[4] == "   VERDICT: PASS. So issue #707 may be built."
    assert fails[5].endswith(": fails, as it must")
    # a dummy whose range only touches 0 has not passed
    edge = props.text(_rows(1.0, 0.0), (1,), sealed=False)
    assert "VOID" not in edge


def test_a_swaps_range_comes_from_what_is_above_a_starters_usual_points(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(rg, "DRAWS", 400)
    rows = _rows(11.0)
    for row in rows:
        seat = row["seats"][0]
        # one back for another, each scoring a back's usual points
        seat["arms"] = {"a": {f"x{row['league']}": 11.0}, "b": {f"y{row['league']}": 11.0}}
        seat["starts"] = {"a": {f"x{row['league']}": 1.0}, "b": {f"y{row['league']}": 1.0}}
        seat["positions"] = {f"x{row['league']}": "RB", f"y{row['league']}": "RB"}
    assert props._difference(rows, "a", "b").spread == pytest.approx(0.0, abs=1e-9)
    for row in rows:
        row["seats"][0]["positions"] = {}
    assert props._difference(rows, "a", "b").spread > 1


def test_the_schedules_team_codes_are_read_as_ours(tmp_path: Path) -> None:
    games = tmp_path / "games.csv"
    games.write_text(
        "season,game_type,week,gameday,gametime,home_team,away_team\n"
        "2025,REG,1,2025-09-07,13:00,LA,JAX\n"
    )
    assert set(props._kickoffs(games, "2025")[1]) == {"LAR", "JAX"}


def test_a_league_we_cant_score_is_left_out() -> None:
    league, stats = made_season("0" * 16)
    off = stats.week_points(1)
    wrong = league.model_copy(
        update={
            "weeks": tuple(
                w.model_copy(
                    update={
                        "teams": tuple(
                            t.model_copy(
                                update={"player_points": {p: v + 5 for p, v in off.items()}}
                            )
                            for t in w.teams
                        )
                    }
                )
                for w in league.weeks
            )
        }
    )
    assert props.league_rows(wrong, _data([], None), lambda s: stats) == {  # type: ignore[arg-type]
        "skipped": "scoring we can't rebuild"
    }
    assert props.usable(league)
    assert not props.usable(league.model_copy(update={"best_ball": True}))


def _stat_row(week: int, season: str = "2025", category: str = "proj") -> SleeperStatRow:
    stats = {"gp": 1.0, "pts_std": 3.0}
    return SleeperStatRow(player_id="1", week=week, season=season, category=category, stats=stats)


def test_the_numbers_are_loaded_from_the_weeks_named(tmp_path: Path) -> None:
    folder = tmp_path / "proj"
    folder.mkdir()
    for week in (1, 2):
        row = _stat_row(week).model_dump(mode="json", by_alias=True)
        (folder / f"2025-w{week:02d}.json").write_text(json.dumps([row]))
    quotes = tmp_path / "quotes"
    quotes.mkdir()
    _write(quotes / "a.csv", [_row(week="2")])
    frozen = tmp_path / "frozen.json"
    frozen.write_text(
        json.dumps(
            {
                "cut": dict.fromkeys(("QB", "RB", "WR", "TE"), 0.8),
                "coef": {p: [0, 0, 0, 0] for p in ("QB", "RB", "WR", "TE")},
            }
        )
    )
    rosters = tmp_path / "nflverse" / "weekly_rosters"
    rosters.mkdir(parents=True)
    (rosters / "roster_weekly_2025.csv").write_text("gsis_id,sleeper_id\ng1,7.0\n")
    games = tmp_path / "games.csv"
    games.write_text(
        "season,game_type,week,gameday,gametime,home_team,away_team\n"
        "2025,REG,2,2025-09-14,13:00,AAA,BBB\n"
        "2024,REG,2,2024-09-14,13:00,CCC,DDD\n"
    )
    paths = inputs.Paths(tmp_path, tmp_path, tmp_path, tmp_path / "nflverse", games)
    given = {"props": quotes, "projections": folder, "frozen": frozen}
    found = props.load_inputs(paths, "2025", None, weeks="2", **given)  # type: ignore[arg-type]
    assert found.gsis == {"g1": "7"}
    assert found.kickoffs == {
        2: dict.fromkeys(("AAA", "BBB"), datetime(2025, 9, 14, 17, tzinfo=UTC).timestamp())
    }
    assert sorted(found.projections) == [1, 2]
    league, _ = made_season("0" * 16)

    def stats(_: Any) -> Any:
        return SimpleNamespace(positions={})

    built = props.Numbers(found, league, stats)  # type: ignore[arg-type]
    assert built.sleeper(2) == found.ppr[2]
    hashes = props.manifest(quotes, folder, frozen, "2")
    assert hashes["weeks"] == [2]
    (folder / "2025-w02.json").write_text("[]")
    assert props.manifest(quotes, folder, frozen, "2") != hashes
    bad = _stat_row(2, category="stat").model_dump(mode="json", by_alias=True)
    (folder / "2025-w01.json").write_text(json.dumps([bad]))
    with pytest.raises(SystemExit, match="week 1 holds other rows"):
        props.load_inputs(paths, "2025", None, weeks="2", **given)  # type: ignore[arg-type]


# -------------------------------------------------------------------- the whole run

_PRICED = SimpleNamespace(weeks=(1,), quotes={1: [object()]})
"""Stands in for question 6's loaded prices where a test stubs the stage."""


def test_question_6_is_written_after_the_others_and_can_go_alone(
    world: dict[str, inputs.Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def six(o: run.Options, s: Any) -> str:
        calls.append(o.year)
        return "six\n"

    monkeypatch.setattr(run, "props_stage", six)
    monkeypatch.setattr(run, "stages", lambda o, s: "five\n")
    monkeypatch.setattr(run, "_props_manifest", lambda o: {"prices": 1})
    monkeypatch.setattr(run, "_props_inputs", lambda o, s: _PRICED)
    priced = run.PropsPaths(tmp_path, tmp_path, tmp_path / "f", "1")
    options = run.Options(world["2025"], "2025", tmp_path / "out", workers=0, props=priced)
    assert run.run(options) == "five\n\nsix\n"
    assert (tmp_path / "out" / run.REPORT).read_text() == "five\n"
    assert (tmp_path / "out" / run.PROPS_REPORT).read_text() == "six\n"
    alone = replace(options, out=tmp_path / "alone", only_props=True)
    assert run.run(alone) == "six\n"
    assert not (tmp_path / "alone" / run.REPORT).exists()
    with pytest.raises(SystemExit, match="needs --props"):
        run.run(replace(options, props=None, only_props=True))
    assert calls == ["2025", "2025"]


def test_a_run_that_died_in_question_6_goes_on_but_a_finished_one_does_not(
    world: dict[str, inputs.Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def dies(o: run.Options, s: Any) -> str:
        if o.open_seal and o.year == "2026":
            raise KeyboardInterrupt
        return "six\n"

    monkeypatch.setattr(run, "props_stage", dies)
    monkeypatch.setattr(run, "rehearse", lambda o: None)
    monkeypatch.setattr(run, "stages", lambda o, s: "five\n")
    monkeypatch.setattr(run, "_props_manifest", lambda o: {"prices": 1})
    monkeypatch.setattr(run, "_props_inputs", lambda o, s: _PRICED)
    priced = run.PropsPaths(tmp_path, tmp_path, tmp_path / "f", "1")
    options = run.Options(
        world["2026"], "2026", tmp_path / "out", workers=0, open_seal=True,
        freeze="a" * 40, rehearsal=world["2025"], props=priced,
    )  # fmt: skip
    with pytest.raises(KeyboardInterrupt):
        run.run(options)
    monkeypatch.setattr(run, "props_stage", lambda o, s: "six\n")
    assert run.run(options) == "five\n\nsix\n"
    with pytest.raises(SystemExit, match="opened once"):
        run.run(options)
    with pytest.raises(SystemExit, match="opened once"):
        run.run(replace(options, props=None))


def test_a_2026_data_check_reads_no_price(
    world: dict[str, inputs.Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def read(*a: Any, **k: Any) -> Any:
        raise AssertionError("a price file was read")

    # The data check opens the price file to see that it can be read (and says which
    # weeks it covers); nothing is looked up in it, compared or replayed.
    monkeypatch.setattr(props, "league_rows", read)
    monkeypatch.setattr(props, "Numbers", read)
    monkeypatch.setattr(run, "props_stage", read)
    monkeypatch.setattr(run, "_props_inputs", lambda o, s: _PRICED)
    priced = run.PropsPaths(tmp_path, tmp_path, tmp_path / "f", "1")
    options = run.Options(world["2026"], "2026", tmp_path / "out", workers=0, props=priced)
    text = run.run(options)
    assert "Data checks" in text
    assert "question 6's files: found; weeks named 1 to 1 (1 weeks); weeks with a price 1" in text


def test_the_props_rehearsal_does_not_let_a_broken_question_6_open_the_seal(
    world: dict[str, inputs.Paths], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(o: run.Options, s: Any) -> str:
        raise SystemExit("no quotes")

    monkeypatch.setattr(run, "props_stage", broken)
    monkeypatch.setattr(run, "_props_inputs", lambda o, s: _PRICED)
    priced = run.PropsPaths(tmp_path, tmp_path, tmp_path / "f", "1")
    options = run.Options(
        world["2026"], "2026", tmp_path / "out", workers=0, open_seal=True,
        freeze="a" * 40, rehearsal=world["2025"], props=priced, rehearsal_props=priced,
    )  # fmt: skip
    with pytest.raises(SystemExit, match="--only-props later: no quotes"):
        run.run(options)
    with pytest.raises(SystemExit, match="needs --rehearsal-props"):
        run.run(replace(options, rehearsal_props=None))
