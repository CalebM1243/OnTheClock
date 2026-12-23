"""Sleeper's weekly number for the week being played (``--week-projections``) and the
lineup check built on it."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ontheclock import cli
from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.backtest.scoring import league_scoring
from ontheclock.inseason.seasons import LeagueKindCode, LeagueSeason, write_seasons
from ontheclock.sealed import in_tune_part, is_sealed
from ontheclock.waivers import reports as rp
from ontheclock.waivers.backtest import _ByLeague
from ontheclock.waivers.knowledge import Knowledge, News
from ontheclock.waivers.lineup_check import DRAWS, LineupReport, TeamLineups, run_lineup_check
from ontheclock.waivers.replay import EMPTY_SLOT, Claim, ReplayLeague, SeatView, replay
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.strategies import SimpleRule
from ontheclock.waivers.week_projections import ThisWeek, describe
from tests.unit.test_waiver_reports import _cache, injury
from tests.waiver_helpers import POSITIONS, WEEKS, base_points, make_season, make_stats

WEEK = 3


def rows(week: int, numbers: Mapping[str, float] | None = None) -> list[SleeperStatRow]:
    """Week ``week``'s projections: everyone's usual points unless ``numbers`` says
    otherwise; a player given 0 is listed with no points, as Sleeper lists an inactive."""
    numbers = numbers or {}
    out = []
    for player, position in POSITIONS.items():
        points = numbers.get(player, base_points(player))
        stats = {"pts_std": points, "rec": 1.0, "gp": 1.0} if points else {"adp_ppr": 50.0}
        out.append(
            {
                "player_id": player,
                "week": week,
                "stats": stats,
                "player": {"position": position.value, "team": "KC"},
            }
        )
    return STAT_ROWS.validate_python(out)


def reports(*out: tuple[str, int]) -> rp.SeasonReports:
    return rp.SeasonReports(
        tuple(
            {p: rp.Report("Out", "D") for p, w in out if w == week} for week in range(1, WEEKS + 1)
        ),
        tuple({} for _ in range(WEEKS)),
        tuple({} for _ in range(WEEKS)),
        tuple(frozenset({"AAA"}) for _ in range(WEEKS)),
        tuple(frozenset() for _ in range(WEEKS)),
        0,
    )


def this_week(
    numbers: Mapping[int, Mapping[str, float]] | None = None,
    *,
    out: tuple[tuple[str, int], ...] = (),
    ppr: float = 0.0,
    claims_read: bool = True,
) -> ThisWeek:
    numbers = numbers or {}
    weekly = [rows(w, numbers.get(w)) for w in range(1, WEEKS + 1)]
    return ThisWeek.build(weekly, league_scoring(ppr), reports(*out), claims_read=claims_read)


def knowing(found: ThisWeek, stats: SeasonStats | None = None) -> Knowledge:
    return Knowledge(stats or make_stats(), this_week=found)


def test_the_week_being_played_reads_the_number_and_later_weeks_do_not() -> None:
    plain = Knowledge(make_stats())
    known = knowing(this_week({WEEK: {"r1": 3.5}}))
    assert known.expected("r1", WEEK) == 3.5
    assert known.outlook("r1", WEEK, WEEK) == 3.5
    assert known.before_sunday().expected("r1", WEEK) == 3.5
    assert known.outlook("r1", WEEKS, WEEK) == plain.outlook("r1", WEEKS, WEEK)
    assert known.per_game("r1", WEEK) == plain.per_game("r1", WEEK)


def test_the_number_is_in_the_leagues_scoring() -> None:
    assert this_week(ppr=0.0).number("r1", 1) == base_points("r1")
    assert this_week(ppr=1.0).number("r1", 1) == base_points("r1") + 1.0


def test_an_inactive_is_not_known_before_the_injury_report() -> None:
    found = this_week({WEEK: {"r1": 0.0}})
    wednesday = knowing(found)
    own = Knowledge(make_stats()).expected("r1", WEEK)
    assert own > 0
    # A claim takes our own estimate; the lineup and the look before Sunday see the 0.
    assert wednesday.expected("r1", WEEK) == own
    assert wednesday.before_sunday().expected("r1", WEEK) == 0.0
    assert found.replaced == {("r1", WEEK)}


def test_claims_never_read_the_kickoff_number_unless_asked() -> None:
    """The number saved at kickoff knows Friday's news, so a claim takes our own
    estimate; the lineup reads the number."""
    found = this_week({WEEK: {"r1": 0.0, "w1": 30.0}}, claims_read=False)
    known = knowing(found)
    plain = Knowledge(make_stats())
    for player in ("r1", "w1"):
        assert known.expected(player, WEEK) == plain.expected(player, WEEK)
        assert known.outlook(player, WEEK, WEEK) == plain.outlook(player, WEEK, WEEK)
    kickoff = known.before_sunday()
    assert kickoff.expected("w1", WEEK) == 30.0
    second_look = kickoff.for_claims()
    assert second_look.expected("w1", WEEK) == plain.expected("w1", WEEK)
    assert not found.replaced
    asked = knowing(this_week({WEEK: {"w1": 30.0}}, claims_read=True))
    assert asked.for_claims() is asked
    assert asked.expected("w1", WEEK) == 30.0
    assert "low side" in describe(set(), claims_read=False)


@pytest.mark.parametrize(("claims_read", "picked"), [(False, "star"), (True, "spare")])
def test_the_second_look_does_not_read_the_kickoff_number(claims_read: bool, picked: str) -> None:
    """Spare's kickoff number (99) would beat star's usual 50: only a run that lets
    claims read the number takes him before Sunday."""
    picks: list[str] = []

    class BestFree:
        name = "best-free"

        def claims(self, view: SeatView) -> Sequence[Claim]:
            knowledge = view.knowledge
            assert isinstance(knowledge, Knowledge)
            if knowledge.kickoff and view.week == WEEK:
                best = max(("star", "spare"), key=lambda p: knowledge.expected(p, WEEK))
                picks.append(best)
            return ()

    stats = make_stats()
    everyone = tuple(dict.fromkeys(POSITIONS, "AAA") for _ in range(WEEKS))
    listed = rp.SeasonReports(
        tuple({} for _ in range(WEEKS)),
        tuple(dict.fromkeys(POSITIONS, rp.Status.ON) for _ in range(WEEKS)),
        everyone,
        tuple(frozenset({"AAA"}) for _ in range(WEEKS)),
        tuple(frozenset({"AAA"}) for _ in range(WEEKS)),
        0,
    )
    found = this_week({WEEK: {"spare": 99.0}}, claims_read=claims_read)
    knowledge = Knowledge(stats, News.REPORTS, reports=listed, this_week=found)
    league = ReplayLeague.build(make_season(stats), stats)
    replay(league, 1, BestFree(), knowledge, second_look=True)
    assert picks == [picked]


def test_a_player_missing_from_the_file_reads_as_zero() -> None:
    found = this_week()
    missing = replace(
        found, points=tuple({p: v for p, v in w.items() if p != "r1"} for w in found.points)
    )
    known = knowing(missing)
    assert known.before_sunday().expected("r1", WEEK) == 0.0
    assert known.expected("r1", WEEK) == Knowledge(make_stats()).expected("r1", WEEK)


def test_ruled_out_and_bye_players_stay_at_zero_for_claims() -> None:
    out = this_week({WEEK: {"r1": 0.0}}, out=(("r1", WEEK),))
    assert knowing(out).expected("r1", WEEK) == 0.0
    stats = make_stats()
    playing = tuple(
        frozenset() if week == WEEK else teams
        for week, teams in enumerate(stats.teams_playing, start=1)
    )
    bye = this_week({WEEK: {"r1": 0.0}})
    assert knowing(bye, replace(stats, teams_playing=playing)).expected("r1", WEEK) == 0.0
    assert out.replaced == bye.replaced == set()


def test_the_injury_status_in_a_file_is_never_read() -> None:
    """A saved file carries the status of the day it was downloaded, not that week's: who
    was ruled out comes from the week's injury report only."""
    plain = rows(WEEK, {"r1": 0.0})
    tagged = [
        row.model_copy(update={"player": row.player.model_copy(update={"injury_status": "Out"})})
        for row in plain
        if row.player is not None
    ]
    built = [
        ThisWeek.build([week] * WEEKS, league_scoring(0.0), reports()) for week in (plain, tagged)
    ]
    assert built[0].points == built[1].points
    assert built[0].ruled_out == built[1].ruled_out
    stats = make_stats()
    assert knowing(built[1], stats).expected("r1", 1) == knowing(built[0], stats).expected("r1", 1)
    assert knowing(built[1], stats).expected("r1", 1) > 0  # the file's "Out" kept no one at 0


