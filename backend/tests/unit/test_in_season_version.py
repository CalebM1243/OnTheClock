"""Question 7 of ``backtest in-season`` (docs/IN_SEASON_TEST_2026.md): the replay of the
new waiver version, its inputs, its pass rule, and keeping the other questions safe."""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from ontheclock.backtest.in_season import inputs as season_inputs
from ontheclock.backtest.in_season import props, run
from ontheclock.backtest.in_season import ranges as rg
from ontheclock.backtest.in_season.rows import Rows
from ontheclock.backtest.in_season.version import inputs, lines, replay, report, sunday_props
from ontheclock.backtest.in_season.version import league as lg
from ontheclock.backtest.in_season.version.knowledge import Dealt
from ontheclock.backtest.in_season.version.tables import NEVER, build
from ontheclock.cli import main
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.inseason.seasons import (
    Transaction,
    TransactionStatus,
    TransactionType,
    Week,
    write_seasons,
)
from ontheclock.sealed import in_tune_part, is_left_out
from ontheclock.waivers.replay import ReplayLeague
from tests import version_helpers as made

STAR = made.STAR


@pytest.fixture(scope="module")
def root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("season")
    made.write_season(folder)
    return folder


@pytest.fixture(scope="module")
def season(root: Path) -> lg.Season:
    return made.season(root)


@pytest.fixture(scope="module")
def rows(season: lg.Season) -> dict[str, Any]:
    return lg.league_rows(made.league(), season, lg.Scorings(season))


@pytest.fixture(autouse=True)
def _few_draws(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rg, "DRAWS", 50)


@pytest.fixture(autouse=True)
def _no_espn_row(monkeypatch: pytest.MonkeyPatch) -> None:
    """Issue #795's row has its own tests (test_in_season_espn.py)."""

    def row(options: run.Options, commit: str | None, loaded: Any) -> str:
        (options.out / run.ESPN_REPORT).write_text("")
        return ""

    monkeypatch.setattr(run, "_espn_row", row)


# ------------------------------------------------------------------- the season


def test_who_is_out_who_has_a_bye_and_which_numbers_were_changed(tmp_path: Path) -> None:
    ruled_out, scratched, hurt = "QB1_0", "RB1_1", "WR1_3"
    mate = next(
        p for p, (_, team, _) in made.players().items() if team == made.players()[scratched][1]
        and p != scratched and made.players()[p][0] in ("QB", "WR", "TE")
    )  # fmt: skip
    made.write_season(
        tmp_path,
        statuses={(hurt, 3): "RES"},
        injuries={(ruled_out, 2): "Out", (scratched, 4): "Questionable"},
        projected={(scratched, 4): 0.0},
        missed=frozenset({(scratched, 4)}),
    )
    table = build(
        made.YEAR, tmp_path / "stats", tmp_path / "projections",
        tmp_path / "nflverse", tmp_path / "games.csv",
    )  # fmt: skip
    assert table.known_out[1, table.index[ruled_out]]
    assert table.known_out[2, table.index[hurt]]
    assert not table.known_out[3, table.index[hurt]]
    # a number of 0 for a listed player who then sat was written after the fact,
    # and his teammates' numbers that week may have moved with it
    assert table.tainted[3, table.index[scratched]]
    assert table.tainted[3, table.index[mate]]
    assert not table.tainted[2, table.index[scratched]]
    assert table.kickoffs[0][ruled_out] == table.moments[1].first
    assert table.moments[1].wed < table.moments[1].sun < table.moments[1].first + 1
    assert table.points(1, "QB1_0", {"pass_yd": 0.04, "bonus_rec_qb": 5}) == pytest.approx(17.7)


def test_a_bye_keeps_the_team_and_has_no_kickoff(tmp_path: Path) -> None:
    made.write_season(tmp_path)
    games = (tmp_path / "games.csv").read_text().splitlines()
    name, team = "QB1_0", made.players()["QB1_0"][1]
    kept = [g for g in games if not (g.startswith("2025,REG,5,") and team in g.split(",")[3:5])]
    (tmp_path / "games.csv").write_text("\n".join(kept))
    path = tmp_path / "nflverse" / "weekly_rosters" / "roster_weekly_2025.csv"
    listed = path.read_text().splitlines()
    path.write_text("\n".join(r for r in listed if not r.startswith(f"REG,5,{team},{name},")))
    table = build(
        made.YEAR, tmp_path / "stats", tmp_path / "projections",
        tmp_path / "nflverse", tmp_path / "games.csv",
    )  # fmt: skip
    assert table.team[4, table.index[name]] == team
    assert not table.plays[4, table.index[name]]
    assert table.kickoffs[4][name] == NEVER


def test_missing_season_files_are_named(tmp_path: Path) -> None:
    made.write_season(tmp_path)
    args = (made.YEAR, tmp_path / "stats", tmp_path / "projections", tmp_path / "nflverse")
    (tmp_path / "nflverse" / "injuries" / "injuries_2025.csv").unlink()
    with pytest.raises(SystemExit, match="nflverse fetch"):
        build(*args, tmp_path / "games.csv")
    (tmp_path / "stats" / "2025-w03.json").write_text("{}")
    with pytest.raises(SystemExit, match="not a list"):
        build(*args, tmp_path / "games.csv")
    (tmp_path / "projections" / "2025-w01.json").unlink()
    with pytest.raises(SystemExit, match="missing"):
        build(*args, tmp_path / "games.csv")


# --------------------------------------------------------------------- replay


def test_the_best_lineup_fills_the_tightest_seats_first() -> None:
    seats = (RosterSlot.RB, RosterSlot.FLEX)
    items = [(9.0, "a", Position.WR), (8.0, "b", Position.RB), (7.0, "c", Position.WR)]
    assert replay.pick(seats, items) == {"a", "b"}
    assert replay.pick(seats, [*items, (0.0, "d", Position.RB)]) == {"a", "b"}
    assert replay.pick((RosterSlot.QB,), items) == set()


def _moved(minute: int, kind: TransactionType, **more: Any) -> Transaction:
    status = more.pop("status", TransactionStatus.COMPLETE)
    return Transaction(type=kind, status=status, week=1, processed_min=minute, **more)


def test_the_world_knows_who_held_whom_and_who_waits(season: lg.Season) -> None:
    moments = season.table.moments[1]
    moves = (
        _moved(moments.wed - 10, TransactionType.WAIVER, adds={STAR: 2}, bid=7),
        _moved(moments.wed - 10, TransactionType.WAIVER, adds={STAR: 3}, bid=5,
               status=TransactionStatus.FAILED),
        _moved(moments.sun - 60, TransactionType.FREE_AGENT, drops={STAR: 2}),
    )  # fmt: skip
    league = made.league(settings={"playoff_week_start": 15.0, "waiver_clear_days": 2.0})
    first = league.weeks[0]
    changed = Week(week=1, teams=first.teams, transactions=moves + moves[:1])
    world = replay.World(league.model_copy(update={"weeks": (changed, *league.weeks[1:])}),
                         season.table)  # fmt: skip
    assert STAR not in world.at(moments.wed - 10)
    assert world.at(moments.wed)[STAR] == 2
    assert STAR not in world.at(moments.sun)
    assert STAR in world.waiting(moments.sun)
    assert STAR not in world.waiting(moments.sun + 5 * 1440)
    assert [c[1] for c in world.bids(STAR, 0, moments.wed, seat=2)] == [3]
    assert len(world.claims[STAR]) == 2  # the row read twice counts once
    assert not world.claims_only


