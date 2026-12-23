"""Injury reports in the waiver backtest: loading, the chance to play, what each decision
may read, the second look and the active-managers table."""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from ontheclock import cli
from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import (
    Transaction,
    TransactionStatus,
    TransactionType,
    write_seasons,
)
from ontheclock.nflverse.cache import NflverseError, sha256_of
from ontheclock.trades.cli import add_parser as add_trades_parser
from ontheclock.waivers import reports as rp
from ontheclock.waivers import reports_fit
from ontheclock.waivers.backtest import (
    SeatResult,
    WaiverBacktestConfig,
    WaiverReport,
    run_waiver_backtest,
)
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Knowledge, News
from ontheclock.waivers.replay import (
    Claim,
    ReplayError,
    ReplayLeague,
    SeatSeason,
    SeatView,
    is_active_manager,
    real_season,
    replay,
)
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.strategies import DoNothing
from tests.waiver_helpers import (
    DRAFT,
    POSITIONS,
    WEEKS,
    base_points,
    claim,
    make_season,
    make_stats,
)

LATE = ("AAA", "BBB", "Sunday")
EARLY = ("CCC", "DDD", "Thursday")


def game(week: int, home: str = "AAA", away: str = "BBB", day: str = "Sunday") -> dict[str, str]:
    return {
        "season": "2025",
        "game_type": "REG",
        "week": str(week),
        "home_team": home,
        "away_team": away,
        "weekday": day,
    }


def row(player: str, week: int, status: str = "ACT", team: str = "AAA") -> dict[str, str]:
    """A weekly roster row; the gsis id is ``g`` + the Sleeper id."""
    return {
        "game_type": "REG",
        "week": str(week),
        "gsis_id": f"g{player}",
        "sleeper_id": player,
        "status": status,
        "team": team,
    }


def injury(player: str, week: int, status: str = "", practice: str = "") -> dict[str, str]:
    return {
        "game_type": "REG",
        "week": str(week),
        "gsis_id": f"g{player}",
        "report_status": status,
        "practice_status": practice,
    }


def full_rosters(
    overrides: Mapping[tuple[str, int], str | None] | None = None,
) -> list[dict[str, str]]:
    """Everyone on AAA every week; ``overrides``: (player, week) -> status, or ``None``
    for on no roster."""
    overrides = overrides or {}
    return [
        row(p, w, status)
        for p in POSITIONS
        for w in range(1, WEEKS + 1)
        if (status := overrides.get((p, w), "ACT")) is not None
    ]


def make_reports(
    injuries: Sequence[dict[str, str]] = (),
    rosters: Sequence[dict[str, str]] | None = None,
    games: Sequence[dict[str, str]] | None = None,
) -> rp.SeasonReports:
    return rp.SeasonReports.build(
        injuries,
        full_rosters() if rosters is None else rosters,
        [game(w) for w in range(1, WEEKS + 1)] if games is None else games,
    )


def knowing(stats: SeasonStats, reports: rp.SeasonReports) -> Knowledge:
    return Knowledge(stats, News.REPORTS, reports=reports)


# -------------------------------------------------------------------- loading


def test_loading_reads_ids_statuses_and_practice() -> None:
    rosters = [
        row("r1", 1, "INA"),
        row("r2", 1, "RES"),
        row("r3", 1, "DEV"),
        row("r4", 1, "CUT"),
        row("r4", 1, "RES"),  # two rows in a week: reserve beats other
        row("r5", 1, "RES"),
        row("r5", 1, "ACT"),
        {**row("r6", 1), "sleeper_id": "6.0", "gsis_id": "g6"},
        {**row("x", 1), "sleeper_id": ""},  # no id in any week
        {**row("r7", 1), "game_type": "POST"},
    ]
    injuries = [
        injury("r1", 1, "Questionable", "Limited Participation in Practice"),
        injury("r2", 1, "Out", "Did Not Participate In Practice"),
        injury("r3", 1, "Note", "\n    "),
        injury("nobody", 1, "Out"),
        {**injury("r1", 2, "Out"), "game_type": "WC"},
        injury("r5", 9, "Out"),  # past the schedule
    ]
    found = rp.SeasonReports.build(injuries, rosters, [game(1), game(2)])
    assert [found.roster(p, 1) for p in ("r1", "r2", "r3", "r4", "r5", "6")] == [
        rp.Status.ON, rp.Status.RESERVE, rp.Status.OTHER, rp.Status.RESERVE, rp.Status.ON,
        rp.Status.ON,
    ]  # fmt: skip
    assert found.roster("r7", 1) is None
    assert found.roster("r1", 0) is None
    assert found.report("r1", 1) == rp.Report("Questionable", "L")
    assert found.report("r2", 1) == rp.Report("Out", "D")
    assert found.report("r3", 1) == rp.Report("", "")
    assert found.report("r1", 2) is None
    assert found.report("r1", 3) is None
    assert found.unmatched == 2


