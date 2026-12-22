"""``backtest season``: draft, waivers and lineups together, on made-up leagues."""

from __future__ import annotations

import csv
import datetime as dt
import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ontheclock import cli
from ontheclock.backtest import whole, whole_cli, whole_report
from ontheclock.backtest.season import SeasonFormat
from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import (
    DraftPickRecord,
    DraftRecord,
    LeagueKindCode,
    LeagueSeason,
    TeamRecord,
    TeamWeek,
    Transaction,
    TransactionStatus,
    TransactionType,
    Week,
    write_seasons,
)
from ontheclock.nflverse.cache import sha256_of
from ontheclock.prediction.corpus import write_drafts
from ontheclock.prediction.dataset import AdpBook, DatasetConfig
from ontheclock.prediction.models import save_model
from ontheclock.waivers.knowledge import Knowledge, News
from ontheclock.waivers.replay import ReplayLeague
from ontheclock.waivers.reports import SeasonReports
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.stream_replay import StreamingHelper
from tests import backtest_helpers as h
from tests.prediction_helpers import follower
from tests.waiver_helpers import DRAFT, make_season, make_stats

# ----------------------------------------------- four teams, three weeks, by hand

SCORES = {
    "q1": 20.0, "r1": 5.0, "r9": 2.0,
    "q2": 12.0, "r2": 15.0, "x2": 0.5,
    "q3": 9.0, "r3": 3.0, "x3": 0.5,
    "q4": 14.0, "r4": 4.0, "x4": 0.5,
}  # fmt: skip
"""Every week the same. Team 1 has q1, r1, r9; the others a QB, an RB and a spare."""
ROSTERS = {1: ["q1", "r1", "r9"], **{t: [f"q{t}", f"r{t}", f"x{t}"] for t in (2, 3, 4)}}
DRAFTED = {
    1: ["q1", "r2", "r9"],
    2: ["q2", "r1", "x2"],
    3: ROSTERS[3],
    4: ROSTERS[4],
}
"""The replayed draft: our seat takes r2; team 2 gets r1 in his place."""
FORMAT = SeasonFormat(regular_weeks=2, playoff_teams=2)


def position(player: str) -> Position:
    return Position.QB if player.startswith("q") else Position.RB


def hand_stats(scores_in: Mapping[int, Mapping[str, float]] | None = None) -> SeasonStats:
    points = tuple({**SCORES, **(scores_in or {}).get(w, {})} for w in (1, 2, 3))
    return SeasonStats(
        points=points,
        positions={p: position(p) for p in SCORES},
        teams_playing=tuple(frozenset({"AAA"}) for _ in points),
        teams_seen={p: ((0, "AAA"),) for p in SCORES},
        preseason=dict(SCORES),
        active=tuple(frozenset(w) for w in points),
    )


def hand_season(stats: SeasonStats) -> LeagueSeason:
    weeks = []
    for week in (1, 2, 3):
        points = stats.week_points(week)
        teams = []
        for team, roster in ROSTERS.items():
            # Team 1's manager starts r9 instead of r1 in week 1 (3 points lost).
            back = "r9" if (team, week) == (1, 1) else roster[1]
            starters = (roster[0], back)
            teams.append(
                TeamWeek(
                    roster_id=team,
                    matchup_id=(team + 1) // 2,
                    points=sum(points[p] for p in starters),
                    starters=starters,
                    players=tuple(roster),
                )
            )
        weeks.append(Week(week=week, teams=tuple(teams)))
    picks = [
        DraftPickRecord(pick_no=i * 4 + t, round=i + 1, roster_id=t, player_id=roster[i])
        for t, roster in ROSTERS.items()
        for i in range(3)
    ]
    return LeagueSeason(
        league_hash="abababababababab",
        season="2025",
        kind=LeagueKindCode.REDRAFT,
        teams=4,
        roster_positions=("QB", "RB", "BN"),
        scoring={"rec": 1.0},
        settings={"playoff_week_start": 3.0, "playoff_teams": 2.0},
        draft=DraftRecord(
            type="snake", rounds=3, picks=tuple(sorted(picks, key=lambda p: p.pick_no))
        ),
        rosters=tuple(TeamRecord(roster_id=t, owner_hash=f"{t:016x}") for t in ROSTERS),
        weeks=tuple(weeks),
    )


