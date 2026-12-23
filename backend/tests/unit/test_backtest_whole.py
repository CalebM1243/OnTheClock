"""``backtest season``: draft, waivers and lineups together, on made-up leagues."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from ontheclock import cli, sealed
from ontheclock.backtest import (
    replay,
    run,
    whole,
    whole_attention,
    whole_cli,
    whole_report,
)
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
from ontheclock.waivers.replay import Claim, ReplayLeague, SeatView, _Seat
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


# ------------------------------------------------------- the one look and old results


def test_a_season_kept_for_one_look_is_refused_before_anything_is_read(
    command: list[str], tmp_path: Path
) -> None:
    kept = [*command]
    kept[kept.index("--season") + 1] = "2026"
    kept[kept.index("--seasons") + 1] = str(tmp_path / "nothing-there")
    with pytest.raises(SystemExit, match="one look"):
        cli.main(kept)
    assert not (tmp_path / "work").exists()


def test_changed_code_or_inputs_refuse_old_results(
    command: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    one = [*command, "--max-leagues", "1"]
    assert cli.main(one) == 0
    projections = Path(command[command.index("--projections") + 1])
    before = projections.read_text()
    projections.write_text(before + " ")
    with pytest.raises(SystemExit, match="other settings"):
        cli.main(one)
    projections.write_text(before)
    weekly = Path(command[command.index("--weekly-stats") + 1])
    (weekly / "2025-w01.json").rename(weekly / "2025-w01.old")
    with pytest.raises(SystemExit, match="other settings"):
        cli.main(one)
    (weekly / "2025-w01.old").rename(weekly / "2025-w01.json")
    assert cli.main(one) == 0
    monkeypatch.setattr(whole_cli, "code_version", lambda: "changed")
    with pytest.raises(SystemExit, match="other settings"):
        cli.main(one)


def test_the_code_version_follows_the_source(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n")
    first = whole_cli.code_version(tmp_path)
    (tmp_path / "a.py").write_text("x = 2\n")
    assert whole_cli.code_version(tmp_path) != first
    with pytest.raises(SystemExit, match="can't be read"):
        whole_cli.digest(tmp_path / "missing")


def test_a_stopped_run_says_how_much_is_missing(command: list[str], tmp_path: Path) -> None:
    assert cli.main([*command, "--max-leagues", "1"]) == 0
    out = tmp_path / "part.json"
    assert cli.main([*command, "--time-budget-min", "1e-9", "--out", str(out)]) == 0
    assert json.loads(out.read_text())["not_played"] == 1


# ------------------------------------------------------------------- which leagues


def adp_book() -> AdpBook:
    drafts = [
        h.draft(
            big_order() if week == 36 else shuffled(),
            draft_hash=f"adp{week}-{i}",
            week=f"2025-W{week}",
            teams=TEAMS,
            rounds=ROUNDS,
        )
        for week in (33, 35, 36)
        for i in range(30)
    ]
    return AdpBook.build(drafts, DatasetConfig())


def reordered(season: LeagueSeason) -> LeagueSeason:
    """The same league drafted from the earlier weeks' order."""
    assert season.draft is not None
    ids = {f"p{a}": f"p{b}" for a, b in zip(big_order(), shuffled(), strict=True)}
    picks = tuple(p.model_copy(update={"player_id": ids[p.player_id]}) for p in season.draft.picks)
    return season.model_copy(update={"draft": season.draft.model_copy(update={"picks": picks})})