def test_a_star_on_the_wire_is_picked_up_and_no_moves_makes_none(rows: dict[str, Any]) -> None:
    seats = rows["seats"]
    assert [s["seat"] for s in seats] == list(range(1, 9))
    for seat in seats:
        assert set(seat["arms"]) == set(lg.ARMS)
        assert seat["moves"][lg.NOTHING] == 0
        assert STAR not in seat["arms"][lg.NOTHING]
        assert STAR not in seat["arms"][lg.REAL]
        assert seat["weeks"] == 14
        for arm, points in seat["arms"].items():
            assert set(points) <= set(seat["starts"][arm])
    # one seat can have him; the first to be replayed does, as every seat is replayed alone
    assert all(STAR in s["arms"][lg.VERSION] for s in seats)
    assert all(s["moves"][lg.VERSION] >= 1 for s in seats)


def test_a_started_player_is_locked_and_cannot_be_dropped(season: lg.Season) -> None:
    league = made.league()
    found = lg.Scorings(season)(league)
    built = ReplayLeague.build(league, found.stats, leg_offset=1)
    seat = replay.Seat(
        season.table, replay.World(league, season.table), built, 1, (1, 2),
        reports=season.reports, lines=season.lines, number=found.number,
    )  # fmt: skip
    roster = set(built.initial[1])
    placed = seat.lineup(1, roster)
    locked = seat._locked(placed)
    assert set(locked) == placed
    assert len(locked) == 8
    free, _ = seat.free(1, "sun")
    assert STAR in free  # his game is at 1 PM, the look at noon
    assert not free & set(made.team_drafted(2))


def test_a_league_the_replay_cannot_run_says_why(season: lg.Season) -> None:
    good = made.league()
    assert good.draft is not None
    scorings = lg.Scorings(season)
    cases: list[tuple[dict[str, Any], str]] = [
        ({"kind": "dynasty"}, "not a redraft"),
        ({"roster_positions": (*made.ROSTER, "IDP_FLEX")}, "slot"),
        ({"draft": good.draft.model_copy(update={"type": "auction"})}, "snake"),
        ({"teams": 16}, "size"),
        ({"settings": {"playoff_week_start": 15.0, "start_week": 2.0}}, "late"),
        ({"settings": {"playoff_week_start": 12.0}}, "playoff format"),
        ({"weeks": good.weeks[:10]}, "weeks missing"),
        ({"scoring": {"rec_yd": 3.0}}, "points don't match"),
    ]
    for change, why in cases:
        found = lg.league_rows(good.model_copy(update=change), season, scorings)
        assert why in found["skipped"], change
    picks = good.draft.picks
    kept = good.draft.model_copy(
        update={"picks": (picks[0].model_copy(update={"is_keeper": True}), *picks[1:])}
    )
    assert (
        "keepers"
        in lg.league_rows(good.model_copy(update={"draft": kept}), season, scorings)["skipped"]
    )
    twice = good.draft.model_copy(update={"picks": (*picks, picks[0])})
    assert "incomplete" in lg.unfit(good.model_copy(update={"draft": twice}), made.YEAR)  # type: ignore[operator]
    idle = good.weeks[0]
    idle = Week(
        week=1,
        teams=tuple(t.model_copy(update={"starters": ("0",)}) for t in idle.teams),
        transactions=idle.transactions,
    )
    assert lg.unfit(good.model_copy(update={"weeks": (idle, *good.weeks[1:])}), made.YEAR)
    stats = lg.Scorings(season)(good).stats
    assert lg.replayable(good, season, stats)
    assert not lg.replayable(good.model_copy(update={"teams": 16}), season, stats)
    assert not lg.replayable(good.model_copy(update={"scoring": {"rec_yd": 3.0}}), season, stats)


def test_only_competitive_managers_count(season: lg.Season) -> None:
    league = made.league()
    stats = lg.Scorings(season)(league).stats
    initial: dict[int, set[str]] = {t: set() for t in range(1, 9)}
    assert lg.competitive(league, season, stats, initial) == list(range(1, 9))
    quiet = tuple(Week(week=w.week, teams=w.teams) for w in league.weeks)
    assert not lg.competitive(league.model_copy(update={"weeks": quiet}), season, stats, initial)
    orphan = tuple(r.model_copy(update={"owner_hash": None}) for r in league.rosters)
    assert not lg.competitive(league.model_copy(update={"rosters": orphan}), season, stats, initial)
    empty = tuple(
        Week(
            week=w.week,
            teams=tuple(t.model_copy(update={"starters": ()}) for t in w.teams),
            transactions=w.transactions,
        )
        for w in league.weeks
    )
    assert not lg.competitive(league.model_copy(update={"weeks": empty}), season, stats, initial)


def test_the_sunday_look_reads_the_number_and_the_own_one_never_does(season: lg.Season) -> None:
    found = lg.Scorings(season)(made.league())
    player = "QB1_0"
    assert found.sun.number(player, 3) == pytest.approx(found.number[3][player])
    assert found.own.number(player, 3) is None
    assert found.wed.expected(player, 3) == pytest.approx(
        found.wed.weekly.plays(player, 3) * found.wed.form(player, 3)
    )
    assert found.sun.outlook(player, 3, 3) == found.sun.expected(player, 3)
    assert found.sun.outlook(player, 4, 3) > 0
    assert found.sun.per_game(player, 3) > 0


def test_the_forecast_replaces_wednesdays_numbers_in_the_leagues_scoring(
    season: lg.Season,
) -> None:
    found = lg.Scorings(season)(made.league())
    new, player = found.new, "RB2_1"
    given = season.forecast.new[player, 3, 1]
    assert new.outlook(player, 4, 3) == pytest.approx(given * new.scale(player, 3))
    assert new.expected(player, 3) == new.outlook(player, 3, 3)
    # past the four weeks forecast, today's estimate moved by the forecast's ratio
    assert new.outlook(player, 9, 3) == pytest.approx(
        found.wed.outlook(player, 9, 3) * new.ratio(player, 3)
    )
    assert new.per_game(player, 3) == pytest.approx(
        found.wed.per_game(player, 3) * new.ratio(player, 3)
    )
    assert new.ratio("nobody", 3) == 1.0


def test_the_dummy_reads_another_players_numbers_but_its_own_kickoff(season: lg.Season) -> None:
    found = lg.Scorings(season)(made.league())
    dealt = Dealt(found.sun, found.sun.started, found.stats)
    swapped = [p for p, q in dealt._swaps.items() if p != q]
    assert swapped
    name = swapped[0]
    assert dealt.per_game(name, 3) == found.sun.per_game(dealt._swaps[name], 3)
    assert dealt.expected(name, 3) == found.sun.expected(dealt._swaps[name], 3)
    assert dealt.outlook(name, 3, 3) == dealt.expected(name, 3)
    assert dealt.outlook(name, 5, 3) == found.sun.outlook(dealt._swaps[name], 5, 3)
    assert Dealt(found.sun, lambda p, w: True, found.stats).expected(name, 3) == 0.0


@pytest.mark.timeout(90)  # replays a whole league: 26 s seen on a busy runner
def test_a_claim_loses_to_a_higher_bid_and_a_drop_frees_a_seat(season: lg.Season) -> None:
    """A FAAB league where a rival bids the whole budget on the star every week."""
    league = made.league(
        settings={"playoff_week_start": 15.0, "waiver_type": 2.0, "waiver_budget": 100.0}
    )
    weeks = []
    for week in league.weeks:
        wed = season.table.moments[week.week].wed
        outbid = _moved(wed - 5, TransactionType.WAIVER, adds={STAR: 2}, bid=100,
                        status=TransactionStatus.FAILED)  # fmt: skip
        weeks.append(Week(week=week.week, teams=week.teams,
                          transactions=(*week.transactions, outbid)))  # fmt: skip
    rows = lg.league_rows(
        league.model_copy(update={"weeks": tuple(weeks)}), season, lg.Scorings(season)
    )
    one = next(s for s in rows["seats"] if s["seat"] == 1)
    assert STAR not in one["arms"][lg.WED]  # never outbids a bid of the whole budget
    assert one["bids"]


# --------------------------------------------------------------------- report