def no_reports(weeks: int = 3) -> SeasonReports:
    games = [
        {
            "week": str(w), "home_team": "ARI", "away_team": "ATL", "weekday": "Sunday",
        }
        for w in range(1, weeks + 1)
    ]  # fmt: skip
    return SeasonReports.build([], [], games)


def hand_result(
    stats: SeasonStats | None = None, variant: whole.Variant | None = None
) -> dict[str, Any]:
    stats = stats or hand_stats()
    found = whole.league_result(
        hand_season(stats),
        stats,
        whole.CachedKnowledge(stats),
        no_reports(),
        {},
        1,
        DRAFTED,
        variant or whole.Variant(),
        fmt=FORMAT,
    )
    assert not isinstance(found, str), found
    return found


def totals(result: Mapping[str, Any], name: str) -> list[float]:
    return [sum(w.values()) for w in whole_report.week_points(result, name)]


def test_a_four_team_season_worked_out_by_hand() -> None:
    result = hand_result()
    # The manager: r9 started in week 1 (20+2), then r1 (20+5).
    assert totals(result, "real") == [22.0, 25.0, 25.0]
    # Our lineups on his roster: r1 every week.
    assert totals(result, "lineups-only") == [25.0, 25.0, 25.0]
    # Our draft has r2: 20+15.
    assert totals(result, "full") == [35.0, 35.0, 35.0]
    # No free agents, so no moves: no-waivers is full, no-draft is the manager's roster.
    assert totals(result, "no-waivers") == totals(result, "full")
    assert totals(result, "no-draft") == totals(result, "lineups-only")
    # With the manager's lineups our roster loses what he lost: 3 points in week 1.
    assert totals(result, "no-lineups") == [32.0, 35.0, 35.0]
    # Team 2 scores 27 (its real starters), 3 scores 12, 4 scores 18. With 35 a week we
    # win both regular weeks and the final: 2 wins, playoffs and title certain.
    zero = whole.SHIFTS.index(0.0)
    assert result["odds"]["full"][zero] == (2.0, 1.0, 1.0)
    # The manager's 22 and 25 lose to team 2's 27 only, make the final behind it and
    # lose it: whatever the schedule, always in the playoffs and never champion.
    wins, playoffs, title = result["odds"]["real"][zero]
    assert (playoffs, title) == (1.0, 0.0)
    assert 1.0 <= wins <= 2.0


def test_wins_and_playoff_places_on_a_known_schedule() -> None:
    points = np.array([[10.0, 10, 1], [20, 20, 1], [30, 5, 1], [1, 30, 1]])
    # Week 1: 0-1 and 2-3. Week 2: 0-2 and 1-3.
    schedule = np.array([[[1, 0, 3, 2], [2, 3, 0, 1], [-1, -1, -1, -1]]])
    fmt = SeasonFormat(regular_weeks=2, playoff_teams=2)
    # Wins: team 0: 1 (week 2), team 1: 1 (week 1), team 2: 1 (week 1), team 3: 1 (week 2).
    # All 1-1, so points decide: team 1 (40), then 2 (35).
    assert whole.odds(points, 1, fmt, schedule)[:2] == (1.0, 1.0)
    assert whole.odds(points, 0, fmt, schedule)[:2] == (1.0, 0.0)
    # The median game adds a win for scoring above the week's median (15; then 15).
    with_median = replace(fmt, median_game=True)
    assert whole.odds(points, 1, with_median, schedule)[0] == 3.0
    assert whole.odds(points, 0, with_median, schedule)[0] == 1.0