def test_a_bye_team_keeps_its_roster_and_late_teams_are_sunday_and_monday() -> None:
    games = [game(1), game(1, "CCC", "DDD", "Thursday"), game(2, "CCC", "DDD", "Monday"), game(3)]
    rosters = [row("r1", 1, "RES"), row("r2", 1, team="CCC"), row("r2", 3, team="CCC")]
    found = rp.SeasonReports.build([], rosters, games)
    assert found.roster("r1", 2) is rp.Status.RESERVE  # AAA sits out week 2
    assert found.roster("r1", 3) is None  # it plays week 3 and no longer lists him
    assert found.roster("r2", 2) is None  # CCC played week 2: no carrying over
    assert found.late_teams == (
        frozenset({"AAA", "BBB"}),
        frozenset({"CCC", "DDD"}),
        frozenset({"AAA", "BBB"}),
    )
    assert found.team("r2", 2) == "CCC"
    assert found.team("nobody", 3) is None
    assert found.team("SEA", 1) == "SEA"  # a defence
    assert found.on_bye("r1", 1, 2)
    assert not found.on_bye("r1", 1, 3)
    assert not found.on_bye("nobody", 1, 2)
    assert not found.on_bye("r1", 1, 9)


def _write_cache(root: Path, tables: Mapping[tuple[str, int | None], list[dict[str, str]]]) -> None:
    manifest = {}
    for (table, season), rows in tables.items():
        name = f"{table}.csv" if season is None else f"{table}_{season}.csv"
        path = root / table / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]) if rows else ["empty"])
            writer.writeheader()
            writer.writerows(rows)
        manifest[table if season is None else f"{table}/{season}"] = {
            "table": table, "season": season, "file": name, "url": "u", "fetched_at": "t",
            "sha256": sha256_of(path), "bytes": path.stat().st_size, "rows": len(rows),
        }  # fmt: skip
    (root / "manifest.json").write_text(json.dumps(manifest))


def _cache(root: Path, injuries: list[dict[str, str]] | None = None) -> Path:
    _write_cache(
        root,
        {
            ("schedules", None): [game(w, "KC", "BUF") for w in range(1, WEEKS + 1)],
            ("weekly_rosters", 2025): [{**r, "team": "KC"} for r in full_rosters()],
            ("injuries", 2025): [injury("r1", 2, "Out")] if injuries is None else injuries,
        },
    )
    return root


def test_the_season_is_read_from_the_nflverse_cache(tmp_path: Path) -> None:
    found = rp.SeasonReports.load(_cache(tmp_path), 2025)
    assert found.report("r1", 2) == rp.Report("Out", "")


def test_a_missing_table_or_season_names_the_fetch_command(tmp_path: Path) -> None:
    fix = "ontheclock nflverse fetch --out .* --seasons 2025 --tables injuries"
    with pytest.raises(NflverseError, match=fix):
        rp.SeasonReports.load(tmp_path, 2025)
    with pytest.raises(NflverseError, match="seasons 2024"):
        rp.SeasonReports.load(_cache(tmp_path), 2024)
    with pytest.raises(NflverseError, match="no 2025 rows"):
        rp.SeasonReports.load(_cache(tmp_path / "empty", injuries=[]), 2025)


# ------------------------------------------------------------- chance to play


def this_week(
    status: str | None = None,
    practice: str = "",
    roster: str | None = "ACT",
    missed: Sequence[int] = (),
    player: str = "r1",
) -> float:
    """Chance to play week 4 for a player who missed the weeks in ``missed``."""
    stats = make_stats(missing={w: {player} for w in missed})
    injuries = [] if status is None else [injury(player, 4, status, practice)]
    reports = make_reports(injuries, full_rosters({(player, 4): roster}))
    return knowing(stats, reports).before_sunday().plays(player, 4)


def test_this_weeks_known_answers() -> None:
    assert this_week() > 0.95
    assert this_week("Out") < 0.02
    assert this_week("Doubtful") < 0.06
    did_not, limited, full_ = (this_week("Questionable", p) for p in ("Did", "Limited", "Full"))
    assert did_not < limited < full_
    assert this_week("Questionable") == limited  # no practice level: read as limited
    assert this_week("", "Full") > 0.98  # listed and cleared
    assert this_week(roster="DEV") < 0.05
    assert this_week(roster=None) < 0.05
    assert this_week(roster="RES") < 0.02
    assert this_week(missed=(3,)) < this_week()
    assert this_week(missed=(2, 3)) != this_week(missed=(3,))
    assert this_week(roster="INA") == this_week()