def test_a_week_without_a_file_is_refused() -> None:
    with pytest.raises(ValueError, match="week 5"):
        this_week().number("r1", WEEKS + 1)


def test_a_later_weeks_file_changes_no_earlier_decision() -> None:
    stats = make_stats(missing={w: {"w1"} for w in (2, 3, 4)})
    league = ReplayLeague.build(make_season(stats), stats)
    plain = this_week({2: {"r1": 0.0}})
    changed = this_week({2: {"r1": 0.0}, WEEKS: {p: 1.0 for p in POSITIONS}})
    first, second = (
        replay(league, 1, SimpleRule(), knowing(found, stats)) for found in (plain, changed)
    )
    assert first.points[: WEEKS - 1] == second.points[: WEEKS - 1]
    for week in range(1, WEEKS):
        for player in POSITIONS:
            assert knowing(plain, stats).expected(player, week) == knowing(changed, stats).expected(
                player, week
            )


def test_describe_counts_players_and_weeks() -> None:
    text = describe({("r1", 1), ("r1", 2), ("w1", 2)}, claims_read=True)
    assert "3 player-weeks (2 players)" in text
    assert "too kind" in text


# ------------------------------------------------------------------ lineup check


def numbers_table(numbers: Mapping[int, Mapping[str, float]]) -> SeasonStats:
    weekly = [rows(w, numbers.get(w)) for w in range(1, WEEKS + 1)]
    return SeasonStats.build(weekly, [], league_scoring(0.0))