def _seat(n: int, gain: dict[str, float]) -> dict[str, Any]:
    """A seat starting one player an arm, scoring 100 plus the arm's gain."""
    arms = {arm: {f"p{n}": 100.0 + gain.get(arm, 0.0)} for arm in lg.ARMS}
    return {
        "seat": n,
        "weeks": 10,
        "arms": arms,
        "starts": {arm: {f"p{n}": 10} for arm in lg.ARMS},
        "positions": {f"p{n}": "RB"},
        "moves": {arm: 2 for arm in lg.ARMS if arm != lg.REAL},
        "bids": False,
    }


def _made_rows(gain: dict[str, float], count: int = 40, noise: float = 0.1) -> list[dict[str, Any]]:
    rng = np.random.default_rng(1)
    return [
        {
            "league": f"{n:016x}",
            "seats": [_seat(n, {a: g + rng.normal(0, noise) for a, g in gain.items()})],
        }
        for n in range(count)
    ]


def test_the_second_step_is_judged_only_after_a_pass() -> None:
    passed = _made_rows({lg.VERSION: 3.0, lg.SUN: 2.0, lg.OWN: 1.0, lg.REAL: 1.0, lg.LIVE: 3.0})
    text = report.text(passed, own_numbers=False, sealed=True)
    assert "VERDICT: PASS. So the docs may say" in text
    assert "second step, the version minus the plain Sunday look" in text
    assert (
        "VERDICT: PASS: the lower floor and the forecast together held (the forecast alone is not"
        " judged)"
    ) in text
    assert "held too" not in text
    assert "file an issue" in text
    assert "sealed leagues" in text
    assert "dummy: " in text
    assert "fails, as it must" in text

    missed = _made_rows({lg.VERSION: 0.0, lg.SUN: 2.0, lg.DUMMY: -4.0})
    text = report.text(missed, own_numbers=False, sealed=False)
    assert "NOT SHOWN, and the top of the range is below +1.6" in text
    assert "second step" not in text
    assert "not judged, SUN+both minus the plain Sunday look" in text

    wide = _made_rows({lg.VERSION: 0.0}, 2)
    for i, row in enumerate(wide):
        row["seats"][0]["arms"][lg.VERSION] = {f"p{i}": 100.0 + (-20.0 if i else 25.0)}
    assert "the version stays on until 2027's check" in report.text(
        wide, own_numbers=False, sealed=False
    )


def test_what_the_forecast_adds_is_printed_whatever_the_verdict() -> None:
    """Issue #1845: reported only; the steps and the dummy read the arms they read before."""
    line = "   the version minus the same without the forecast: "
    for gains in (
        {lg.VERSION: 3.0, lg.SUN: 2.0, lg.NO_FORECAST: 2.5},  # passes
        {lg.VERSION: 0.0, lg.SUN: 2.0, lg.NO_FORECAST: -0.5, lg.DUMMY: -4.0},  # misses
        {lg.VERSION: 3.0, lg.DUMMY: 3.0, lg.NO_FORECAST: 2.5},  # void
    ):
        for own in (False, True):
            text = report.text(_made_rows(gains, noise=0.0), own_numbers=own, sealed=True)
            assert text.splitlines()[-1].startswith(line + "+0.50 ")
            assert text.count("without the forecast") == 1
    # the arm decides nothing: the verdict is the same whatever it scores
    base = {lg.VERSION: 3.0, lg.SUN: 2.0}
    texts = [
        report.text(
            _made_rows(base | {lg.NO_FORECAST: g}, noise=0.0), own_numbers=False, sealed=True
        )
        for g in (-50.0, 50.0)
    ]
    assert texts[0].splitlines()[:-1] == texts[1].splitlines()[:-1]
    found = [
        report.judge(report.seats(_made_rows(base | {lg.NO_FORECAST: g})), own_numbers=False)
        for g in (-50.0, 50.0)
    ]
    for step in ("first", "second", "dummy"):
        one, other = getattr(found[0], step), getattr(found[1], step)
        assert (one.value, one.low, one.high) == pytest.approx((other.value, other.low, other.high))
    assert found[0].passed is found[1].passed
    # rows saved before the arm existed still make a report
    old = _made_rows(base, 3)
    for row in old:
        for saved in ("arms", "starts", "moves"):
            del row["seats"][0][saved][lg.NO_FORECAST]
    assert (line + "not given") in report.text(old, own_numbers=False, sealed=False)


def test_the_reported_only_arm_moves_no_other_line_of_the_report() -> None:
    """The ranges count each start above an average start at the position, over every arm.
    So one more arm would shift every range a little (seen on 2025 leagues: the second
    step's low end +0.33 became +0.31). It is left out of all lines but its own."""
    gains = {lg.VERSION: 3.0, lg.SUN: 2.0, lg.OWN: 1.0, lg.REAL: 1.0, lg.DUMMY: -2.0}

    def made() -> list[dict[str, Any]]:
        found = _made_rows(gains, noise=1.0)
        for n, row in enumerate(found):  # the version starts another player than the rest
            seat = row["seats"][0]
            seat["arms"][lg.VERSION] = {f"v{n}": seat["arms"][lg.VERSION][f"p{n}"]}
            seat["starts"][lg.VERSION] = {f"v{n}": 10}
            seat["positions"][f"v{n}"] = "RB"
        return found

    without = made()
    for row in without:
        for saved in ("arms", "starts", "moves"):
            del row["seats"][0][saved][lg.NO_FORECAST]
    with_arm = made()
    for n, row in enumerate(with_arm):
        seat = row["seats"][0]
        # in every other league the arm starts a far weaker player of its own
        if n % 2:
            seat["arms"][lg.NO_FORECAST] = {f"only{n}": 20.0 + n}
            seat["starts"][lg.NO_FORECAST] = {f"only{n}": 10}
            seat["positions"] = {f"only{n}": "RB", **seat["positions"]}
    before = report.text(without, own_numbers=False, sealed=False).splitlines()
    after = report.text(with_arm, own_numbers=False, sealed=False).splitlines()
    assert before[-1].endswith("without the forecast: not given")
    assert "without the forecast: " in after[-1]
    assert "not given" not in after[-1]
    assert before[:-1] == after[:-1]
    for own in (False, True):
        one = report.judge(report.seats(without), own_numbers=own)
        other = report.judge(report.seats(with_arm, leave_out=lg.NO_FORECAST), own_numbers=own)
        assert one == other
    # all seats and their other arms are still there
    kept = report.seats(with_arm, leave_out=lg.NO_FORECAST)
    assert len(kept.results) == len(with_arm)
    assert all(lg.NO_FORECAST not in r.seasons for r in kept.results)
    assert all(not any(p.startswith("only") for p in r.positions) for r in kept.results)
    assert any(p.startswith("only") for r in report.seats(with_arm).results for p in r.positions)


def test_the_no_forecast_arm_is_the_version_on_wednesdays_plain_numbers(
    season: lg.Season, rows: dict[str, Any]
) -> None:
    found = lg.Scorings(season)(made.league())
    by_name = {v.name: v for v in lg.versions(found, season)}
    names = [v.name for v in lg.versions(found, season)]
    assert names[-1] == lg.NO_FORECAST  # last, so the arms before it are replayed as before
    assert lg.ARMS[-1] == lg.NO_FORECAST
    arm, version, plain = by_name[lg.NO_FORECAST], by_name[lg.VERSION], by_name[lg.SUN]
    assert arm.helper == version.helper == lg.NEW
    assert arm.wed is plain.wed is found.wed  # no forecast
    assert arm.sun is version.sun is found.sun
    for seat in rows["seats"]:
        assert lg.NO_FORECAST in seat["arms"]
        assert lg.NO_FORECAST in seat["moves"]