def test_playoff_weeks_use_the_best_expected_lineup_for_every_team() -> None:
    stats = hand_stats()
    season = hand_season(stats)
    weeks = list(season.weeks)
    final = weeks[2]
    empty = tuple(t.model_copy(update={"starters": ("0", "0")}) for t in final.teams)
    weeks[2] = final.model_copy(update={"teams": empty})  # everyone stopped playing
    season = season.model_copy(update={"weeks": tuple(weeks)})
    found = whole.league_result(
        season,
        stats,
        whole.CachedKnowledge(stats),
        no_reports(),
        {},
        1,
        DRAFTED,
        fmt=FORMAT,
    )
    assert not isinstance(found, str)
    # The manager's empty playoff lineup is replaced: q1+r1 again.
    assert whole.seat_points(found["arms"], "real", 2).tolist() == [22.0, 25.0, 25.0]
    assert found["odds"]["real"][whole.SHIFTS.index(0.0)][2] == 0.0


def test_the_same_arm_on_both_sides_is_exactly_zero() -> None:
    rows = [hand_result()]
    found = whole_report.compare(rows * 3, "full", "full", samples=200)
    assert found is not None
    assert found["points"] == 0.0
    assert found["points_range"] == [0.0, 0.0]
    assert found["wins"] == 0.0
    assert found["playoffs_range"] == [0.0, 0.0]


def planted(leagues: int = 40) -> list[dict[str, Any]]:
    """Leagues where ``full+variant`` is ``full`` plus 2 points a week, spread over its
    starters."""
    rng = np.random.default_rng(1)
    rows = []
    for i in range(leagues):
        arms: dict[str, list[dict[str, float]]] = {}
        for name in ("real", "lineups-only", "full", "no-draft"):
            arms[name] = [
                {f"p{j}": float(rng.uniform(5, 15)) for j in rng.choice(60, 8, replace=False)}
                for _ in range(3)
            ]
        arms["full+variant"] = [{p: v + 0.25 for p, v in w.items()} for w in arms["full"]]
        flat = [(1.0, 0.5, 0.1)] * len(whole.SHIFTS)
        rows.append(
            {
                "league": str(i),
                "active": True,
                "traded": False,
                "regular": 3,
                "positions": {f"p{j}": "RB" for j in range(60)},
                "arms": arms,
                "odds": {name: flat for name in arms},
            }
        )
    return rows


def test_a_planted_gain_of_two_points_is_recovered_inside_its_range() -> None:
    found = whole_report.compare(planted(), "full+variant", "full", samples=1000)
    assert found is not None
    assert found["points"] == pytest.approx(2.0)
    low, high = found["points_range"]
    assert 0.0 < low <= 2.0 <= high


def test_weeks_are_compared_in_blocks() -> None:
    rows = planted(4)
    found = whole_report.compare(rows, "full+variant", "full", block=(1, 2), samples=100)
    assert found is not None
    assert found["points"] == pytest.approx(2.0)
    assert "wins" not in found
    assert whole_report.compare(rows, "full", "real", block=(5, 9)) is None
    table = whole_report.report(rows, samples=100)
    text = whole_report.format_report(table)
    assert "one season" in text.lower()
    assert whole_report.TITLE_NOTE in text
    assert "weeks 1-4" in text
    assert "weeks 5-9" not in text  # no such weeks in these leagues


# ------------------------------------------------- moves, and nothing from the future


def played(stats: SeasonStats, **kwargs: Any) -> list[dict[str, float]]:
    season = make_season(stats)
    found = whole.league_result(
        season,
        stats,
        whole.CachedKnowledge(stats),
        no_reports(4),
        {},
        1,
        DRAFT,
        fmt=SeasonFormat(regular_weeks=3, playoff_teams=2),
        **kwargs,
    )
    assert not isinstance(found, str), found
    return list(found["arms"]["full"])