def test_week_one_and_defences_and_byes() -> None:
    stats = make_stats()
    games = [game(1), game(2, "CCC", "DDD"), game(3), game(4)]
    known = knowing(stats, make_reports(games=games))
    before = known.before_sunday()
    assert 0.9 < before.plays("r1", 1) < 1.0  # no game yet, on the roster
    assert 0.5 < known.plays("r1", 1) < 1.0  # Wednesday of week 1: no report yet
    assert before.plays("r1", 2) == 0.0  # AAA has no game in week 2
    assert known.plays("r1", 2) == 0.0
    assert known.outlook("r1", 2, 1) == 0.0
    # the bye is not a missed game
    assert known.reports is not None
    assert known.reports.history(stats, "r1", 3) == (0, 1.0)
    defence = replace(stats, positions={**stats.positions, "r1": Position.DEF})
    out = make_reports([injury("r1", 3, "Out")], games=games)
    assert knowing(defence, out).before_sunday().plays("r1", 3) == 1.0


def test_a_traded_player_has_the_bye_of_his_new_team() -> None:
    games = [game(1), game(1, "CCC", "DDD"), game(2), game(3), game(3, "CCC", "DDD"), game(4)]
    rosters = [row("r1", 1), row("r1", 2, team="CCC"), row("r1", 3, team="CCC")]
    reports = make_reports(rosters=rosters, games=games)
    assert not reports.on_bye("r1", 1, 2)  # known on week 1's roster: AAA plays
    assert reports.on_bye("r1", 2, 2)


@pytest.mark.parametrize("weeks_on_reserve", [1, 2, 3, 4, 5, 6])
def test_weeks_on_reserve(weeks_on_reserve: int) -> None:
    rosters = [row("r1", w, "RES") for w in range(1, weeks_on_reserve + 1)]
    reports = make_reports(rosters=rosters, games=[game(w) for w in range(1, 8)])
    missed = min(weeks_on_reserve, 3)
    known = rp.state(reports, "r1", weeks_on_reserve, missed, 0.2)
    assert known.reserve_weeks == weeks_on_reserve
    assert known.code == f"reserve_{min(weeks_on_reserve, 5)}"
    soon = rp.chance(rp.AHEAD_WEDNESDAY, rp.ahead_features(known, 1))
    assert soon < 0.5
    assert ("reserve_minimum" in rp.ahead_features(known, 1)) == (weeks_on_reserve < 4)


def test_states_for_later_weeks() -> None:
    reports = make_reports(
        [
            injury("r1", 1, "Out"),
            injury("r1", 2, "Doubtful"),
            injury("r2", 2, "Questionable"),
            injury("r3", 2),
        ],
        full_rosters({("r4", 2): "DEV", ("r5", 2): None}),
    )
    codes = [rp.state(reports, p, 2, 0, 1.0).code for p in ("r1", "r2", "r3", "r4", "r5", "r6")]
    assert codes == ["out_again", "questionable", "listed", "roster_other", "roster_none", "none"]
    assert rp.state(reports, "r1", 1, 0, 1.0).code == "out"
    assert rp.state(reports, "r6", 2, 2, 0.5).code == "none_missed"
    assert rp.state(reports, "r2", 2, 1, 0.5).code == "questionable_missed"
    assert "share" not in rp.ahead_features(rp.state(reports, "r6", 2, None, 0.0), 1)


def test_reports_news_needs_the_reports() -> None:
    with pytest.raises(ValueError, match="injury reports"):
        Knowledge(make_stats(), News.REPORTS)
    plain = Knowledge(make_stats())
    assert plain.before_sunday() is plain
    with pytest.raises(ValueError, match="no injury reports"):
        _ = plain._reports


# ------------------------------------------------ what each decision may read


INJURIES = [injury("r1", 2, "Out"), injury("r2", 3, "Questionable", "Limited")]


def views(stats: SeasonStats, reports: rp.SeasonReports, week: int) -> dict[str, object]:
    known = knowing(stats, reports)
    out: dict[str, object] = {}
    for name, view in (("wednesday", known), ("kickoff", known.before_sunday())):
        out[name] = [
            (view.expected(p, week), [view.outlook(p, w, week) for w in range(week, WEEKS + 1)])
            for p in sorted(POSITIONS)
        ]
    return out


@pytest.mark.parametrize("week", [2, 3, 4])
def test_wednesday_reads_nothing_from_its_week_on(week: int) -> None:
    changed_injuries = [i for i in INJURIES if int(i["week"]) < week] + [
        injury(p, w, "Out") for p in ("r1", "q1", "w3") for w in range(week, WEEKS + 1)
    ]
    changed_rosters = full_rosters(
        {(p, w): "RES" for p in ("r2", "q2", "w1") for w in range(week, WEEKS + 1)}
    )
    changed_stats = make_stats(missing={w: {"r3", "w2"} for w in range(week, WEEKS + 1)})
    base = views(make_stats(), make_reports(INJURIES), week)
    after = views(changed_stats, make_reports(changed_injuries, changed_rosters), week)
    assert base["wednesday"] == after["wednesday"]
    assert base["kickoff"] != after["kickoff"]  # the change is real