def test_only_this_seasons_late_one_quarterback_leagues_are_read(tmp_path: Path) -> None:
    names = hashes(True, 9)
    good = [long_season(n) for n in names[:5]]
    superflex = long_season(names[5])
    superflex = superflex.model_copy(
        update={"roster_positions": (*superflex.roster_positions, "SUPER_FLEX")}
    )
    early = reordered(long_season(names[6]))
    last_year = long_season(names[7]).model_copy(update={"season": "2024"})
    held = long_season(hashes(False, 1)[0])
    write_seasons(tmp_path, [*good, superflex, early, last_year, held])
    args = argparse.Namespace(
        seasons=tmp_path,
        season="2025",
        part="tune",
        any_draft_date=False,
        max_leagues=None,
    )
    jobs, left = whole_cli.select(args, adp_book(), KICKOFF)
    ordered = sorted(names[:5], key=lambda n: whole.draw("order", n))
    assert ordered != sorted(ordered)
    assert [n for n, _ in jobs] == ordered
    assert left == {"superflex": 1, "drafted early": 1}
    args.max_leagues = 2
    assert [n for n, _ in whole_cli.select(args, adp_book(), KICKOFF)[0]] == ordered[:2]
    args.max_leagues, args.any_draft_date = None, True
    assert len(whole_cli.select(args, adp_book(), KICKOFF)[0]) == 7


def test_sealed_leagues_are_never_picked(tmp_path: Path) -> None:
    held = hashes(False, 40)
    name = next(n for n in held if sealed.is_sealed(whole_cli._Key(n)))
    other = next(n for n in held if not sealed.is_sealed(whole_cli._Key(n)))
    write_seasons(tmp_path, [long_season(name), long_season(other)])
    args = argparse.Namespace(
        seasons=tmp_path, season="2025", part="test", any_draft_date=True, max_leagues=None
    )
    assert [n for n, _ in whole_cli.select(args, AdpBook({}), KICKOFF)[0]] == [other]


def test_a_model_trained_on_the_season_or_later_is_refused(command: list[str]) -> None:
    models = Path(command[command.index("--models") + 1])
    for plan in (
        {"test_season": "2026", "by_hash": False, "test_share": 0.2},
        {"test_season": "2025", "by_hash": True, "test_share": 0.2},
    ):
        info = json.loads((models / "report.json").read_text())
        info["info"]["split_plan"] = plan
        (models / "report.json").write_text(json.dumps(info))
        fresh = [*command]
        fresh[fresh.index("--work") + 1] += f"{plan['test_season']}{plan['by_hash']}"
        with pytest.raises(SystemExit, match="trained on"):
            cli.main(fresh)