def seasons(n: int, **kwargs: Any) -> list[LeagueSeason]:
    stats = make_stats(missing={w: {"r1"} for w in (1, 2, 3, 4)})
    return [make_season(stats, league_hash=f"{i:016x}", **kwargs) for i in range(n)]


def test_the_app_benches_an_inactive_starter() -> None:
    """Team 1's real lineup starts r1 (13 usually), who never plays; the numbers read 0
    for him, so the best lineup starts the bench receiver w2 (10 points) instead."""
    table = numbers_table({w: {"r1": 0.0} for w in (1, 2, 3, 4)})
    report = run_lineup_check(seasons(30), lambda _: table)
    assert report.skipped["sealed"] == sum(is_sealed(_ByLeague(f"{i:016x}")) for i in range(30))
    found = report.difference()
    assert found is not None
    assert found.teams == 4 * found.leagues
    assert found.weeks == WEEKS * found.teams
    # One team in four gains r9's points each week.
    assert found.mean == pytest.approx(base_points("w2") / 4)
    assert found.low <= found.mean <= found.high
    gained = [t for t in report.teams if t.gained]
    assert {p for t in gained for p in t.swaps} == {"r1", "w2"}


def test_active_managers_start_few_players_who_were_not_projected() -> None:
    table = numbers_table({w: {"r1": 0.0} for w in (1, 2, 3, 4)})
    season = seasons(1)[0]
    empty = tuple(
        week.model_copy(
            update={
                "teams": tuple(
                    t.model_copy(update={"starters": (EMPTY_SLOT, *t.starters[1:])})
                    if t.roster_id == 2
                    else t
                    for t in week.teams
                )
            }
        )
        for week in season.weeks
    )
    report = run_lineup_check(
        [season.model_copy(update={"weeks": empty, "league_hash": "a" * 16})], lambda _: table
    )
    # Nobody here made 10 adds, so no manager counts as active.
    assert report.difference("active") is None
    assert report.difference("filled") is None
    assert "active managers: none" in report.summary()


def test_who_counts_as_active(monkeypatch: pytest.MonkeyPatch) -> None:
    for module in ("lineup_check", "replay"):
        monkeypatch.setattr(f"ontheclock.waivers.{module}.ACTIVE_ADDS", 0)
    table = numbers_table({w: {"r1": 0.0} for w in (1, 2, 3, 4)})
    report = run_lineup_check(seasons(30), lambda _: table)
    # Team 1 started the inactive r1 all four weeks: more than 3, so not active here,
    # though it left no slot empty.
    assert sum(not t.active for t in report.teams) == report.difference().leagues  # type: ignore[union-attr]
    assert all(t.filled for t in report.teams)