@pytest.mark.parametrize("week", [2, 3, 4])
def test_before_kickoff_reads_no_result_from_its_week_on(week: int) -> None:
    changed = make_stats(missing={w: {"r3", "w2"} for w in range(week, WEEKS + 1)})
    reports = make_reports(INJURIES)
    assert views(make_stats(), reports, week) == views(changed, reports, week)


@pytest.mark.parametrize("week", [1, 2, 3, 4])
def test_the_game_day_inactive_list_changes_nothing(week: int) -> None:
    listed = {(p, week): "INA" for p in POSITIONS}
    base = views(make_stats(), make_reports(INJURIES), week)
    assert base == views(make_stats(), make_reports(INJURIES, full_rosters(listed)), week)


def test_results_news_ignores_the_reports() -> None:
    stats = make_stats()
    season = make_season(stats)
    league = ReplayLeague.build(season, stats)
    for news in (News.RESULTS, News.INACTIVES):
        plain = replay(league, 1, Helper(min_gain=0.0), Knowledge(stats, news))
        with_reports = replay(
            league,
            1,
            Helper(min_gain=0.0),
            Knowledge(stats, news, reports=make_reports([injury("q1", 2, "Out")])),
        )
        assert plain == with_reports


# ------------------------------------------------------------ the second look


@dataclass
class Greedy:
    """Records what each run offers and asks for ``wanted`` in the second one."""

    wanted: tuple[Claim, ...] = ()
    name: str = "greedy"
    seen: list[SeatView] = field(default_factory=list)

    def claims(self, view: SeatView) -> Sequence[Claim]:
        self.seen.append(view)
        return self.wanted if len(self.seen) % 2 == 0 else ()


def _second_views(
    season_claims: list[Transaction] | None = None,
    rosters: Mapping[tuple[int, int], list[str]] | None = None,
    games: Sequence[dict[str, str]] | None = None,
    roster_rows: list[dict[str, str]] | None = None,
) -> list[SeatView]:
    stats = make_stats()
    season = make_season(stats, claims=season_claims, rosters=rosters)
    strategy = Greedy()
    reports = make_reports(rosters=roster_rows, games=games)
    replay(
        ReplayLeague.build(season, stats),
        1,
        strategy,
        knowing(stats, reports),
        second_look=True,
    )
    return strategy.seen


def test_the_second_look_offers_only_players_nobody_wanted() -> None:
    plain = _second_views()
    first, second = plain[2], plain[3]  # week 2
    assert {"q5", "star", "spare"} <= second.free <= first.free
    assert second.knowledge.kickoff  # type: ignore[attr-defined]
    assert not first.knowledge.kickoff  # type: ignore[attr-defined]
    claimed = _second_views(season_claims=[claim(2, "spare", 2, 5, won=False)])
    assert claimed[3].free == second.free - {"spare"}
    kept = _second_views(rosters={(2, 2): [*DRAFT[2], "star"]})
    assert kept[3].free == second.free - {"star"}  # held at the end of this week
    before = _second_views(rosters={(2, 1): [*DRAFT[2], "q5"]})
    assert before[3].free == second.free - {"q5"}  # held at the end of last week
    own = _second_views(rosters={(1, 2): [*DRAFT[1], "spare"]})
    assert own[3].free == second.free - {"spare"}  # the seat's real manager too


def test_the_second_look_needs_a_sunday_or_monday_game() -> None:
    games = [game(w) for w in range(1, WEEKS + 1)] + [game(2, "CCC", "DDD", "Thursday")]
    rosters = [r for r in full_rosters() if r["sleeper_id"] not in ("star", "spare")]
    rosters += [row("star", w, team="CCC") for w in range(1, WEEKS + 1)]
    seen = _second_views(games=games, roster_rows=rosters)
    assert "star" not in seen[3].free  # played on Thursday
    assert "spare" not in seen[3].free  # on no team
    assert "q5" in seen[3].free


def test_a_second_look_bids_nothing_and_respects_the_roster() -> None:
    stats = make_stats()
    league = ReplayLeague.build(make_season(stats), stats)
    known = knowing(stats, make_reports())
    bidder = Greedy((Claim("q5", "w2", bid=90), Claim("spare", None, bid=1)))
    played = replay(league, 1, bidder, known, second_look=True)
    assert (played.adds, played.spent) == (1, 0)  # no drop: the roster is full
    assert bidder.seen[3].budget == 100
    assert replay(league, 1, Greedy(bidder.wanted), known).adds == 1
    silent = Greedy()
    replay(league, 1, silent, known)
    assert len(silent.seen) == WEEKS