def test_the_helper_moves_and_later_results_change_nothing_earlier() -> None:
    stats = make_stats(star_from=1)
    weeks = played(stats)
    assert any("star" in week for week in weeks[1:])  # it claimed the free agent
    # Week 3 and 4 results turned upside down: weeks 1 and 2 are exactly as before.
    changed = replace(
        stats,
        points=(
            *stats.points[:2],
            *({p: 40.0 - v for p, v in w.items()} for w in stats.points[2:]),
        ),
    )
    assert played(changed)[:2] == weeks[:2]


def test_a_variant_is_played_beside_the_app() -> None:
    stats = make_stats(star_from=1)
    season = make_season(stats)
    never = whole.Variant(waiver_floor=10_000.0)
    found = whole.league_result(
        season,
        stats,
        whole.CachedKnowledge(stats),
        no_reports(4),
        {},
        1,
        DRAFT,
        never,
        fmt=SeasonFormat(regular_weeks=3, playoff_teams=2),
    )
    assert not isinstance(found, str)
    assert found["arms"]["full+variant"] == found["arms"]["no-waivers"]
    assert found["arms"]["full"] != found["arms"]["no-waivers"]
    assert never.helper().min_gain == 10_000.0
    assert whole.Variant(max_moves=0).helper().max_moves == 0
    assert not whole.Variant()


def test_a_given_weekly_number_replaces_this_weeks_estimate() -> None:
    stats = make_stats()
    plain = whole.CachedKnowledge(stats)
    given = whole.WeekPointsKnowledge(stats, given={2: {"r1": 100.0}}, ppr=plain)
    assert given.expected("r1", 2) == pytest.approx(given.plays("r1", 2) * 100.0)
    assert given.expected("r1", 3) == plain.expected("r1", 3)
    assert given.expected("r2", 2) == plain.expected("r2", 2)
    assert given.outlook("r1", 3, 2) == plain.outlook("r1", 3, 2)


def test_cached_knowledge_reads_as_knowledge_does() -> None:
    stats = make_stats()
    plain, cached = Knowledge(stats), whole.CachedKnowledge(stats)
    for week in (1, 2, 3):
        for player in ("q1", "r2", "star"):
            assert cached.expected(player, week) == plain.expected(player, week)
            assert cached.expected(player, week) == plain.expected(player, week)
            assert cached.outlook(player, week + 1, week) == plain.outlook(player, week + 1, week)
    assert cached.before_sunday() is cached.before_sunday()
    assert cached.before_sunday().news is News.RESULTS


def test_players_a_rival_got_instead_are_taken_like_the_ones_he_lost() -> None:
    stats = hand_stats()
    season = hand_season(stats)
    lg = ReplayLeague.build(season, stats)
    assert whole.stand_ins(DRAFTED, lg, 1) == {"r1": "r2"}
    arm = whole.Season(lg, 1, no_reports(), whole.CachedKnowledge(stats)).play(
        DRAFTED[1], StreamingHelper({}), {"r1": "r2"}
    )
    assert [sorted(w) for w in arm] == [["q1", "r2"]] * len(arm)


# ----------------------------------------------------------------- which leagues