def test_the_range_resamples_players_against_their_own_projection() -> None:
    """Players who score what was projected bring no luck, however good each of them is:
    the gain is the same whichever players are drawn."""
    points = {"r1": 21.0, "w1": -12.0}
    teams = [TeamLineups(str(i), True, True, 1, 9.0, points, points) for i in range(20)]
    found = LineupReport(None, teams).difference()
    assert found is not None
    assert (found.mean, found.low, found.high) == pytest.approx((9.0, 9.0, 9.0))


def test_the_range_is_as_wide_as_the_gain_really_moves() -> None:
    """Made-up seasons with a known answer: teams swap good players for ordinary ones, and
    every player scores his projection plus luck. The printed range must be about as wide as
    the middle 95% of the gain over new seasons; counting each start against an average
    starter instead made it over twice as wide here."""
    rng = np.random.default_rng(3)
    good, plain = 20.0, 6.0
    ids = [f"p{i}" for i in range(80)]
    level = np.array([good] * 40 + [plain] * 40)

    def season() -> LineupReport:
        luck = level + rng.normal(0.0, 3.0, len(ids))
        teams = []
        for league in range(40):
            # Each league starts two good and benches two plain players, or the other way.
            sign = 1 if league % 2 else -1
            ins, outs = rng.choice(40, 2, replace=False), 40 + rng.choice(40, 2, replace=False)
            signs = {int(i): sign for i in ins} | {int(i): -sign for i in outs}
            swaps = {ids[i]: s * float(luck[i]) for i, s in signs.items()}
            expected = {ids[i]: s * float(level[i]) for i, s in signs.items()}
            teams.append(
                TeamLineups(str(league), True, True, 1, sum(swaps.values()), swaps, expected)
            )
        return LineupReport(None, teams)

    reports = [season() for _ in range(200)]
    gains = [sum(t.gained for t in r.teams) / 40 for r in reports]
    # Leagues are drawn by the range too; here half gain and half lose by design.
    spread = float(np.hypot(np.std(gains), 2 * (good - plain) / np.sqrt(40)))
    widths = []
    for report in reports[:5]:
        found = report.difference()
        assert found is not None
        widths.append((found.high - found.low) / 3.92)
    assert np.mean(widths) == pytest.approx(spread, rel=0.2)


@pytest.mark.parametrize(
    ("update", "reason"),
    [
        ({"best_ball": True}, "best ball"),
        ({"kind": LeagueKindCode.DYNASTY}, "not redraft"),
        ({"roster_positions": ("QB", "WIZARD")}, "can't be replayed"),
        ({"roster_positions": ("QB", "RB", "IDP_FLEX", "BN")}, "starts defenders"),
        ({"roster_positions": ("QB", "DL", "BN")}, "starts defenders"),
    ],
)
def test_leagues_left_out_are_counted(update: dict[str, Any], reason: str) -> None:
    season = seasons(1)[0].model_copy(update=update | {"league_hash": "a" * 16})
    table = numbers_table({})
    report = run_lineup_check([season], lambda _: table)
    assert not report.teams
    assert report.skipped == {reason: 1}  # not sealed, so the reason is the one under test


def test_a_managers_own_starter_counts_against_the_app() -> None:
    """r1 plays (13 points) but reads 0, so the app starts w2 (10) instead: -3 a week for
    team 1, nothing for the others."""
    stats = make_stats()
    table = numbers_table({w: {"r1": 0.0} for w in range(1, WEEKS + 1)})
    season = make_season(stats, league_hash="a" * 16)
    report = run_lineup_check([season], lambda _: table)
    first, *others = report.teams
    assert first.weeks == WEEKS
    assert first.gained == pytest.approx(WEEKS * (10 - 13))
    assert first.swaps == {"r1": -13.0 * WEEKS, "w2": 10.0 * WEEKS}
    # Projected: 0 for the man the numbers wrote off, 10 a week for the one put in.
    assert first.expected == {"r1": 0.0, "w2": 10.0 * WEEKS}
    assert list(first.swaps) == sorted(first.swaps)  # the range must not follow set order
    assert [t.gained for t in others] == [0.0] * 3