def test_a_failed_leak_check_judges_the_version_without_sleepers_number() -> None:
    found = _made_rows({lg.VERSION: 5.0, lg.OWN: 0.0, lg.SUN: 0.0})
    text = report.text(found, own_numbers=True, sealed=False)
    assert "first step, own SUN+both minus Wednesday only:" in text
    assert "NOT SHOWN" in text
    assert "the version minus Wednesday only" not in text
    good = _made_rows({lg.OWN: 3.0})
    text = report.text(good, own_numbers=True, sealed=False)
    assert "reported only, own SUN+both minus the plain Sunday look" in text
    assert "second step" not in text


def test_nothing_to_add_up_is_no_report_and_a_missing_arm_is_said() -> None:
    assert math.isnan(report.difference(report.seats([]), lg.VERSION, lg.WED).value)
    with pytest.raises(SystemExit, match="no league had a competitive seat"):
        report.text([{"league": "a", "skipped": "size"}], own_numbers=False, sealed=False)
    bare = _made_rows({lg.VERSION: 3.0}, 3)
    for row in bare:
        del row["seats"][0]["arms"][lg.LIVE]
    assert "not given" in report.text(bare, own_numbers=False, sealed=False)


def test_every_competitive_seat_counts_however_the_league_scores() -> None:
    rows = _made_rows({}, 2)
    rows[0]["seats"][0]["arms"][lg.REAL] = {"p0": 900.0}
    assert len(report.seats(rows).results) == 2


def test_the_lines_allow_for_the_replays_small_lean() -> None:
    """Issues #834 and #1868: the first step passes only above +0.5, the second above +0.2,
    an issue about the real manager only above +0.5; the dummy keeps 0."""
    assert report.FIRST_STEP_ABOVE == 0.5
    assert report.SECOND_STEP_ABOVE == 0.2
    assert report.REAL_MANAGER_ABOVE == 0.5
    assert report.DUMMY_ABOVE == 0.0
    assert report.KEEP_ABOVE == 1.6


def test_each_step_reads_its_own_two_arms() -> None:
    gains = {lg.VERSION: 5.0, lg.SUN: 2.0, lg.DUMMY: -7.0, lg.REAL: 1.0, lg.OWN: 3.0}
    found = report.judge(report.seats(_made_rows(gains, noise=0.0)), own_numbers=False)
    assert found.first.value == pytest.approx(5.0)
    assert found.second.value == pytest.approx(3.0)
    assert found.dummy.value == pytest.approx(-7.0)
    own = report.judge(report.seats(_made_rows(gains, noise=0.0)), own_numbers=True)
    assert own.first.value == pytest.approx(3.0)
    assert own.second.value == pytest.approx(1.0)
    text = report.text(_made_rows(gains, noise=0.0), own_numbers=False, sealed=False)
    assert "SUN+both minus the real manager: +4.00" in text
    assert "SUN+both minus no moves: +5.00" in text
    assert "without any Sleeper number, minus Wednesday only: +3.00" in text


def _estimate(low: float = 1.0, high: float = 2.0) -> rg.Estimate:
    return rg.Estimate(1.0, low, high, 0.5)


@pytest.mark.parametrize(
    ("changed", "says", "not_said"),
    [
        ({"first": (0.0, 3.0)}, "VERDICT: NOT SHOWN. So", "VERDICT: PASS"),
        ({"first": (0.4, 3.0)}, "VERDICT: NOT SHOWN. So", "VERDICT: PASS"),  # passed until #1868
        ({"first": (0.5, 3.0)}, "VERDICT: NOT SHOWN. So", "VERDICT: PASS"),
        ({"first": (0.51, 3.0)}, "VERDICT: PASS. So", "NOT SHOWN"),
        ({"first": (0.6, 3.0)}, "VERDICT: PASS. So", "NOT SHOWN"),
        ({"first": (-1.0, 1.6)}, "the version stays on", "below +1.6"),
        ({"first": (-1.0, 1.59)}, "below +1.6", "the version stays on"),
        ({"second": (0.0, 3.0)}, "not shown, and nothing changes", "together held"),
        ({"second": (0.15, 3.0)}, "not shown, and nothing changes", "together held"),
        ({"second": (0.2, 3.0)}, "not shown, and nothing changes", "together held"),
        ({"second": (0.21, 3.0)}, "forecast together held", "nothing changes"),
        ({"second": (0.25, 3.0)}, "forecast together held", "nothing changes"),
        ({"real": (0.0, 3.0)}, "minus the real manager", "file an issue"),
        ({"real": (0.4, 3.0)}, "minus the real manager", "file an issue"),
        ({"real": (0.5, 3.0)}, "minus the real manager", "file an issue"),
        ({"real": (0.51, 3.0)}, "above +0.5: file an issue", "VOID"),
        ({"dummy": (0.0, 3.0)}, "fails, as it must", "VOID"),
        ({"dummy": (0.01, 3.0)}, "VERDICT: VOID", "docs may say"),
    ],
)
def test_the_lines_that_decide(
    monkeypatch: pytest.MonkeyPatch,
    changed: dict[str, tuple[float, float]],
    says: str,
    not_said: str,
) -> None:
    pairs = {
        (lg.VERSION, lg.WED): "first",
        (lg.VERSION, lg.SUN): "second",
        (lg.DUMMY, lg.WED): "dummy",
        (lg.VERSION, lg.REAL): "real",
    }
    usual = {"first": (1.0, 2.0), "second": (1.0, 2.0), "dummy": (-2.0, -1.0), "real": (-1.0, 1.0)}
    held = usual | changed

    def given(_: Any, first: str, second: str) -> rg.Estimate:
        return _estimate(*held.get(pairs.get((first, second), ""), (1.0, 2.0)))

    monkeypatch.setattr(report, "difference", given)
    text = report.text(_made_rows({}, 2), own_numbers=False, sealed=False)
    assert says in text
    assert not_said not in text


def test_the_verdict_itself_moves_with_the_lines() -> None:
    """Issue #1868: `passed` and `second_judged` at the new lines."""

    def verdict(first: float, arm: str = lg.VERSION) -> report.Verdict:
        return report.Verdict(arm, _estimate(first, 3.0), _estimate(), _estimate(-2.0, -1.0))

    assert not verdict(0.4).passed
    assert not verdict(0.5).passed
    assert verdict(0.6).passed
    assert verdict(0.6).second_judged
    assert not verdict(0.4).second_judged
    assert not verdict(0.6, lg.OWN).second_judged
    void = report.Verdict(lg.VERSION, _estimate(0.6, 3.0), _estimate(), _estimate(0.01, 1.0))
    assert not void.passed


def test_the_printed_chance_to_pass_is_the_chance_above_the_new_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = rg.Estimate(1.0, 0.5, 1.5, 0.3)
    at_line = f"{first.chance_above(report.FIRST_STEP_ABOVE):.0%}"
    at_zero = f"{first.chance_above(0.0):.0%}"
    assert at_line != at_zero

    def given(_: Any, a: str, b: str) -> rg.Estimate:
        return first if (a, b) == (lg.VERSION, lg.WED) else _estimate(-2.0, -1.0)

    monkeypatch.setattr(report, "difference", given)
    text = report.text(_made_rows({}, 2), own_numbers=False, sealed=False)
    assert f"chance to pass on a season like this: {at_line}" in text
    assert f"chance to pass on a season like this: {at_zero}" not in text


# --------------------------------------------------------------------- inputs