def test_a_second_look_needs_reports() -> None:
    stats = make_stats()
    league = ReplayLeague.build(make_season(stats), stats)
    with pytest.raises(ReplayError, match="reports"):
        replay(league, 1, DoNothing(), Knowledge(stats), second_look=True)
    with pytest.raises(ValueError, match="reports"):
        WaiverBacktestConfig(second_look=True)


# ------------------------------------------------------------ active managers


def _adds(count: int, team: int = 1, kind: TransactionType = TransactionType.FREE_AGENT,
          status: TransactionStatus = TransactionStatus.COMPLETE) -> list[Transaction]:  # fmt: skip
    return [
        Transaction(
            type=kind, status=status, week=1 + i % WEEKS, roster_ids=(team,), adds={"spare": team}
        )
        for i in range(count)
    ]


@pytest.mark.parametrize(
    ("moves", "active"),
    [
        (_adds(10), True),
        (_adds(9), False),
        (_adds(10, team=2), False),
        (_adds(10, kind=TransactionType.TRADE), False),
        (_adds(10, status=TransactionStatus.FAILED), False),
    ],
)
def test_active_means_ten_adds(moves: list[Transaction], active: bool) -> None:
    stats = make_stats()
    season = make_season(stats, claims=moves)
    assert is_active_manager(ReplayLeague.build(season, stats), 1) is active


@pytest.mark.parametrize(("empty", "active"), [(3, True), (4, False)])
def test_active_means_few_empty_slots(empty: int, active: bool) -> None:
    stats = make_stats()
    season = make_season(stats, claims=_adds(10))
    first = season.weeks[0]
    team = first.teams[0].model_copy(update={"starters": ("0",) * empty})
    weeks = (first.model_copy(update={"teams": (team, *first.teams[1:])}), *season.weeks[1:])
    changed = season.model_copy(update={"weeks": weeks})
    assert is_active_manager(ReplayLeague.build(changed, stats), 1) is active


def test_the_report_adds_a_table_for_active_managers() -> None:
    stats = make_stats()
    seasons = [
        make_season(stats, league_hash=f"{i:016x}", claims=_adds(10) if i % 2 else None)
        for i in range(8)
    ]
    config = WaiverBacktestConfig(news=News.REPORTS, second_look=True)
    report = run_waiver_backtest(
        seasons, lambda _: stats, [DoNothing(), Helper()], config, make_reports()
    )
    active = report.active_only()
    assert 0 < len(active.results) < len(report.results)
    assert all(r.active and r.seat == 1 for r in active.results)
    text = report.summary()
    assert "news: reports, second look" in text
    assert f"{len(active.results)} seats in {active.leagues} leagues" in text
    assert text.count("helper - real:") == 2
    assert {s["active"] for s in json.loads(report.to_json())["seats"]} == {True, False}
    none = run_waiver_backtest(seasons[:1], lambda _: stats, [DoNothing()], WaiverBacktestConfig())
    assert none.summary().endswith("0 seats in 0 leagues")


# ----------------------------------------------- leagues and players resampled


def _seat(name: str, started: Mapping[str, float], weeks: int = 1) -> SeatSeason:
    """Everybody in ``started`` started every week."""
    return SeatSeason(
        name, (0.0,) * weeks, 0, 0, False, started=started, starts=dict.fromkeys(started, weeks)
    )


def _one_star(leagues: int, weeks: int = 1) -> WaiverReport:
    """Every league's difference is one player's 30 points a week in place of another's 10;
    50 others start for both sides, at another position."""
    both = {f"p{i}": 20.0 * weeks for i in range(50)}
    positions = {**dict.fromkeys(both, Position.WR), "star": Position.RB, "other": Position.RB}
    first = _seat("a", {**both, "star": 30.0 * weeks}, weeks)
    second = _seat("b", {**both, "other": 10.0 * weeks}, weeks)
    results = [
        SeatResult(str(i), 1, {"a": first, "b": second}, positions=positions)
        for i in range(leagues)
    ]
    return WaiverReport(WaiverBacktestConfig(), ("a", "b"), results)


def test_one_player_deciding_every_league_gives_a_wide_interval() -> None:
    mean, low, high = _one_star(200).points_difference("a", "b")
    assert mean == pytest.approx(20.0)
    # 10 above an average back and 10 below: draws without both, and with them three times
    assert low == pytest.approx(0.0)
    assert high >= 45.0


def test_the_range_is_in_points_a_week() -> None:
    """The same gain every week for 14 weeks has the mean and the range of one week."""
    once = _one_star(20).points_difference("a", "b")
    assert _one_star(20, weeks=14).points_difference("a", "b") == pytest.approx(once)