def test_a_player_swapped_in_one_week_and_out_in_another() -> None:
    """Week 1 the app starts w2 for r1; week 2 the manager starts w2 and the app r1. Both
    his points and his projections (9, then 4) must count with those signs."""
    stats = make_stats()
    table = numbers_table({1: {"r1": 0.0, "w2": 9.0}, 2: {"r1": 12.0, "w2": 4.0}})
    season = make_season(stats, league_hash="a" * 16)
    swapped = tuple(
        week.model_copy(
            update={
                "teams": tuple(
                    t.model_copy(
                        update={"starters": tuple("w2" if p == "r1" else p for p in t.starters)}
                    )
                    if week.week == 2
                    else t
                    for t in week.teams
                )
            }
        )
        for week in season.weeks
    )
    report = run_lineup_check([season.model_copy(update={"weeks": swapped})], lambda _: table)
    first = report.teams[0]
    r1, w2 = base_points("r1"), base_points("w2")
    assert first.swaps == {"r1": pytest.approx(-r1 + r1), "w2": pytest.approx(w2 - w2)}
    assert first.expected == {"r1": pytest.approx(-0.0 + 12.0), "w2": pytest.approx(9.0 - 4.0)}
    # One league, so each draw is the two players' weights on what is left over.
    rng = np.random.default_rng(0)
    draws = []
    for _ in range(DRAWS):
        league = rng.poisson(1.0, 1)[0]
        weight = rng.poisson(1.0, 2)
        total = league * (12.0 * (1 - weight[0]) + 5.0 * (1 - weight[1]))
        draws.append(total / max(league * WEEKS * len(report.teams), 1.0))
    low, high = np.percentile(draws, [2.5, 97.5])
    found = report.difference()
    assert found is not None
    assert (found.mean, found.low, found.high) == pytest.approx((0.0, low, high))


def test_teams_without_an_owner_or_a_full_lineup_are_left_out() -> None:
    season = make_season(make_stats(), league_hash="a" * 16)
    nobody = season.rosters[0].model_copy(update={"owner_hash": None})
    short = tuple(
        week.model_copy(
            update={
                "teams": tuple(
                    t.model_copy(update={"starters": t.starters[:-1]}) if t.roster_id == 2 else t
                    for t in week.teams
                )
            }
        )
        if week.week > 1
        else week
        for week in season.weeks
    )
    changed = season.model_copy(update={"rosters": (nobody, *season.rosters[1:]), "weeks": short})
    report = run_lineup_check([changed], lambda _: numbers_table({}))
    assert sorted(t.weeks for t in report.teams) == [1, WEEKS, WEEKS]


def test_the_parts_split_leagues_as_the_backtests_do() -> None:
    found = seasons(40)
    table = numbers_table({})
    readable = [s for s in found if not is_sealed(_ByLeague(s.league_hash))]
    for part, tune in (("tune", True), ("test", False)):
        report = run_lineup_check(found, lambda _: table, part=part)
        expected = {
            s.league_hash for s in readable if in_tune_part(_ByLeague(s.league_hash)) is tune
        }
        assert expected
        assert {t.league for t in report.teams} == expected


def test_the_range_is_the_sum_done_by_hand() -> None:
    teams = [
        TeamLineups("a", True, True, 3, 8.0, {"r1": -9.0, "w1": 17.0}, {"r1": -10.0, "w1": 7.0}),
        TeamLineups("a", True, True, 2, 4.0, {"r2": 4.0}, {"r2": 10.0}),
        TeamLineups(
            "b", True, True, 5, -20.0, {"r1": -30.0, "w1": 10.0}, {"r1": -33.0, "w1": 14.0}
        ),
        TeamLineups("c", True, True, 1, 6.0, {"w2": 6.0}, {"w2": 8.0}),
    ]
    report = LineupReport(None, teams)
    leagues, players = ["a", "b", "c"], ["r1", "w1", "r2", "w2"]
    rng = np.random.default_rng(0)
    draws = []
    for _ in range(DRAWS):
        league_weight = dict(zip(leagues, rng.poisson(1.0, len(leagues)), strict=True))
        player_weight = dict(zip(players, rng.poisson(1.0, len(players)), strict=True))
        points = weeks = 0.0
        for team in teams:
            for player, swapped in team.swaps.items():
                expected = team.expected[player]
                points += league_weight[team.league] * (
                    player_weight[player] * (swapped - expected) + expected
                )
            weeks += league_weight[team.league] * team.weeks
        draws.append(points / max(weeks, 1.0))
    low, high = np.percentile(draws, [2.5, 97.5])
    found = report.difference()
    assert found is not None
    assert (found.mean, found.low, found.high) == pytest.approx((-2.0 / 11, low, high))