def test_the_forecast_and_lines_are_checked(tmp_path: Path) -> None:
    forecast = made.forecast_file(tmp_path / "forecast.csv")
    good = inputs.read_forecast(forecast)
    assert good.new["RB2_1", 3, 1] > 0
    head, first, *rest = forecast.read_text().splitlines()
    for text, why in [
        ("\n".join([head, first, first, *rest]), "repeats"),
        ("\n".join([head, "a,2,7,1,1"]), "out of range"),
        ("\n".join([head, "a,2,1,nan,1"]), "out of range"),
        ("\n".join([head, "a,x,1,1,1"]), "without"),
        ("\n".join([head, first]), "no rows for weeks"),
    ]:
        forecast.write_text(text)
        with pytest.raises(SystemExit, match=why):
            inputs.read_forecast(forecast)
    with pytest.raises(SystemExit, match="no file"):
        inputs.read_forecast(tmp_path / "none.csv")
    path = made.lines_file(tmp_path / "lines.json")
    assert inputs.read_lines(path, "2025")[5, "sun"]
    with pytest.raises(SystemExit, match="not the 2026"):
        inputs.read_lines(path, "2026")
    data = json.loads(path.read_text())
    del data["weeks"]["9"]["sun"]
    path.write_text(json.dumps(data))
    with pytest.raises(SystemExit, match="week 9 has no whole slate at 'sun'"):
        inputs.read_lines(path, "2025")


def _version_paths(root: Path) -> inputs.VersionPaths:
    return inputs.VersionPaths(
        root / "projections",
        made.lines_file(root / "lines.json"),
        made.forecast_file(root / "forecast.csv"),
    )


def test_the_files_are_read_and_fingerprinted(root: Path) -> None:
    given = _version_paths(root)
    loaded = season_inputs.Season(
        "2025",
        made.season(root).weekly,
        made.season(root).preseason,
        made.reports(),
        {},
    )
    paths = season_inputs.Paths(root, root / "stats", root / "preseason.json",
                                root / "nflverse", root / "games.csv")  # fmt: skip
    found = inputs.load_version(paths, loaded, replace(given, live_forecast=given.forecast))
    assert found.weights == season_inputs.FIT_2025_WEIGHTS
    assert found.live is not None
    assert len(found.lines) == 34
    held = inputs.manifest(replace(given, live_forecast=given.forecast))
    assert len(held["forecast"]) == 64  # type: ignore[arg-type]
    assert held["own_numbers"] is False
    assert len(held["weekly_projections"]) == 17  # type: ignore[arg-type]
    with pytest.raises(SystemExit, match="no folder"):
        inputs.load_version(replace(paths, nflverse=root / "none"), loaded, given)
    other = replace(loaded, year="2026")
    with pytest.raises(SystemExit, match="missing"):
        inputs.load_version(paths, other, given)


# --------------------------------------------------------------- the command


def _shut() -> str:
    """A league outside the tune part that no other season's test keeps back."""
    return next(
        h
        for n in range(100)
        if not in_tune_part(_Draft(h := f"{n:016x}")) and not is_left_out("2025", h)
    )


class _Draft:
    def __init__(self, name: str) -> None:
        self.draft_hash = name


def _open() -> list[str]:
    return [h for n in range(200) if in_tune_part(_Draft(h := f"{n:016x}"))][:2]


def _options(root: Path, out: Path, season: lg.Season, **more: Any) -> run.Options:
    crawl = out.parent / "crawl"
    write_seasons(crawl, [made.league(h) for h in [*_open(), _shut()]])
    paths = season_inputs.Paths(
        crawl, root / "stats", root / "preseason.json", root / "nflverse", root / "games.csv"
    )
    return run.Options(paths, "2025", out, workers=0, version=_version_paths(root), **more)


_PRICED = SimpleNamespace(weeks=(1,), quotes={1: [object()]})
"""Stands in for question 6's loaded prices where a test stubs the stage."""


@pytest.fixture
def _loaded(monkeypatch: pytest.MonkeyPatch, season: lg.Season) -> None:
    held = season_inputs.Season("2025", season.weekly, season.preseason, season.reports, {})
    monkeypatch.setattr(run, "load", lambda paths, year: held)
    monkeypatch.setattr(inputs, "load_version", lambda *a: season)