def test_leagues_that_cant_be_replayed_say_why() -> None:
    good = long_season("aaaaaaaaaaaaaaaa")
    assert whole.why_not(good) is None
    assert whole.seat_of(good) in range(1, 9)
    assert whole.seat_of(good.model_copy(update={"rosters": ()})) is None
    bad: dict[str, dict[str, Any]] = {
        "not redraft": {"best_ball": True},
        "lineup slots": {"roster_positions": ("QB", "IDP_FLEX")},
        "not a snake draft": {"draft": None},
        "league size": {"teams": 6},
        "started late": {"settings": {**good.settings, "start_week": 3.0}},
        "weeks missing": {"weeks": good.weeks[:10]},
        "playoff format": {"settings": {"playoff_week_start": 13.0}},
    }
    for why, change in bad.items():
        assert whole.why_not(good.model_copy(update=change)) == why
    assert good.draft is not None
    picks = good.draft.picks
    for why, changed in {
        "keepers": (picks[0].model_copy(update={"is_keeper": True}), *picks[1:]),
        "incomplete draft": picks[1:],
        "pick numbers": (picks[0].model_copy(update={"pick_no": 999}), *picks[1:]),
        "a player drafted twice": (
            picks[0].model_copy(update={"player_id": picks[1].player_id}),
            *picks[1:],
        ),
    }.items():
        draft = good.draft.model_copy(update={"picks": changed})
        assert whole.why_not(good.model_copy(update={"draft": draft})) == why
    silent = tuple(
        w.model_copy(
            update={"teams": tuple(t.model_copy(update={"starters": ("0",)}) for t in w.teams)}
        )
        for w in good.weeks
    )
    assert whole.why_not(good.model_copy(update={"weeks": silent})) == "week 1 not played"
    for settings in ({"playoff_round_type": 2.0}, {"playoff_teams": 20.0}):
        assert whole.season_format(good.model_copy(update={"settings": settings})) is None


# ------------------------------------------------------------------ command line

TEAMS = 8
ROUNDS = 8
KICKOFF = dt.date(2025, 9, 4)
BIG = 100


def big_rows(*, adp: bool, week: int = 0) -> list[dict[str, Any]]:
    out = []
    for n in range(1, BIG + 1):
        points = 300.0 - 2.0 * n
        stats: dict[str, Any] = {"pts_std": points if adp else points / 17 + (n + week) % 7}
        stats["rec"] = 0.0
        if adp:
            stats["adp_ppr"] = float(n)
        else:
            stats["gms_active"] = 1.0
        out.append(
            {
                "player_id": f"p{n}",
                "stats": stats,
                "player": {
                    "first_name": "Player",
                    "last_name": str(n),
                    "position": h.position(n).value,
                    "team": "KC",
                },
                "category": "proj" if adp else "stat",
                "season": "2025",
                "week": None if adp else week,
            }
        )
    return out


def big_order() -> list[int]:
    skill = [n for n in range(1, BIG + 1) if h.position(n) not in (Position.K, Position.DEF)]
    late = [n for n in range(1, BIG + 1) if h.position(n) in (Position.K, Position.DEF)]
    return [*skill[: TEAMS * (ROUNDS - 2)], *late[: TEAMS * 2]]


def long_season(league_hash: str) -> LeagueSeason:
    order = big_order()
    picks = []
    rosters: dict[int, list[str]] = {t: [] for t in range(1, TEAMS + 1)}
    for k, n in enumerate(order, start=1):
        rnd, place = divmod(k - 1, TEAMS)
        team = place + 1 if rnd % 2 == 0 else TEAMS - place
        rosters[team].append(f"p{n}")
        picks.append(DraftPickRecord(pick_no=k, round=rnd + 1, roster_id=team, player_id=f"p{n}"))
    weeks = tuple(
        Week(
            week=w,
            teams=tuple(
                TeamWeek(
                    roster_id=t,
                    matchup_id=(t + 1) // 2,
                    points=80.0 + t,
                    starters=tuple(roster[:6]),
                    players=tuple(roster),
                    player_points={p: 10.0 for p in roster},
                )
                for t, roster in rosters.items()
            ),
        )
        for w in range(1, 18)
    )
    return LeagueSeason(
        league_hash=league_hash,
        season="2025",
        kind=LeagueKindCode.REDRAFT,
        teams=TEAMS,
        roster_positions=("QB", "RB", "WR", "TE", "FLEX", "K", "DEF", "BN"),
        scoring={"rec": 1.0},
        settings={"playoff_week_start": 15.0, "playoff_teams": 4.0, "waiver_type": 0.0},
        draft=DraftRecord(type="snake", rounds=ROUNDS, picks=tuple(picks)),
        rosters=tuple(TeamRecord(roster_id=t, owner_hash=f"{t:016x}") for t in rosters),
        weeks=weeks,
    )