# ------------------------------------------------------------------------ commands


def _write_weeks(folder: Path, numbers: Mapping[int, Mapping[str, float]]) -> Path:
    folder.mkdir()
    for week in range(1, WEEKS + 1):
        data = [
            row.model_dump(mode="json", exclude_none=True) for row in rows(week, numbers.get(week))
        ]
        (folder / f"2025-w{week:02d}.json").write_text(json.dumps(data))
    return folder


def test_the_lineups_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_seasons(tmp_path / "seasons", seasons(12))
    weekly = _write_weeks(tmp_path / "numbers", {})
    args = ["backtest", "lineups", "--seasons", str(tmp_path / "seasons"), "--season", "2025",
            "--week-projections", str(weekly)]  # fmt: skip
    assert cli.main(args) == 0
    assert "all teams:" in capsys.readouterr().out
    assert cli.main([*args, "--part", "tune", "--max-leagues", "1"]) == 0
    assert "1 leagues (tune part)" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="at least 1"):
        cli.main([*args, "--max-leagues", "0"])
    with pytest.raises(SystemExit, match="no 2024 league"):
        cli.main([*args[:5], "2024", *args[6:]])


def test_the_waiver_command_reads_the_numbers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_seasons(tmp_path / "seasons", seasons(6))
    # The same payloads serve as weekly results.
    results = _write_weeks(tmp_path / "results", {})
    numbers = _write_weeks(tmp_path / "numbers", {2: {"r1": 0.0}, 3: {"w3": 0.0}})
    (tmp_path / "preseason.json").write_text("[]")
    nfl = _cache(
        tmp_path / "nfl",
        injuries=[injury("w3", 3, "Out"), injury("r1", 2, "Questionable")],
    )
    args = ["backtest", "waivers", "--seasons", str(tmp_path / "seasons"), "--season", "2025",
            "--weekly-stats", str(results), "--projections", str(tmp_path / "preseason.json"),
            "--week-projections", str(numbers), "--nflverse", str(nfl),
            "--strategies", "nothing,simple", "--claims-read-kickoff"]  # fmt: skip
    with_it, without = tmp_path / "with.json", tmp_path / "without.json"
    assert cli.main([*args, "--out", str(with_it)]) == 0
    # r1's week 2 only: w3 was ruled out, and Questionable is not ruled out.
    assert "for 1 player-weeks (1 players)" in capsys.readouterr().out
    at = args.index("--week-projections")
    plain = [a for a in [*args[:at], *args[at + 2 :]] if a != "--claims-read-kickoff"]
    assert cli.main([*plain, "--out", str(without)]) == 0
    read, own = (json.loads(f.read_text())["seats"] for f in (with_it, without))
    assert [s["nothing"]["per_week"] for s in read] != [s["nothing"]["per_week"] for s in own]
    assert cli.main([a for a in args if a != "--claims-read-kickoff"]) == 0
    assert "claims took our own estimate. The live page" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="needs --week-projections"):
        cli.main([*args[:at], *args[at + 2 :]])
    (numbers / f"2025-w{WEEKS:02d}.json").unlink()
    with pytest.raises(SystemExit, match=f"2025-w{WEEKS:02d}"):
        cli.main(args)


def test_a_weak_season_is_warned_about(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ontheclock.waivers.cli.WEAK_SEASONS", {"2025": "a weak season"})
    write_seasons(tmp_path / "seasons", seasons(6))
    weekly = _write_weeks(tmp_path / "numbers", {})
    args = ["backtest", "lineups", "--seasons", str(tmp_path / "seasons"), "--season", "2025",
            "--week-projections", str(weekly)]  # fmt: skip
    assert cli.main(args) == 0
    assert "warning: a weak season" in capsys.readouterr().err