@pytest.mark.usefixtures("_loaded")
def test_question_7_alone_reads_the_first_leagues_by_hash(
    root: Path, season: lg.Season, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    text = run.run(_options(root, out, season, only_version=True, limit=1))
    saved = [json.loads(x) for x in (out / "version.jsonl").read_text().splitlines()]
    assert [r["league"] for r in saved] == [sorted(_open())[0]]
    assert text.startswith("7. Does the new waiver version")
    assert "SHA-256 of the forecast" in text
    assert (out / run.VERSION_REPORT).read_text() == text
    assert not (out / run.REPORT).exists()
    assert json.loads((out / "run-q7.json").read_text())["season"] == "2025"


def test_the_choice_is_the_first_thousand_the_replay_can_run(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run.VERSION_LEAGUES == 1000
    first, second = sorted(_open())
    options = _options(root, tmp_path / "out", season, limit=1)
    shutil.rmtree(options.paths.seasons)
    write_seasons(options.paths.seasons, [made.league(first, teams=16), made.league(second)])
    assert run._version_choice(options, season) == {second}


@pytest.mark.usefixtures("_loaded")
def test_an_only_flag_leaves_the_other_part_out(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[str] = []

    def part(name: str) -> Any:
        def stage(o: run.Options, s: Any) -> str:
            ran.append(name)
            return f"{name}\n"

        return stage

    for name, stage in (("five", "stages"), ("six", "props_stage"), ("seven", "version_stage")):
        monkeypatch.setattr(run, stage, part(name))
    monkeypatch.setattr(run, "sunday_stage", part("row"))
    monkeypatch.setattr(run, "_props_manifest", lambda o: {"prices": 1})
    monkeypatch.setattr(run, "_props_inputs", lambda o, s: _PRICED)
    priced = run.PropsPaths(tmp_path, tmp_path, tmp_path / "f", "3")
    options = _options(root, tmp_path / "a", season, props=priced)
    run.run(replace(options, only_version=True))
    assert ran == ["seven", "row"]
    ran.clear()
    run.run(replace(options, out=tmp_path / "b", only_props=True))
    assert ran == ["six", "row"]


@pytest.mark.usefixtures("_loaded")
def test_a_failure_in_question_7_leaves_the_others_done(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    monkeypatch.setattr(run, "stages", lambda options, loaded: "1. five\n")

    def broken(*a: Any) -> Any:
        raise SystemExit("--forecast: no rows")

    monkeypatch.setattr(inputs, "load_version", broken)
    options = _options(root, out, season)
    text = run.run(options)
    assert "1. five" in text
    assert "7. DID NOT RUN: --forecast: no rows" in text
    assert (out / run.REPORT).read_text() == "1. five\n"
    assert not (out / run.VERSION_REPORT).exists()
    with pytest.raises(SystemExit, match="no rows"):
        run.run(replace(options, only_version=True))


@pytest.mark.usefixtures("_loaded")
def test_question_7_runs_later_after_the_five_and_then_no_more(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    monkeypatch.setattr(run, "stages", lambda options, loaded: "1. five\n")
    monkeypatch.setattr(run, "check_frozen", lambda freeze: freeze)
    monkeypatch.setattr(run, "rehearse", lambda options: None)
    monkeypatch.setattr(run, "ONE_LOOK_SEASONS", frozenset({"2025"}))
    options = _options(root, out, season, open_seal=True, freeze="a" * 40)
    run.run(replace(options, version=None))
    with pytest.raises(SystemExit, match="opened once"):
        run.run(replace(options, version=None))
    seventh = run.run(replace(options, only_version=True))
    assert "sealed leagues" in seventh
    saved = (out / "version.jsonl").read_text().splitlines()
    assert [json.loads(x)["league"] for x in saved] == [_shut()]
    for again in (replace(options, only_version=True), options):
        with pytest.raises(SystemExit, match="opened once"):
            run.run(again)


def test_an_unopened_2026_run_never_reaches_question_7(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "load", lambda paths, year: None)
    monkeypatch.setattr(run, "data_checks", lambda paths, loaded: "data checks")

    def never(*a: Any) -> Any:
        raise AssertionError("question 7 played before the seal was opened")

    monkeypatch.setattr(inputs, "load_version", lambda *a: season)  # read, not played
    monkeypatch.setattr(run, "version_stage", never)
    options = replace(_options(root, tmp_path / "out", season), year="2026")
    text = run.run(options)
    assert text.startswith("data checks")
    assert "question 7's files: found" in text


@pytest.mark.usefixtures("_loaded")
def test_the_rehearsal_tries_question_7(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[str, inputs.VersionPaths | None]] = []

    def note(o: run.Options, s: Any) -> str:
        seen.append((o.year, o.version))
        return "7."

    monkeypatch.setattr(run, "version_stage", note)
    options = _options(root, tmp_path / "out", season, only_version=True)
    with pytest.raises(SystemExit, match="--rehearsal"):
        run.rehearse(options)
    assert options.version is not None
    own = replace(options.version, lines=tmp_path / "rehearsal-lines.json")
    given = replace(options, rehearsal=options.paths, rehearsal_version=own)
    with pytest.raises(SystemExit, match="rehearsal-"):
        run.rehearse(replace(given, rehearsal_version=None))
    run.rehearse(given)
    assert seen == [("2025", own)]

    def broken(*a: Any) -> Any:
        raise SystemExit("no lines")

    monkeypatch.setattr(run, "version_stage", broken)
    with pytest.raises(SystemExit, match="only-question-7 later: no lines"):
        run.rehearse(given)


def test_question_7_alone_needs_its_files(root: Path, season: lg.Season, tmp_path: Path) -> None:
    options = _options(root, tmp_path / "out", season)
    with pytest.raises(SystemExit, match="needs question 7's files"):
        run.run(replace(options, version=None, only_version=True))
    with pytest.raises(SystemExit, match="choose one"):
        run.run(replace(options, only_version=True, only_props=True, props=object()))  # type: ignore[arg-type]
    with pytest.raises(SystemExit, match="needs --weekly-projections"):
        run.version_stage(replace(options, version=None), None)  # type: ignore[arg-type]


def test_the_command_takes_question_7s_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from ontheclock.backtest.in_season import cli

    asked: list[run.Options] = []

    def ask(options: run.Options) -> str:
        asked.append(options)
        return "done"

    monkeypatch.setattr(cli, "run", ask)
    base = [
        "backtest", "in-season", "--season", "2026", "--seasons", "s", "--weekly-stats", "w",
        "--projections", "p", "--games", "g", "--out", "o",
    ]  # fmt: skip
    assert main(base) == 0
    assert asked[-1].version is None
    full = [
        *base, "--weekly-projections", "wp", "--lines", "l", "--forecast", "f",
        "--live-forecast", "lf", "--own-numbers", "--only-question-7",
    ]  # fmt: skip
    assert main(full) == 0
    held = asked[-1].version
    assert held is not None
    assert held.own_numbers
    assert held.live_forecast == Path("lf")
    assert asked[-1].only_version
    assert asked[-1].rehearsal_version is None
    assert main([*full, "--rehearsal-lines", "rl", "--rehearsal-forecast", "rf"]) == 0
    assert asked[-1].rehearsal_version is not None
    assert asked[-1].rehearsal_version.lines == Path("rl")
    with pytest.raises(SystemExit, match="question 7 needs"):
        main([*base, "--lines", "l"])
    with pytest.raises(SystemExit, match="question 6 needs"):
        main([*base, "--props", "p"])
    capsys.readouterr()


# ---------------------------------------------------------------------- lines


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, env=env)  # noqa: S603, S607


def _repository(repo: Path) -> None:
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "a@b")
    _git(repo, "config", "user.name", "a")


def _commit(repo: Path, text: str, at: datetime) -> None:
    (repo / "data").mkdir(exist_ok=True)
    (repo / "data" / "games.csv").write_text(text)
    env = os.environ | {"GIT_AUTHOR_DATE": at.isoformat(), "GIT_COMMITTER_DATE": at.isoformat()}
    for args in (["add", "-A"], ["commit", "-qm", "games"]):
        _git(repo, *args, env=env)


def _games(spread: str, opener: date) -> str:
    head = "season,game_type,week,home_team,away_team,gameday,spread_line"
    return "\n".join(
        [head, f"2026,REG,1,A,B,{opener},{spread}", f"2026,REG,2,C,D,{opener},{spread}"]
    )


def test_each_look_reads_the_last_copy_before_it(tmp_path: Path) -> None:
    repo = tmp_path / "nfldata"
    repo.mkdir()
    _repository(repo)
    opener = date(2026, 9, 9)  # a Wednesday: week 1's Thursday is the 10th
    thursday = datetime(2026, 9, 10, tzinfo=UTC)
    _commit(repo, _games("1", opener), thursday - timedelta(days=3))
    _commit(repo, _games("2", opener), thursday - timedelta(hours=16))  # after Wednesday 07:00
    _commit(repo, _games("3", opener), thursday + timedelta(days=2))
    found = lines.build(repo, "2026", now=thursday + timedelta(days=30))
    weeks = found["weeks"]
    assert isinstance(weeks, dict)
    assert weeks["1"]["wed"][0]["spread_line"] == "1"
    assert weeks["1"]["sun"][0]["spread_line"] == "3"
    assert weeks["2"]["wed"][0]["spread_line"] == "3"
    early = lines.build(repo, "2026", now=thursday)
    assert set(early["weeks"]) == {"1"}  # type: ignore[call-overload]
    assert set(early["weeks"]["1"]) == {"wed"}  # type: ignore[index]
    text = lines.write(repo, "2026", tmp_path / "out" / "lines.json")
    assert "lines written" in text


def test_the_lines_builder_says_what_is_wrong(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="git log failed"):
        lines.build(tmp_path, "2026")
    with pytest.raises(SystemExit, match="no week 1"):
        lines.first_thursday([])
    _repository(tmp_path)
    _git(tmp_path, "commit", "-qm", "x", "--allow-empty")
    with pytest.raises(SystemExit, match="no history"):
        lines.build(tmp_path, "2026")


def test_the_lines_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(lines, "write", lambda clone, season, out: f"{season} to {out}")
    args = ["backtest", "in-season-lines", "--nfldata", "n", "--season", "2026", "--out", "o"]
    assert main(args) == 0
    assert "2026 to o" in capsys.readouterr().out


# ----------------------------------------------------- the props row (issue #731)


def _priced(season: lg.Season, player: str, points: float) -> props.Inputs:
    """Question 6's numbers where ``player``'s props add about ``points`` in week 3."""
    frozen = props.Frozen(
        dict.fromkeys(props.PRICED, 0.8), {p: (points, 0.0, 0.0, 0.0) for p in props.PRICED}
    )
    rows = {w: list(season.projections[w]) for w in (1, 2, 3)}
    moment = season.table.moments[3].sun * 60.0
    quote = props.Quote(
        3, "e", "draftkings", "player_rush_yds", "g1", 50.0, True, 0.0, moment + 9e5
    )
    return props.Inputs(
        (3,),
        frozen,
        {3: [quote]},
        rows,
        {w: {player: 10.0} for w in (1, 2, 3)},
        {},
        {"g1": player},
        season.reports,
    )


def test_the_props_move_the_number_only_where_sleeper_shows_one(season: lg.Season) -> None:
    found = lg.Scorings(season)(made.league())
    player = "RB1_1"
    numbers = props.Numbers(_priced(season, player, 4.0), made.league(), lambda _: found.stats)  # type: ignore[arg-type]
    add = sunday_props.correction(numbers)
    noon = season.table.moments[3].sun
    assert add(player, 3, noon) > 0
    assert add(player, 2, noon) == 0.0
    assert add(player, 16, noon) == 0.0  # a week with no quotes and no numbers asked for
    base = numbers.sleeper(3)[player]
    # the frozen rule: 4 points, scaled from PPR (10) to this league's number
    assert add(player, 3, noon) == pytest.approx(4.0 * min(2.0, max(0.5, base / 10.0)))
    look = sunday_props.PricedLook.over(found.sun, add)
    plain = found.sun.number(player, 3)
    assert plain
    assert look.number(player, 3) == pytest.approx(plain + add(player, 3, noon))
    assert look.number(player, 2) == found.sun.number(player, 2)
    own = sunday_props.PricedLook.over(found.own, add)
    assert own.number(player, 3) is None
    low = sunday_props.PricedLook.over(found.sun, lambda *_: -999.0)
    assert low.number(player, 3) == 0.05

    league = made.league()
    built = ReplayLeague.build(league, found.stats, leg_offset=1)
    seat = sunday_props.PricedSeat(
        season.table, replay.World(league, season.table), built, 1, (3,),
        reports=season.reports, lines=season.lines, number=found.number,
    )  # fmt: skip
    seat.add = add
    minute = noon - 60
    assert seat._number(player, 3, minute) == pytest.approx(
        found.number[3][player] + add(player, 3, minute)
    )
    assert seat._number("nobody", 3, minute) == 0.0
    # Sleeper shows none this week, so his last number is read and left uncorrected
    seat.number = {**found.number, 3: {**found.number[3], player: 0.0}}
    seat.add = lambda *_: 5.0
    assert seat._number(player, 3, minute) == pytest.approx(found.number[2][player])


def test_the_props_choose_the_sunday_pickup(season: lg.Season) -> None:
    league, scorings = made.league(), lg.Scorings(season)
    cheap = "freeRB_0"
    rows = sunday_props.league_rows(league, season, scorings, _priced(season, cheap, 40.0))
    both = [cheap in s["arms"][sunday_props.BOTH] for s in rows["seats"]]
    assert all(both)
    assert not any(cheap in s["arms"][sunday_props.LINEUP] for s in rows["seats"])
    # he really scores less than the man he replaces, so the printed row is negative
    text = sunday_props.text([{"league": "a", **rows}], sealed=False)
    assert "points a week: -" in text
    assert "not compared with the research's own" in text


def test_both_sides_of_the_row_are_replayed_and_added_up(season: lg.Season) -> None:
    league = made.league()
    data = _priced(season, STAR, 3.0)
    rows = sunday_props.league_rows(league, season, lg.Scorings(season), data)
    assert set(rows["seats"][0]["arms"]) == {sunday_props.LINEUP, sunday_props.BOTH, lg.REAL}
    text = sunday_props.text([{"league": "a", **rows}], sealed=False)
    assert text.startswith("Reported only (#731)")
    assert "8 competitive seats in 1 tune leagues" in text
    with pytest.raises(SystemExit, match="no league"):
        sunday_props.text([{"league": "a", "skipped": "size"}], sealed=True)


@pytest.mark.usefixtures("_loaded")
def test_the_row_needs_both_sets_of_files_and_stops_nothing(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "stages", lambda o, s: "five\n")
    monkeypatch.setattr(run, "props_stage", lambda o, s: "six\n")
    monkeypatch.setattr(run, "version_stage", lambda o, s: "seven\n")
    monkeypatch.setattr(run, "_props_manifest", lambda o: {"prices": 1})
    monkeypatch.setattr(run, "_props_inputs", lambda o, s: _PRICED)
    priced = run.PropsPaths(tmp_path, tmp_path, tmp_path / "f", "3")
    out = tmp_path / "out"
    options = _options(root, out, season, props=priced)
    monkeypatch.setattr(run, "sunday_stage", lambda o, s: "row\n")
    assert run.run(options) == "five\n\nsix\n\nseven\n\nrow\n"
    assert (out / run.SUNDAY_REPORT).read_text() == "row\n"

    def broken(o: run.Options, s: Any) -> str:
        raise ValueError("bad prices")

    monkeypatch.setattr(run, "sunday_stage", broken)
    other = replace(options, out=tmp_path / "other")
    assert "(#731): DID NOT RUN: bad prices" in run.run(other)
    assert not (other.out / run.SUNDAY_REPORT).exists()
    assert (other.out / run.VERSION_REPORT).exists()
    assert "row" not in run.run(replace(options, out=tmp_path / "none", props=None))
    rehearsal = replace(
        other,
        rehearsal=other.paths,
        rehearsal_props=priced,
        rehearsal_version=other.version,
        only_version=True,
    )
    run.rehearse(rehearsal)  # its failure is logged and goes no further


def test_the_rows_stage_saves_its_leagues(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = season_inputs.Season("2025", season.weekly, season.preseason, season.reports, {})
    monkeypatch.setattr(inputs, "load_version", lambda *a: season)
    monkeypatch.setattr(run, "_props_inputs", lambda o, s: _priced(season, STAR, 3.0))
    priced = run.PropsPaths(tmp_path, tmp_path, tmp_path / "f", "3")
    options = _options(root, tmp_path / "out", season, props=priced, limit=1)
    text = run.sunday_stage(options, held)
    assert "8 competitive seats" in text
    assert len((tmp_path / "out" / "sunday.jsonl").read_text().splitlines()) == 1
    with pytest.raises(SystemExit, match="needs question 6's"):
        run.sunday_stage(replace(options, props=None), held)


# ---------------------------------------- every input is checked before the seal (#843)


def _spied_leagues(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """``sealed`` of every call that asks for leagues, in any module."""
    asked: list[bool] = []
    real = season_inputs.leagues

    def spy(paths: Any, year: str, *, sealed: bool) -> Any:
        asked.append(sealed)
        return real(paths, year, sealed=sealed)

    for module in (run, season_inputs):
        monkeypatch.setattr(module, "leagues", spy)
    return asked


def _frozen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run, "check_frozen", lambda freeze: freeze)
    monkeypatch.setattr(run, "ONE_LOOK_SEASONS", frozenset({"2025"}))


@pytest.mark.usefixtures("_loaded")
@pytest.mark.parametrize(
    ("broken", "message"),
    [
        ("props", "--props: a price on week 99"),
        ("lines", "--lines: not the 2025 season's"),
        ("forecast", "--forecast: no rows for weeks"),
    ],
)
def test_a_bad_file_stops_the_one_look_before_the_rehearsal_and_any_sealed_league(
    root: Path,
    season: lg.Season,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    broken: str,
    message: str,
) -> None:
    asked = _spied_leagues(monkeypatch)
    _frozen(monkeypatch)

    def never(*a: Any) -> Any:
        raise AssertionError("went on after a bad file")

    for name in ("rehearse", "stages", "props_stage", "version_stage"):
        monkeypatch.setattr(run, name, never)

    def bad(*a: Any, **k: Any) -> Any:
        raise SystemExit(message)

    monkeypatch.setattr(run, "_props_inputs", bad if broken == "props" else lambda o, s: _PRICED)
    monkeypatch.setattr(inputs, "load_version", bad if broken != "props" else lambda *a: season)
    priced = run.PropsPaths(tmp_path, tmp_path, tmp_path / "f", "3")
    options = _options(
        root, tmp_path / "out", season, props=priced, open_seal=True, freeze="a" * 40,
        rehearsal=_options(root, tmp_path / "r" / "out", season).paths,
    )  # fmt: skip
    with pytest.raises(SystemExit, match=message):
        run.run(options)
    assert True not in asked  # no sealed league was asked for
    assert not (tmp_path / "out" / "run.json").exists()


@pytest.mark.usefixtures("_loaded")
def test_an_odd_error_in_a_file_names_the_question_and_stops_the_one_look(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _frozen(monkeypatch)
    asked = _spied_leagues(monkeypatch)

    def odd(*a: Any) -> Any:
        raise KeyError("player")

    monkeypatch.setattr(inputs, "load_version", odd)
    options = _options(
        root, tmp_path / "out", season, open_seal=True, freeze="a" * 40,
        rehearsal=_options(root, tmp_path / "r" / "out", season).paths,
    )  # fmt: skip
    with pytest.raises(SystemExit, match="question 7's files: KeyError"):
        run.run(options)
    assert True not in asked


@pytest.mark.usefixtures("_loaded")
def test_the_data_checks_say_which_files_were_found_and_the_weeks_they_cover(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "ONE_LOOK_SEASONS", frozenset({"2025"}))
    monkeypatch.setattr(run, "data_checks", lambda paths, loaded: "data checks\n")
    monkeypatch.setattr(run, "_props_inputs", lambda o, s: _PRICED)
    priced = run.PropsPaths(tmp_path, tmp_path, tmp_path / "f", "3")
    text = run.run(_options(root, tmp_path / "out", season, props=priced))
    assert text.startswith("data checks\n")
    assert "question 6's files: found; weeks named 1 to 1 (1 weeks)" in text
    assert "question 7's files: found; weekly projections of weeks 1 to" in text
    assert "lines of weeks" in text
    assert "forecast of weeks 2 to" in text
    assert not (tmp_path / "out").exists()


def _six_run(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **more: Any
) -> run.Options:
    monkeypatch.setattr(run, "stages", lambda o, s: "five\n")
    monkeypatch.setattr(run, "version_stage", lambda o, s: "seven\n")
    monkeypatch.setattr(run, "sunday_stage", lambda o, s: "row\n")
    monkeypatch.setattr(run, "_props_inputs", lambda o, s: _PRICED)
    priced = run.PropsPaths(tmp_path, tmp_path, tmp_path / "f", "3")
    return _options(root, tmp_path / "out", season, props=priced, **more)


@pytest.mark.usefixtures("_loaded")
def test_a_failure_in_question_6_leaves_the_five_and_goes_on_to_7_and_the_row(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    options = _six_run(root, season, tmp_path, monkeypatch)
    monkeypatch.setattr(run, "_props_manifest", lambda o: {"prices": 1})

    def broken(o: run.Options, s: Any) -> str:
        raise ValueError("a broken price")

    monkeypatch.setattr(run, "props_stage", broken)
    text = run.run(options)
    out = tmp_path / "out"
    assert "6. DID NOT RUN: a broken price. Give --only-props later" in text
    assert "seven\n" in text
    assert "row\n" in text
    assert (out / run.REPORT).read_text() == "five\n"
    assert (out / run.VERSION_REPORT).read_text() == "seven\n"
    assert (out / run.SUNDAY_REPORT).read_text() == "row\n"
    assert not (out / run.PROPS_REPORT).exists()
    with pytest.raises(ValueError, match="a broken price"):
        run.run(replace(options, only_props=True, only_version=False))


@pytest.mark.usefixtures("_loaded")
def test_the_right_file_is_taken_after_a_broken_one_unless_a_row_was_saved(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    options = _six_run(root, season, tmp_path, monkeypatch)
    out = tmp_path / "out"
    files = {"hash": "broken"}
    monkeypatch.setattr(run, "_props_manifest", lambda o: {"prices": files["hash"]})

    def stage(o: run.Options, s: Any) -> str:
        if files["hash"] == "broken":
            raise SystemExit("--props: empty")
        rows = Rows(o.out, "props")
        rows.add("a-league", {"x": 1})
        return "six\n"

    monkeypatch.setattr(run, "props_stage", stage)
    assert "6. DID NOT RUN: --props: empty" in run.run(options)
    assert json.loads((out / "run-props.json").read_text())["inputs"] == {"prices": "broken"}
    files["hash"] = "right"  # the same command, the right file, the same --out
    text = run.run(options)
    assert "six\n" in text
    assert "DID NOT RUN" not in text.split("seven")[0]
    assert (out / run.PROPS_REPORT).read_text() == "six\n"
    assert json.loads((out / "run-props.json").read_text())["inputs"] == {"prices": "right"}
    files["hash"] = "changed"  # a row is saved now: a changed file is refused
    (out / run.PROPS_REPORT).unlink()
    assert "holds rows of another run" in run.run(options)
    assert json.loads((out / "run-props.json").read_text())["inputs"] == {"prices": "right"}


@pytest.mark.usefixtures("_loaded")
def test_a_broken_file_never_writes_the_manifest(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    options = _six_run(root, season, tmp_path, monkeypatch)

    def bad(o: run.Options, s: Any) -> Any:
        raise SystemExit("--props: week 3 has no file")

    monkeypatch.setattr(run, "_props_inputs", bad)
    assert "6. DID NOT RUN: --props: week 3 has no file" in run.run(options)
    assert not (tmp_path / "out" / "run-props.json").exists()
    monkeypatch.setattr(run, "_props_inputs", lambda o, s: _PRICED)
    monkeypatch.setattr(run, "_props_manifest", lambda o: {"prices": 1})
    monkeypatch.setattr(run, "props_stage", lambda o, s: "six\n")
    assert "six\n" in run.run(options)


def test_the_nflverse_tables_must_reach_the_last_week_played(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    weeks = {"injuries": 17, "weekly_rosters": 15}

    class Cache:
        def __init__(self, root: Path) -> None:
            pass

        def rows(self, table: str, season: int) -> Any:
            assert season == 2026
            last = weeks[table]
            yield {"game_type": "POST", "week": "19"}
            yield from ({"game_type": "REG", "week": str(w)} for w in range(1, last + 1))

    monkeypatch.setattr(season_inputs, "Cache", Cache)
    with pytest.raises(SystemExit, match="weekly_rosters table stops at week 15") as caught:
        season_inputs._check_fresh(tmp_path, "2026")
    assert "nflverse fetch" in str(caught.value)
    assert "--force" in str(caught.value)
    weeks["weekly_rosters"], weeks["injuries"] = 17, 15
    with pytest.raises(SystemExit, match="injuries table stops at week 15"):
        season_inputs._check_fresh(tmp_path, "2026")
    weeks["injuries"] = 16  # a fetch from before the last two weeks
    with pytest.raises(SystemExit, match="injuries table stops at week 16"):
        season_inputs._check_fresh(tmp_path, "2026")
    weeks["injuries"] = 17  # reaching 17 is enough
    season_inputs._check_fresh(tmp_path, "2026")
    weeks["injuries"], weeks["weekly_rosters"] = 18, 18  # as the 2025 files have it
    season_inputs._check_fresh(tmp_path, "2026")


def test_loading_a_season_runs_the_freshness_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    row: dict[str, Any] = {"season": "2025", "category": "stat", "week": None, "player_id": "1"}
    row["stats"] = {"pts_ppr": 1.0}
    for week in range(1, 18):
        (tmp_path / f"2025-w{week:02d}.json").write_text(json.dumps([row]))
    (tmp_path / "p.json").write_text(json.dumps([row | {"category": "proj"}]))
    (tmp_path / "g.csv").write_text("season\n")
    write_seasons(tmp_path / "crawl", [made.league()])
    monkeypatch.setattr(season_inputs, "season_lines", lambda rows, year: {1: {}})
    monkeypatch.setattr(season_inputs, "_reports", lambda root, year: "reports")
    paths = season_inputs.Paths(
        tmp_path / "crawl", tmp_path, tmp_path / "p.json", tmp_path, tmp_path / "g.csv"
    )
    checked: list[str] = []
    monkeypatch.setattr(season_inputs, "_check_fresh", lambda root, year: checked.append(year))
    assert str(season_inputs.load(paths, "2025").reports) == "reports"
    assert checked == ["2025"]

    def stale(root: Path, year: str) -> None:
        raise SystemExit("stops at week 15")

    monkeypatch.setattr(season_inputs, "_check_fresh", stale)
    with pytest.raises(SystemExit, match="stops at week 15"):
        season_inputs.load(paths, "2025")