def _swaps(leagues: int, names: int) -> WaiverReport:
    """Each league starts one average back for the other side's average back all year: a
    different pair of ``names`` each time, all of them equally good."""
    positions = {f"r{i}": Position.RB for i in range(names)}
    results = []
    for i in range(leagues):
        mine, theirs = f"r{i % names}", f"r{(i + 1 + i // names) % names}"
        seasons = {n: _seat(n, {p: 140.0}, 14) for n, p in (("a", mine), ("b", theirs))}
        results.append(SeatResult(str(i), 1, seasons, positions=positions))
    return WaiverReport(WaiverBacktestConfig(), ("a", "b"), results)


def test_swapping_average_starters_is_no_luck() -> None:
    """The old way counted a player drawn out as nobody at all, so these swaps, which
    change nothing whoever the players are, had a range of several points."""
    assert _swaps(60, 20).points_difference("a", "b") == pytest.approx((0.0, 0.0, 0.0))


def test_a_better_position_is_not_resampled_away() -> None:
    """A back for a tight end every week: both average, so the gain is the positions'."""
    positions = {"back": Position.RB, "end": Position.TE}
    seasons = {"a": _seat("a", {"back": 12.0}), "b": _seat("b", {"end": 8.0})}
    results = [SeatResult(str(i), 1, seasons, positions=positions) for i in range(9)]
    report = WaiverReport(WaiverBacktestConfig(), ("a", "b"), results)
    assert report.points_difference("a", "b") == pytest.approx((4.0, 4.0, 4.0))


def test_the_average_start_is_the_leagues_own_over_every_strategy() -> None:
    positions = {"x": Position.RB, "y": Position.RB}

    def league(name: str, x: float, y: float, third: float) -> SeatResult:
        seasons = {
            "a": _seat("a", {"x": x}),
            "b": _seat("b", {"y": y}),
            "c": _seat("c", {"x": third}),
        }
        return SeatResult(name, 1, seasons, positions=positions)

    report = WaiverReport(
        WaiverBacktestConfig(), ("a", "b", "c"), [league("l1", 6, 9, 3), league("l2", 60, 90, 30)]
    )
    assert report._average_starts() == {("l1", Position.RB): 6.0, ("l2", Position.RB): 60.0}


def test_a_start_without_points_counts_as_a_start() -> None:
    """A starter who scored nothing is a start 10 below the average of 10; 50 others
    start for both sides, at another position."""
    both = {f"p{i}": 20.0 for i in range(50)}
    positions = {**dict.fromkeys(both, Position.WR), "x": Position.RB, "y": Position.RB}
    zero = SeatSeason("b", (0.0,), 0, 0, False, started=both, starts=dict.fromkeys([*both, "y"], 1))
    seasons = {"a": _seat("a", {**both, "x": 20.0}), "b": zero}
    results = [SeatResult(str(i), 1, seasons, positions=positions) for i in range(200)]
    report = WaiverReport(WaiverBacktestConfig(), ("a", "b"), results)
    assert report._average_starts()["0", Position.RB] == 10.0
    mean, low, high = report.points_difference("a", "b")
    assert mean == pytest.approx(20.0)
    assert low == pytest.approx(0.0)  # as if both had been average backs
    assert high >= 45.0


def test_points_without_a_number_of_starts_are_refused() -> None:
    old = SeatSeason("a", (1.0,), 0, 0, False, started={"x": 5.0})
    report = WaiverReport(
        WaiverBacktestConfig(), ("a",), [SeatResult("l", 1, {"a": old, "b": old})]
    )
    with pytest.raises(ValueError, match="1 starters without a number of starts"):
        report.points_difference("a", "b")


def test_points_difference_with_nothing_to_compare() -> None:
    empty = WaiverReport(WaiverBacktestConfig(), ("a", "b"))
    assert all(math.isnan(v) for v in empty.points_difference("a", "b"))
    nobody = SeatSeason("a", (0.0,), 0, 0, False)
    scoreless = replace(empty, results=[SeatResult("x", 1, {"a": nobody, "b": nobody})])
    assert scoreless.points_difference("a", "b") == (0.0, 0.0, 0.0)


def test_each_starters_points_add_up_to_the_total() -> None:
    stats = make_stats()
    league = ReplayLeague.build(make_season(stats), stats)
    for season in (replay(league, 1, Helper(), Knowledge(stats)), real_season(league, 1)):
        assert season.started
        assert sum(season.started.values()) == pytest.approx(season.total)
        assert season.started.keys() <= season.starts.keys()
        assert max(season.starts.values()) <= len(season.points)


def _quiet_back() -> SeasonStats:
    """The stats with nothing for r1 in any week, though he plays."""
    stats = make_stats()
    return replace(stats, points=tuple({**week, "r1": 0.0} for week in stats.points))