def test_our_draft_is_made_from_the_seats_own_column(
    command: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    ranked: list[int] = []
    played: list[int] = []
    rank, play = run._drafter, replay.replay

    def spy_rank(strategy: Any, draft: Any, column: int, *args: Any) -> Any:
        ranked.append(column)
        return rank(strategy, draft, column, *args)

    def spy_play(draft: Any, column: int, *args: Any, **kwargs: Any) -> Any:
        played.append(column)
        return play(draft, column, *args, **kwargs)

    monkeypatch.setattr(whole, "_drafter", spy_rank)
    monkeypatch.setattr(whole, "replay_draft", spy_play)
    assert cli.main(command) == 0
    # long_season: team t picks t-th in round 1.
    seats = sorted(s for n in hashes(True, 2) if (s := whole.seat_of(long_season(n))) is not None)
    assert sorted(ranked) == sorted(played) == seats
    assert seats != [1, 1]


def test_a_third_round_reversal_is_understood() -> None:
    season = long_season("aaaaaaaaaaaaaaaa")
    assert season.draft is not None
    picks = []
    for p in season.draft.picks:
        place = (p.pick_no - 1) % TEAMS
        backwards = p.round == 2 or (p.round > 2 and p.round % 2 == 1)
        team = TEAMS - place if backwards else place + 1
        picks.append(p.model_copy(update={"roster_id": team}))
    season = season.model_copy(
        update={"draft": season.draft.model_copy(update={"picks": tuple(picks)})}
    )
    data: Any = SimpleNamespace(players=dict)
    draft = whole.corpus_draft(season, data, "2025-W36")
    assert not isinstance(draft, str), draft
    assert draft.reversal_round == 3


# ----------------------------------------------------------------------- the replay


def reports_out(player: str, week: int, weekday: str = "Sunday") -> SeasonReports:
    games = [
        {"week": str(w), "home_team": "ARI", "away_team": "ATL", "weekday": weekday}
        for w in (1, 2, 3)
    ]
    roster = [
        {
            "game_type": "REG",
            "week": str(w),
            "gsis_id": f"g{player}",
            "sleeper_id": player,
            "status": "ACT",
            "team": "ARI",
        }
        for w in (1, 2, 3)
    ]
    injury = {
        "game_type": "REG",
        "week": str(week),
        "gsis_id": f"g{player}",
        "report_status": "Out",
        "practice_status": "",
    }
    return SeasonReports.build([injury], roster, games)


def reserve(*players: str) -> SeasonReports:
    games = [{"week": "1", "home_team": "ARI", "away_team": "ATL", "weekday": "Sunday"}]
    rows = [
        {
            "game_type": "REG",
            "week": "1",
            "gsis_id": f"g{p}",
            "sleeper_id": p,
            "status": "RES",
            "team": "ARI",
        }
        for p in players
    ]
    return SeasonReports.build([], rows, games)


def test_reserve_players_fill_only_the_ir_spots_there_are() -> None:
    stats = hand_stats()
    season = hand_season(stats)
    with_ir = season.model_copy(update={"roster_positions": ("QB", "RB", "BN", "IR")})

    def cap(of: LeagueSeason, reports: SeasonReports, week: int = 1) -> int:
        lg = ReplayLeague.build(of, stats)
        played = whole.Season(lg, 1, reports, whole.CachedKnowledge(stats))
        return played.cap({"q1", "r1", "r9"}, week) - lg.roster_cap

    assert cap(with_ir, reserve()) == 0
    assert cap(with_ir, reserve("r9")) == 1
    assert cap(with_ir, reserve("r9", "r1")) == 1
    assert cap(with_ir, reserve("r9"), week=0) == 0
    assert cap(season, reserve("r9")) == 0
    # A crawled Sleeper league says how many IR spots it has in its settings only.
    sleeper = season.model_copy(update={"settings": {**season.settings, "reserve_slots": 2.0}})
    assert cap(sleeper, reserve("r9", "r1", "q1")) == 2


class Recorder(StreamingHelper):
    """Records what each waiver run saw; claims ``second`` at the look before Sunday."""

    def __init__(self, second: Claim | None = None) -> None:
        super().__init__({})
        object.__setattr__(self, "seen", [])
        object.__setattr__(self, "second", second)

    def claims(self, view: SeatView) -> list[Claim]:
        seen: list[SeatView] = self.seen  # type: ignore[attr-defined]
        seen.append(view)
        second: Claim | None = self.second  # type: ignore[attr-defined]
        if len(seen) == 2 and second is not None:
            return [second]
        return []


def with_free_agent() -> tuple[SeasonStats, ReplayLeague]:
    stats = hand_stats()
    stats = replace(
        stats,
        points=tuple({**w, "x9": 1.0} for w in stats.points),
        positions={**stats.positions, "x9": Position.RB},
        teams_seen={**stats.teams_seen, "x9": ((0, "AAA"),)},
        preseason={**stats.preseason, "x9": 1.0},
        active=tuple(w | {"x9"} for w in stats.active),
    )
    season = hand_season(stats).model_copy(update={"settings": {
        "playoff_week_start": 3.0, "playoff_teams": 2.0,
        "waiver_type": 2.0, "waiver_budget": 100.0,
    }})  # fmt: skip
    return stats, ReplayLeague.build(season, stats)


def test_the_look_before_sunday_moves_players_for_free() -> None:
    stats, lg = with_free_agent()
    helper = Recorder(Claim(add="x9", drop="r9", bid=7))
    monday = reports_out("x9", 9, weekday="Monday")  # only a Monday player is still free
    played = whole.Season(lg, 1, monday, whole.CachedKnowledge(stats))
    played.play(["q1", "r1", "r9"], helper)
    seen: list[SeatView] = helper.seen  # type: ignore[attr-defined]
    assert "x9" in seen[2].roster
    assert "r9" not in seen[2].roster
    assert seen[2].budget == seen[0].budget


def test_a_rivals_stand_in_is_not_free() -> None:
    stats, lg = with_free_agent()
    helper = Recorder()
    played = whole.Season(lg, 1, no_reports(), whole.CachedKnowledge(stats))
    played.play(["q1", "r1", "r9"], helper, {"x9": "r2"})
    assert "x9" not in helper.seen[0].free  # type: ignore[attr-defined]
    helper = Recorder()
    played.play(["q1", "r1", "r9"], helper)
    assert "x9" in helper.seen[0].free  # type: ignore[attr-defined]


def test_the_roster_is_trimmed_before_both_looks(monkeypatch: pytest.MonkeyPatch) -> None:
    stats, lg = with_free_agent()
    played = whole.Season(lg, 1, no_reports(), whole.CachedKnowledge(stats))
    state = _Seat({"q1", "r1", "r9", "x9"}, 100)
    played._trim(1, state, frozenset(), played.knowledge, 0)
    assert len(state.roster) == played.cap(state.roster, 0)
    calls: list[tuple[int, int]] = []
    trim = whole.Season._trim

    def spy(self: whole.Season, week: int, *args: Any) -> None:
        calls.append((week, args[-1]))
        trim(self, week, *args)

    monkeypatch.setattr(whole.Season, "_trim", spy)
    played.play(["q1", "r1", "r9"], Recorder())
    assert calls[:4] == [(1, 0), (1, 1), (2, 1), (2, 2)]


def test_the_lineup_reads_this_weeks_injury_report() -> None:
    stats = hand_stats()
    reports = reports_out("r1", 2)
    knowledge = whole.CachedKnowledge(stats, news=News.REPORTS, reports=reports)
    early = knowledge.expected("r1", 2)
    assert early > 0
    assert knowledge.before_sunday().expected("r1", 2) < early / 5  # not one shared cache
    assert knowledge.expected("r1", 2) == early
    lg = ReplayLeague.build(hand_season(stats), stats)
    played = whole.Season(lg, 1, reports, knowledge).play(["q1", "r1", "r9"], None)
    assert sorted(played[1]) == ["q1", "r9"]
    assert sorted(played[0]) == ["q1", "r1"]


def test_each_arm_plays_its_own_roster_and_stand_ins(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[list[str], bool, Any]] = []
    play = whole.Season.play

    def spy(
        self: whole.Season, initial: Any, helper: Any, stand_ins: Any = None, knowledge: Any = None
    ) -> Any:
        calls.append((sorted(initial), helper is None, stand_ins))
        return play(self, initial, helper, stand_ins, knowledge)

    monkeypatch.setattr(whole.Season, "play", spy)
    hand_result()
    ours, theirs, swaps = sorted(DRAFTED[1]), sorted(ROSTERS[1]), {"r1": "r2"}
    assert calls == [(ours, False, swaps), (theirs, False, None), (ours, True, swaps)]


def test_playoff_and_derived_weeks_are_taken_from_the_right_arms() -> None:
    def weeks(*values: float) -> list[dict[str, float]]:
        return [{"p": v} for v in values]

    arms = {
        "real": weeks(10, 11, 12),
        "lineups-only": weeks(20, 22, 24),
        "full": weeks(50, 50, 50),
    }
    assert whole.seat_points(arms, "real", 2).tolist() == [10, 11, 24]
    assert whole.seat_points(arms, "no-lineups", 2).tolist() == [40, 39, 50]


def test_the_last_regular_week_counts_rivals_real_starters() -> None:
    stats = hand_stats()
    lg = replace(ReplayLeague.build(hand_season(stats), stats), weeks=(1, 2, 3))
    fmt = SeasonFormat(regular_weeks=1, playoff_teams=2)
    points = whole.rival_points(lg, whole.CachedKnowledge(stats), fmt)
    assert points[0].tolist() == [22.0, 25.0, 25.0]


def test_a_given_number_is_still_weighed_by_the_chance_he_plays(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stats = make_stats()
    plain = whole.CachedKnowledge(stats)
    monkeypatch.setattr(whole.WeekPointsKnowledge, "plays", lambda *_: 0.5)
    given = whole.WeekPointsKnowledge(stats, given={2: {"r1": 100.0}}, ppr=plain)
    assert given.expected("r1", 2) == pytest.approx(50.0)


def test_only_the_seats_own_trade_marks_it() -> None:
    stats = hand_stats()
    for teams, traded in (((3, 4), False), ((1, 3), True)):
        season = hand_season(stats)
        trade = Transaction(
            type=TransactionType.TRADE,
            status=TransactionStatus.COMPLETE,
            week=1,
            roster_ids=teams,
        )
        weeks = (season.weeks[0].model_copy(update={"transactions": (trade,)}), *season.weeks[1:])
        found = whole.league_result(
            season.model_copy(update={"weeks": weeks}),
            stats,
            whole.CachedKnowledge(stats),
            no_reports(),
            {},
            1,
            DRAFTED,
            fmt=FORMAT,
        )
        assert not isinstance(found, str)
        assert found["traded"] is traded


# ------------------------------------------------------------------------ the ranges


def rows_for(
    count: int, real: Mapping[str, float], full: Mapping[str, float], extra_in: int = 0
) -> list[dict[str, Any]]:
    """``count`` leagues of one week; the first ``extra_in`` give ``full`` one more
    starter. Wins rise with the points shift."""
    table = [(5.0 + 0.1 * s, 0.5 + 0.01 * s, 0.1) for s in whole.SHIFTS]
    out = []
    for i in range(count):
        ours = {**full, **({"extra": 10.0} if i < extra_in else {})}
        arms = {"real": [dict(real)], "full": [ours]}
        arms["lineups-only"] = arms["no-draft"] = [dict(real)]
        out.append(
            {
                "league": str(i),
                "active": i % 2 == 0,
                "traded": i % 4 == 0,
                "regular": 1,
                "positions": {p: "RB" for p in ("p0", "hero", "extra")},
                "arms": arms,
                "odds": {name: table for name in arms},
            }
        )
    return out


def test_a_gain_carried_by_one_player_may_be_nothing() -> None:
    found = whole_report.compare(rows_for(40, {"p0": 10.0}, {"hero": 30.0}), "full", "real")
    assert found is not None
    assert found["points"] == pytest.approx(20.0)
    low, high = found["points_range"]
    assert low == pytest.approx(0.0, abs=1.0)
    assert high > 30.0
    # Wins follow the resampled gain through the odds table.
    assert found["wins_range"][1] - found["wins_range"][0] > 0.5


def test_leagues_are_resampled_and_average_starters_are_not() -> None:
    rows = rows_for(20, {"p0": 10.0}, {"p0": 10.0}, extra_in=10)
    for row in rows:
        row["positions"]["extra"] = "RB"
    found = whole_report.compare(rows, "full", "real")
    assert found is not None
    low, high = found["points_range"]
    assert 0.0 < low < found["points"] < high < 10.0
    certain = whole_report.compare(rows_for(9, {"p0": 10.0}, {"p0": 10.0}, 9), "full", "real")
    assert certain is not None
    assert certain["points_range"] == pytest.approx([10.0, 10.0])


def test_each_group_holds_only_its_own_teams() -> None:
    rows = rows_for(8, {"p0": 10.0}, {"p0": 10.0})
    keen = {"dead_starts": 0, "move_weeks": 11, "weeks": 11, "first_kdef_from_end": 1, "adds": 30}
    for row in rows[:3]:
        row["signals"] = keen
    rows[3]["signals"] = {**keen, "dead_starts": 2, "move_weeks": 7}
    found = whole_report.report(rows, samples=50)
    assert {name: group["seats"] for name, group in found.items()} == {
        "competitive": 3,
        "looser": 4,
        "strictest": 3,
        "all": 8,
        "active": 4,
        "active, no trades": 2,
    }
    assert next(iter(found)) == "competitive"


# ----------------------------------------------------------------- who is competitive


def test_attention_is_read_from_what_a_manager_did() -> None:
    stats = hand_stats()
    season = hand_season(stats)
    add = Transaction(
        type=TransactionType.FREE_AGENT,
        status=TransactionStatus.COMPLETE,
        week=1,
        roster_ids=(1,),
        adds={"x9": 1},
    )
    lost = add.model_copy(update={"status": TransactionStatus.FAILED, "week": 2})
    weeks = [
        season.weeks[0].model_copy(update={"transactions": (add,)}),
        season.weeks[1].model_copy(update={"transactions": (lost,)}),
        season.weeks[2],
    ]
    season = season.model_copy(update={"weeks": tuple(weeks)})
    positions = {**stats.positions, "r9": Position.K}
    found = whole_attention.behaviour(season, 1, reports_out("r1", 2), positions, 2)
    # Week 2 starts r1, ruled out. Week 3 is past the regular season.
    assert found == {
        "dead_starts": 1,
        "move_weeks": 2,
        "weeks": 2,
        "first_kdef_from_end": 1,
        "adds": 1,
    }
    assert whole_attention.adds_by_team(season, 2) == {1: 1}


def test_each_cut_needs_all_of_its_signals() -> None:
    keen = {"dead_starts": 0, "move_weeks": 10, "weeks": 11, "first_kdef_from_end": 4, "adds": 20}
    for cut in whole_attention.CUTS:
        assert whole_attention.is_in(keen, cut)
    strict = whole_attention.STRICTER
    for change in (
        {"dead_starts": 1},
        {"move_weeks": 9},
        {"first_kdef_from_end": 5},
        {"first_kdef_from_end": None},
        {"adds": 12},
    ):
        assert not whole_attention.is_in({**keen, **change}, strict)
    short = {**keen, "weeks": 5, "move_weeks": 4}
    assert whole_attention.is_in(short, whole_attention.COMPETITIVE)


def listed_reports() -> SeasonReports:
    """``bye``'s club has no week 1 game, ``res`` is on reserve in week 1, ``dbt`` is
    Doubtful in week 2."""
    games = [
        {"week": str(w), "home_team": "ARI", "away_team": "ATL", "weekday": "Sunday"}
        for w in range(1, 13)
    ]
    rosters = [
        {
            "game_type": "REG",
            "week": str(week),
            "gsis_id": f"g{player}",
            "sleeper_id": player,
            "status": status,
            "team": team,
        }
        for player, week, status, team in (
            ("bye", 1, "ACT", "BUF"),
            ("res", 1, "RES", "ARI"),
            ("dbt", 2, "ACT", "ARI"),
        )
    ]
    injury = {
        "game_type": "REG",
        "week": "2",
        "gsis_id": "gdbt",
        "report_status": "Doubtful",
        "practice_status": "",
    }
    return SeasonReports.build([injury], rosters, games)


def test_every_signal_counts_only_what_it_names() -> None:
    def move(kind: TransactionType, week: int, status: TransactionStatus) -> Transaction:
        return Transaction(
            type=kind, status=status, week=week, roster_ids=(1,), adds={f"a{week}": 1}
        )

    done, failed = TransactionStatus.COMPLETE, TransactionStatus.FAILED
    moves = {
        3: move(TransactionType.TRADE, 3, done),
        4: move(TransactionType.WAIVER, 4, failed),
        5: move(TransactionType.FREE_AGENT, 5, done),
        12: move(TransactionType.FREE_AGENT, 12, done),
    }
    starters = {1: ("bye", "res"), 2: ("dbt", "0"), 12: ("0", "0")}
    weeks = tuple(
        Week(
            week=w,
            teams=(TeamWeek(roster_id=1, points=0.0, starters=starters.get(w, ()), players=()),),
            transactions=(moves[w],) if w in moves else (),
        )
        for w in range(1, 13)
    )
    picks = tuple(
        DraftPickRecord(pick_no=i + 1, round=r, roster_id=t, player_id=p)
        for i, (r, t, p) in enumerate(((2, 1, "kick"), (1, 2, "def")))
    )
    season = hand_season(hand_stats()).model_copy(
        update={"weeks": weeks, "draft": DraftRecord(type="snake", rounds=3, picks=picks)}
    )
    positions = {"kick": Position.K, "def": Position.DEF}
    found = whole_attention.behaviour(season, 1, listed_reports(), positions, 14)
    assert found == {
        "dead_starts": 4,
        "move_weeks": 2,
        "weeks": 11,
        "first_kdef_from_end": 2,
        "adds": 1,
    }