def hashes(tune: bool, count: int) -> list[str]:
    from ontheclock.sealed import in_tune_part

    out: list[str] = []
    i = 0
    while len(out) < count:
        i += 1
        name = f"{i:016x}"
        if in_tune_part(whole_cli._Key(name)) is tune:
            out.append(name)
    return out


def write_cache(root: Path, tables: Mapping[tuple[str, int | None], list[dict[str, str]]]) -> None:
    manifest = {}
    for (table, season), rows in tables.items():
        name = f"{table}.csv" if season is None else f"{table}_{season}.csv"
        path = root / table / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        manifest[table if season is None else f"{table}/{season}"] = {
            "table": table, "season": season, "file": name, "url": "u", "fetched_at": "t",
            "sha256": sha256_of(path), "bytes": path.stat().st_size, "rows": len(rows),
        }  # fmt: skip
    (root / "manifest.json").write_text(json.dumps(manifest))


def shuffled() -> list[int]:
    """The board with every four picks reversed: the drafts of earlier weeks."""
    board = big_order()
    return [n for start in range(0, len(board), 4) for n in board[start : start + 4][::-1]]


@pytest.fixture
def command(tmp_path: Path) -> list[str]:
    """The command's inputs for two tune leagues and one held out."""
    seasons = tmp_path / "seasons"
    write_seasons(seasons, [long_season(n) for n in [*hashes(True, 2), *hashes(False, 8)]])
    games = [
        {
            "season": "2025", "game_type": "REG", "week": str(w), "home_team": "KC",
            "away_team": "BUF", "weekday": "Sunday",
            "gameday": str(KICKOFF + dt.timedelta(weeks=w - 1)), "gametime": "13:00",
        }
        for w in range(1, 18)
    ]  # fmt: skip
    roster = [
        {
            "game_type": "REG", "week": str(w), "gsis_id": f"gp{n}", "sleeper_id": f"p{n}",
            "status": "ACT", "team": "KC",
        }
        for w in range(1, 18)
        for n in range(1, BIG + 1)
    ]  # fmt: skip
    injury = {
        "game_type": "REG", "week": "1", "gsis_id": "gp1", "report_status": "Questionable",
        "practice_status": "Limited",
    }  # fmt: skip
    write_cache(
        tmp_path / "nflverse",
        {
            ("schedules", None): games,
            ("weekly_rosters", 2025): roster,
            ("injuries", 2025): [injury],
        },
    )
    weekly = tmp_path / "weekly"
    weekly.mkdir()
    for w in range(1, 18):
        (weekly / f"2025-w{w:02d}.json").write_text(json.dumps(big_rows(adp=False, week=w)))
    projections = tmp_path / "projections.json"
    projections.write_text(json.dumps(big_rows(adp=True)))
    models = tmp_path / "models"
    save_model(follower(2.0), models / "archetypes.json")
    info = {
        "max_rounds": 20, "min_teams": 4, "max_teams": 12,
        "split_plan": {"test_season": "2025", "by_hash": False, "test_share": 0.2},
    }  # fmt: skip
    (models / "report.json").write_text(json.dumps({"info": info}))
    drafts = [
        h.draft(
            big_order() if week == 36 else shuffled(),
            draft_hash=f"adp{i}",
            week=f"2025-W{week}",
            teams=TEAMS,
            rounds=ROUNDS,
        )
        for week, first in ((33, 0), (35, 30), (36, 60))
        for i in range(first, first + 30)
    ]
    corpus = tmp_path / "corpus"
    write_drafts(corpus, drafts)
    return [
        "backtest", "season", "--seasons", str(seasons), "--season", "2025",
        "--projections", str(projections), "--weekly-stats", str(weekly),
        "--nflverse", str(tmp_path / "nflverse"), "--models", str(models),
        "--corpus", str(corpus), "--work", str(tmp_path / "work"), "--runs", "10",
    ]  # fmt: skip