def test_a_starter_who_never_scored_is_counted() -> None:
    league = ReplayLeague.build(make_season(_quiet_back()), _quiet_back())
    known = Knowledge(make_stats())  # expects his usual points, so he starts every week
    for season in (replay(league, 1, DoNothing(), known), real_season(league, 1)):
        assert "r1" not in season.started
        assert season.starts["r1"] == WEEKS
        assert sum(season.starts.values()) == 4 * WEEKS  # QB, RB, WR and FLEX every week


def test_a_seat_knows_the_position_of_everybody_who_started() -> None:
    stats = _quiet_back()
    report = run_waiver_backtest(
        [make_season(stats)], lambda _: stats, [DoNothing(), Helper()], WaiverBacktestConfig()
    )
    assert report.results
    for seat in report.results:
        starters = {p for season in seat.seasons.values() for p in season.starts}
        assert seat.positions == {p: POSITIONS[p] for p in starters}
    first = next(seat for seat in report.results if seat.seat == 1)
    assert "r1" in first.positions  # started, never scored


# -------------------------------------------------------------- known answers


def test_the_lineup_sits_a_player_ruled_out_this_week() -> None:
    stats = make_stats()
    league = ReplayLeague.build(make_season(stats), stats)
    known = knowing(stats, make_reports([injury("r1", 2, "Out")]))
    played = replay(league, 1, DoNothing(), known)
    # q1 19, r1 13, r2 12, w1 11, w2 10: in week 2 w2 takes r1's place
    assert played.points[:2] == (55.0, 52.0)


def test_wednesday_reads_last_weeks_report() -> None:
    stats = make_stats()
    known = knowing(stats, make_reports([injury("r1", 2, "Out")]))
    out = rp.State("out", "0", 1.0)
    expected = rp.chance(rp.AHEAD_WEDNESDAY, rp.ahead_features(out, 1))
    assert known.plays("r1", 3) == pytest.approx(expected)
    later = rp.chance(rp.AHEAD_WEDNESDAY, rp.ahead_features(out, 2))
    assert known.outlook("r1", 4, 3) == pytest.approx(later * known.per_game("r1", 3, later=True))


def test_wednesday_takes_the_bye_from_last_weeks_team() -> None:
    games = [game(1), game(1, "CCC", "DDD"), game(2), game(3), game(4)]
    rosters = [row("r1", 1), row("r1", 2, team="CCC")]  # to a team off in week 2
    known = knowing(make_stats(), make_reports(rosters=rosters, games=games))
    assert known.plays("r1", 2) > 0.0
    assert known.before_sunday().plays("r1", 2) == 0.0


def test_missed_games_are_counted_once_each() -> None:
    stats = make_stats(missing={2: {"r1"}, 3: {"r1"}})
    missed, share = make_reports().history(stats, "r1", 4)
    assert missed == 2
    assert share == pytest.approx(1 / 3)


@pytest.mark.parametrize("missed", [1, 2, 3, 7])
def test_the_streak_of_missed_games_is_a_feature_up_to_three(missed: int) -> None:
    streak = str(min(missed, 3))
    assert rp.this_week_features(make_reports(), "r1", 4, missed, 0.3) == {
        "none_missed": 1.0,
        f"streak_{streak}": 1.0,
        "share": 0.3,
    }
    assert rp.state(make_reports(), "r1", 3, missed, 0.3).streak == streak
    assert f"streak_{streak}" in rp.THIS_WEEK


def test_only_the_seasons_own_schedule_is_read(tmp_path: Path) -> None:
    other = {**game(1, "SEA", "SF"), "season": "2024"}
    _write_cache(
        tmp_path,
        {
            ("schedules", None): [game(1, "KC", "BUF"), other],
            ("weekly_rosters", 2025): [row("r1", 1, team="KC")],
            ("injuries", 2025): [injury("r1", 1, "Out")],
        },
    )
    assert rp.SeasonReports.load(tmp_path, 2025).playing == (frozenset({"KC", "BUF"}),)


def test_each_season_is_predicted_without_itself() -> None:
    rows = [
        reports_fit.Row({"a": 1.0}, season == 2020, 0.5, season)
        for season in (2020, 2021)
        for _ in range(20)
    ]
    found = reports_fit.fit(rows)
    assert found.brier > 0.7  # each season says the opposite of the other
    assert (found.baseline, found.seasons_better, found.seasons) == (0.25, 0, 2)


def test_the_fit_is_ridge_penalised() -> None:
    found = reports_fit.fit([reports_fit.Row({"a": 1.0}, True, 0.5, 2020) for _ in range(10)])
    weight = found.weights["a"]  # where 10 x (1 - p) = weight
    assert weight == pytest.approx(10 / (1 + math.exp(weight)))


def test_a_draw_is_divided_by_its_own_leagues_seats() -> None:
    def seat(league: str, number: int) -> SeatResult:
        first = _seat("a", {"star": 10.0})
        second = SeatSeason("b", (1.0,), 0, 0, False)
        return SeatResult(league, number, {"a": first, "b": second})

    results = [seat("small", 1), *[seat("big", n) for n in range(9)]]
    report = WaiverReport(WaiverBacktestConfig(), ("a", "b"), results)
    assert report.points_difference("a", "b") == pytest.approx((10.0, 10.0, 10.0))


# ------------------------------------------------------------------------ CLI


def _payloads(folder: Path, season: int = 2025) -> Path:
    folder.mkdir(exist_ok=True)
    for week in range(1, WEEKS + 1):
        rows = [
            {"player_id": p, "week": week, "stats": {"pts_std": base_points(p), "gp": 1},
             "player": {"position": "QB" if p.startswith("q") else
                        "WR" if p.startswith("w") else "RB", "team": "KC"}}
            for p in POSITIONS
            if p != "spare" or week % 2
        ]  # fmt: skip
        (folder / f"{season}-w{week:02d}.json").write_text(json.dumps(rows))
    projections = folder.parent / "projections.json"
    projections.write_text("[]")
    return projections


def test_the_command_with_reports(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    stats = make_stats()
    write_seasons(tmp_path / "seasons", [make_season(stats, league_hash=f"{i:016x}")
                                         for i in range(3)])  # fmt: skip
    projections = _payloads(tmp_path / "weekly")
    args = ["backtest", "waivers", "--seasons", str(tmp_path / "seasons"), "--season", "2025",
            "--weekly-stats", str(tmp_path / "weekly"), "--projections", str(projections),
            "--news", "reports", "--second-look",
            "--nflverse", str(_cache(tmp_path / "nfl"))]  # fmt: skip
    assert cli.main(args) == 0
    assert "Active managers only" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="nflverse fetch"):
        cli.main([*args[:-1], str(tmp_path / "nothing")])
    with pytest.raises(SystemExit, match="reports news"):
        cli.main([*args[:-5], "--second-look"])


def test_the_chance_fit_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    nfl = tmp_path / "nfl"
    tables: dict[tuple[str, int | None], list[dict[str, str]]] = {
        ("schedules", None): [
            {**game(w, "KC", "BUF"), "season": str(s)}
            for s in reports_fit.SEASONS
            for w in range(1, WEEKS + 1)
        ]
    }
    args = ["backtest", "chance-fit", "--weekly-stats", str(tmp_path / "weekly"),
            "--nflverse", str(nfl)]  # fmt: skip
    for season in reports_fit.SEASONS:
        projections = _payloads(tmp_path / "weekly", season)
        tables[("weekly_rosters", season)] = [{**r, "team": "KC"} for r in full_rosters()]
        tables[("injuries", season)] = [injury("r1", 2, "Out"), injury("spare", 2, "Out")]
        args += ["--projections", f"{season}={projections}"]
    _write_cache(nfl, tables)
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    for name in reports_fit.MODELS:
        assert f"{name}: Mapping[str, float] = {{" in out
    assert "of 5 seasons" in out
    with pytest.raises(SystemExit, match="missing 2024"):
        cli.main(args[:-2])
    with pytest.raises(SystemExit, match="SEASON=FILE"):
        cli.main([*args, "--projections", "nonsense"])
    with pytest.raises(SystemExit, match="no 2020-w01"):
        cli.main([*args[:3], str(tmp_path), *args[4:]])


def test_a_player_no_roster_names_is_not_fitted_on() -> None:
    stats = make_stats()
    reports = make_reports(rosters=[r for r in full_rosters() if r["sleeper_id"] != "r1"])
    assert not reports.listed("r1")
    everyone = reports_fit.rows_for(2024, stats, make_reports())["THIS_WEEK"]
    named = reports_fit.rows_for(2024, stats, reports)["THIS_WEEK"]
    assert len(everyone) - len(named) == WEEKS
    assert not any("roster_none" in r.features for r in named)


def test_fitting_one_season_or_nothing() -> None:
    with pytest.raises(ValueError, match="no rows"):
        reports_fit.fit([])
    rows = [reports_fit.Row({"a": 1.0}, i % 4 > 0, 0.5, 2020) for i in range(40)]
    found = reports_fit.fit(rows)
    assert 1 / (1 + math.exp(-found.weights["a"])) == pytest.approx(0.75, abs=0.05)
    assert found.brier < found.baseline


def test_trades_offer_no_report_news() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    add_trades_parser(parser.add_subparsers())
    with pytest.raises(SystemExit):
        parser.parse_args(["trades", "--news", "reports"])