def test_the_command_line_plays_resumes_and_reports(
    command: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "report.json"
    assert cli.main([*command, "--max-leagues", "1", "--out", str(out)]) == 0
    first = capsys.readouterr()
    assert "1 leagues, 0 already played" in first.err
    assert "what the draft advice adds" in first.out
    assert json.loads(out.read_text())["all"]["seats"] == 1
    # A torn line (a run killed mid-write) is played again; the finished one is kept.
    results = tmp_path / "work" / "leagues.jsonl"
    with results.open("a") as fh:
        fh.write('{"league": "tor')
    assert cli.main(command) == 0
    second = capsys.readouterr()
    assert "2 leagues, 1 already played" in second.err
    assert "all (2 seats)" in second.out


def test_the_command_line_runs_a_variant_in_worker_processes(
    command: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    points = tmp_path / "week.json"
    points.write_text(json.dumps({"2": {"p1": 30.0}}))
    args = [*command, "--workers", "2", "--waiver-floor", "5", "--week-points", str(points)]
    assert cli.main(args) == 0
    assert "the variant, whole app" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="other settings"):
        cli.main(command)


def test_held_out_leagues_need_a_flag_and_get_a_warning(
    command: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    held = [*command, "--part", "test", "--max-leagues", "1"]
    with pytest.raises(SystemExit, match="--open-held-out"):
        cli.main(held)
    assert cli.main([*held, "--open-held-out"]) == 0
    assert "held-out" in capsys.readouterr().err


def test_the_command_line_refuses_bad_settings(command: list[str], tmp_path: Path) -> None:
    for extra, why in (
        (["--workers", "0"], "workers"),
        (["--max-leagues", "0"], "max-leagues"),
        (["--time-budget-min", "0"], "time-budget"),
    ):
        with pytest.raises(SystemExit, match=why):
            cli.main([*command, *extra])
    bad = tmp_path / "bad.json"
    bad.write_text("[1]")
    with pytest.raises(SystemExit, match="not week"):
        whole_cli.read_week_points(bad)
    with pytest.raises(SystemExit, match="schedule"):
        whole_cli.kickoff(tmp_path / "nowhere", "2025")
    models = Path(command[command.index("--models") + 1])
    info = json.loads((models / "report.json").read_text())
    info["info"]["split_plan"] = {"test_season": "2025", "by_hash": True, "test_share": 0.2}
    (models / "report.json").write_text(json.dumps(info))
    with pytest.raises(SystemExit, match="trained on"):
        cli.main(command)


def test_the_draft_week_is_read_from_the_pick_order() -> None:
    board = big_order()
    drafts = [
        h.draft(board, draft_hash=f"a{i}", week="2025-W36", teams=TEAMS, rounds=ROUNDS)
        for i in range(30)
    ]
    book = AdpBook.build(drafts, DatasetConfig())
    season = long_season("aaaaaaaaaaaaaaaa")
    assert whole.draft_week(season, book, KICKOFF) == "2025-W36"
    assert whole.drafted_late(season, book, KICKOFF)
    assert whole.draft_week(season, AdpBook({}), KICKOFF) is None
    early = int(dt.datetime(2025, 8, 1, tzinfo=dt.UTC).timestamp() // 60)
    move = Transaction(
        type=TransactionType.FREE_AGENT,
        status=TransactionStatus.COMPLETE,
        week=1,
        created_min=early,
    )
    weeks = (season.weeks[0].model_copy(update={"transactions": (move,)}), *season.weeks[1:])
    assert not whole.drafted_late(season.model_copy(update={"weeks": weeks}), book, KICKOFF)
