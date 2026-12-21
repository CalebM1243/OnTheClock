from __future__ import annotations

import dataclasses
import datetime as dt
from pathlib import Path

import pytest

from ontheclock.nflverse.cache import NflverseError
from ontheclock.projection.asof import (
    AsOfData,
    LeakError,
    PlayerWeek,
    TeamAssignment,
    TeamMode,
    assert_no_future,
    build_asof,
    cutoff_date,
    team_assignment_report,
)

from .helpers import cache_of, game_row, stat_row


def test_cutoff_is_the_friday_before_iso_week_35() -> None:
    assert cutoff_date(2025) == dt.date(2025, 8, 22)
    assert cutoff_date(2026) == dt.date(2026, 8, 21)
    for season in range(2010, 2031):
        day = cutoff_date(season)
        assert day.weekday() == 4  # Friday
        assert day.isocalendar().week == 34
        assert day.isocalendar().year == season


def test_history_stops_before_the_season_and_keeps_regular_season_only(tmp_path: Path) -> None:
    stats = {
        2022: [stat_row("p1", 2022, 1), stat_row("p1", 2022, 18, kind="POST")],
        2023: [stat_row("p1", 2023, 1, "BBB"), stat_row("p2", 2023, 1, "CCC")],
        2024: [stat_row("p1", 2024, 1, "DDD")],  # the season being projected: must not load
    }
    with cache_of(tmp_path, stats=stats) as cache:
        data = build_asof(cache, 2024, first_season=2022)
    assert data.seasons() == [2022, 2023]
    assert {(r.player_id, r.season, r.week) for r in data.history} == {
        ("p1", 2022, 1),
        ("p1", 2023, 1),
        ("p2", 2023, 1),
    }
    assert "player_stats/2024" not in data.provenance
    assert sorted(k for k in data.provenance if k.startswith("player_stats")) == [
        "player_stats/2022",
        "player_stats/2023",
    ]


def test_a_future_row_hiding_in_a_past_file_is_dropped(tmp_path: Path) -> None:
    stats = {
        2022: [stat_row("p1", 2022, 1), stat_row("p1", 2024, 3)],  # mislabelled / future row
        2023: [stat_row("p1", 2023, 1)],
    }
    with cache_of(tmp_path, stats=stats) as cache:
        data = build_asof(cache, 2024, first_season=2022)
    assert all(r.season < 2024 for r in data.history)
    assert len(data.history) == 2


def test_stat_values_and_old_column_names(tmp_path: Path) -> None:
    with cache_of(tmp_path, stats={2022: [stat_row("p1", 2022, 1)], 2023: []}) as cache:
        data = build_asof(cache, 2024, first_season=2022)
    week = data.history[0]
    assert (week.name, week.position, week.team, week.opponent) == ("p1 Name", "RB", "AAA", "BBB")
    assert week.stats["carries"] == 10.0
    assert week.stats["rushing_yards"] == 40.0
    assert week.stats["attempts"] == 0.0  # blank means zero
    assert week.stats["fantasy_points_ppr"] == 12.5
    assert week.stats["sacks_suffered"] == 0.0  # absent column means zero


def test_old_layout_names_are_mapped(tmp_path: Path) -> None:
    from ontheclock.projection.asof import _canonical

    row = _canonical({"recent_team": "KC", "interceptions": "2", "sacks": "3"})
    assert (row["team"], row["passing_interceptions"], row["sacks_suffered"]) == ("KC", "2", "3")
    both = _canonical({"team": "NE", "recent_team": "KC"})
    assert both["team"] == "NE"  # the new name wins


def test_non_numbers_become_zero(tmp_path: Path) -> None:
    from ontheclock.projection.asof import _number

    assert _number("nan") == 0.0
    assert _number("inf") == 0.0
    assert _number("abc") == 0.0
    assert _number("-2.5") == -2.5


def test_schedule_keeps_past_scores_and_strips_the_new_season(tmp_path: Path) -> None:
    games = [
        game_row(2023, 1, "AAA", "BBB"),
        game_row(2023, 2, "CCC", "DDD", ("", "")),  # never played
        game_row(2024, 1, "AAA", "CCC"),
        game_row(2025, 1, "BBB", "DDD"),  # after the season
    ]
    with cache_of(tmp_path, stats={2023: []}, games=games) as cache:
        data = build_asof(cache, 2024, first_season=2023)
    assert [(g.week, g.home_team, g.home_score) for g in data.games] == [(1, "BBB", 20)]
    assert [(g.season, g.away_team) for g in data.schedule] == [(2024, "AAA")]
    assert not hasattr(data.schedule[0], "away_score")
    assert not hasattr(data.schedule[0], "spread_line")


def test_draft_includes_this_years_class_but_not_later(tmp_path: Path) -> None:
    draft = [
        "2023,1,1,AAA,p9,QB,Old Rookie",
        "2024,1,3,BBB,p1,WR,New Rookie",
        "2025,1,1,CCC,p7,QB,Future Rookie",
    ]
    with cache_of(tmp_path, stats={2023: []}, draft=draft) as cache:
        data = build_asof(cache, 2024, first_season=2023)
    assert [(p.season, p.player_id) for p in data.draft] == [(2023, "p9"), (2024, "p1")]
    assert data.teams["p1"] == TeamAssignment("BBB", "draft")


def test_prior_team_rule_and_its_sources(tmp_path: Path) -> None:
    stats = {
        2021: [stat_row("old", 2021, 3, "XXX")],  # not seen since
        2022: [stat_row("mover", 2022, 1, "AAA"), stat_row("mover", 2022, 9, "BBB")],
        2023: [stat_row("mover", 2023, 17, "CCC"), stat_row("mover", 2023, 2, "ZZZ")],
    }
    with cache_of(tmp_path, stats=stats) as cache:
        data = build_asof(cache, 2024, first_season=2021)
    assert data.teams["mover"] == TeamAssignment("CCC", "prior_season")  # latest week wins
    assert data.teams["old"] == TeamAssignment("XXX", "earlier_season")


def test_week1_roster_mode_uses_the_week_one_team(tmp_path: Path) -> None:
    stats = {2023: [stat_row("a", 2023, 1, "AAA"), stat_row("b", 2023, 1, "BBB")]}
    weekly = {
        2024: [
            "2024,NEW,WR,a,1,ACT",
            "2024,OTH,WR,a,2,ACT",  # a later week: ignored
            "2024,CUT,WR,b,1,CUT",  # cut: ignored
            "2024,ROK,RB,r,1,ACT",  # a rookie
        ]
    }
    with cache_of(tmp_path, stats=stats, weekly=weekly) as cache:
        data = build_asof(cache, 2024, team_mode=TeamMode.WEEK1_ROSTER, first_season=2023)
    assert data.teams["a"] == TeamAssignment("NEW", "week1_roster")
    assert data.teams["b"] == TeamAssignment("BBB", "prior_season")
    assert data.teams["r"] == TeamAssignment("ROK", "week1_roster")
    assert "weekly_rosters/2024" in data.provenance


def test_prior_team_mode_never_reads_the_week1_roster(tmp_path: Path) -> None:
    with cache_of(tmp_path, stats={2023: []}, weekly={2024: ["2024,NEW,WR,a,1,ACT"]}) as cache:
        data = build_asof(cache, 2024, first_season=2023)
    assert "a" not in data.teams
    assert "weekly_rosters/2024" not in data.provenance


def test_ids_come_from_rosters_up_to_the_season(tmp_path: Path) -> None:
    rosters = {
        2023: ["2023,AAA,RB,p1,Pat One,1999-01-02,s1,e1"],
        2024: ["2024,BBB,WR,p2,Rookie Two,2003-05-06,s2,e2"],
        2025: ["2025,CCC,TE,p3,Future,2000-01-01,s3,e3"],
    }
    with cache_of(tmp_path, stats={2023: []}, rosters=rosters) as cache:
        data = build_asof(cache, 2024, first_season=2023)
    assert sorted(data.ids) == ["p1", "p2"]
    assert data.ids["p1"].sleeper_id == "s1"
    assert "p1" not in data.teams  # roster teams are never used


def test_missing_history_season_is_an_error_not_a_thin_dataset(tmp_path: Path) -> None:
    with (
        cache_of(tmp_path, stats={2023: []}) as cache,
        pytest.raises(NflverseError, match="not in the cache"),
    ):
        build_asof(cache, 2024, first_season=2022)


def test_needs_at_least_one_season_of_history(tmp_path: Path) -> None:
    with (
        cache_of(tmp_path, stats={2023: []}) as cache,
        pytest.raises(ValueError, match="after first_season"),
    ):
        build_asof(cache, 2023, first_season=2023)


# ------------------------------------------------------------------ the audit


@pytest.fixture
def clean(tmp_path: Path) -> AsOfData:
    with cache_of(tmp_path, stats={2023: [stat_row("p1", 2023, 1)]}) as cache:
        return build_asof(cache, 2024, first_season=2023)


def _week(season: int) -> PlayerWeek:
    return PlayerWeek("p1", "n", "RB", season, 1, "AAA", "BBB", {})


def test_audit_passes_a_clean_dataset(clean: AsOfData) -> None:
    assert_no_future(clean)


def test_audit_catches_future_history(clean: AsOfData) -> None:
    leaky = dataclasses.replace(clean, history=(*clean.history, _week(2024)))
    with pytest.raises(LeakError, match="history holds a 2024 week"):
        assert_no_future(leaky)


def test_audit_catches_future_games_and_schedule_and_draft(clean: AsOfData) -> None:
    from ontheclock.projection.asof import DraftPick, Game, ScheduledGame

    game = Game("g", 2024, 1, "d", "A", "B", 1, 2)
    with pytest.raises(LeakError, match="played games"):
        assert_no_future(dataclasses.replace(clean, games=(game,)))
    sched = ScheduledGame("g", 2025, 1, "d", "A", "B")
    with pytest.raises(LeakError, match="schedule holds a 2025"):
        assert_no_future(dataclasses.replace(clean, schedule=(sched,)))
    pick = DraftPick(2025, 1, 1, "A", "p", "QB", "n")
    with pytest.raises(LeakError, match="draft holds a 2025"):
        assert_no_future(dataclasses.replace(clean, draft=(pick,)))


def test_audit_catches_a_wrong_cutoff_and_a_week1_team_in_prior_mode(clean: AsOfData) -> None:
    with pytest.raises(LeakError, match="cutoff"):
        assert_no_future(dataclasses.replace(clean, cutoff=dt.date(2024, 9, 1)))
    teams = {"p1": TeamAssignment("A", "week1_roster")}
    with pytest.raises(LeakError, match="week-1 team"):
        assert_no_future(dataclasses.replace(clean, teams=teams))


def test_audit_catches_a_future_stats_file_in_the_provenance(clean: AsOfData) -> None:
    leaky = dataclasses.replace(clean, provenance={**clean.provenance, "player_stats/2024": "x y"})
    with pytest.raises(LeakError, match="player_stats/2024"):
        assert_no_future(leaky)


def test_provenance_records_hash_and_fetch_time(clean: AsOfData) -> None:
    sha, fetched = clean.provenance["player_stats/2023"].split()
    assert len(sha) == 64
    assert fetched.startswith("20")


# --------------------------------------------------------- the team-rule report


def test_team_report_counts_moves_and_cuts(tmp_path: Path) -> None:
    stats = {
        2023: [
            stat_row("stay", 2023, 1, "AAA"),
            stat_row("move", 2023, 1, "AAA"),
            stat_row("cut", 2023, 1, "AAA"),
        ]
    }
    weekly = {
        2024: [
            "2024,AAA,RB,stay,1,ACT",
            "2024,BBB,RB,move,1,ACT",
            "2024,CCC,RB,fa,1,ACT",  # a veteran with no 2023 stats
            "2024,DDD,QB,rookie,1,ACT",
        ]
    }
    draft = ["2024,1,1,DDD,rookie,QB,Rookie"]
    with cache_of(tmp_path, stats=stats, weekly=weekly, draft=draft) as cache:
        report = team_assignment_report(cache, 2024, first_season=2023)
    assert report.prior_team_players == 3
    assert (report.same_team, report.moved, report.missing_from_week1) == (1, 1, 1)
    assert report.new_to_the_league == 1  # the veteran; the rookie is not counted
    assert report.week1_players == 4


# --------------------------------------------------- review round 1: the audit's allowlist


@pytest.mark.parametrize(
    "label",
    [
        "pbp/2024",
        "injuries/2023",
        "snap_counts/2024",
        "depth_charts/2023",
        "rosters/2025",
        "weekly_rosters/2024",
        "player_stats/2024",
        "player_stats/abc",
        "mystery",
    ],
)
def test_audit_allowlist_in_prior_team_mode(clean: AsOfData, label: str) -> None:
    leaky = dataclasses.replace(clean, provenance={**clean.provenance, label: "x y"})
    with pytest.raises(LeakError, match="was read while projecting 2024"):
        assert_no_future(leaky)


@pytest.mark.parametrize("label", ["weekly_rosters/2023", "weekly_rosters/2025", "pbp/2023"])
def test_audit_allowlist_in_week1_mode(clean: AsOfData, label: str) -> None:
    base = dataclasses.replace(clean, team_mode=TeamMode.WEEK1_ROSTER)
    assert_no_future(dataclasses.replace(base, provenance={"weekly_rosters/2024": "x y"}))
    with pytest.raises(LeakError):
        assert_no_future(dataclasses.replace(base, provenance={label: "x y"}))


def test_audit_allows_exactly_what_a_build_reads(clean: AsOfData) -> None:
    ok = {
        "player_stats/2023": "a b",
        "rosters/2023": "a b",
        "rosters/2024": "a b",
        "schedules": "a b",
        "draft_picks": "a b",
    }
    assert_no_future(dataclasses.replace(clean, provenance=ok))


def test_every_build_runs_the_audit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(data: AsOfData) -> None:
        raise LeakError("audit ran")

    monkeypatch.setattr("ontheclock.projection.asof.assert_no_future", boom)
    with cache_of(tmp_path, stats={2023: []}) as cache, pytest.raises(LeakError, match="audit ran"):
        build_asof(cache, 2024, first_season=2023)


def test_week1_team_beats_the_draft_team_for_a_rookie(tmp_path: Path) -> None:
    weekly = {2024: ["2024,TRD,WR,r,1,ACT"]}  # traded before week 1
    draft = ["2024,1,5,DRF,r,WR,Rookie"]
    with cache_of(tmp_path, stats={2023: []}, weekly=weekly, draft=draft) as cache:
        week1 = build_asof(cache, 2024, team_mode=TeamMode.WEEK1_ROSTER, first_season=2023)
        prior = build_asof(cache, 2024, first_season=2023)
    assert week1.teams["r"] == TeamAssignment("TRD", "week1_roster")
    assert prior.teams["r"] == TeamAssignment("DRF", "draft")


def test_a_blank_team_row_does_not_replace_the_last_known_team(tmp_path: Path) -> None:
    stats = {2023: [stat_row("p", 2023, 1, "AAA"), stat_row("p", 2023, 17, "")]}
    with cache_of(tmp_path, stats=stats) as cache:
        data = build_asof(cache, 2024, first_season=2023)
    assert data.teams["p"] == TeamAssignment("AAA", "prior_season")


def test_roster_provenance_covers_first_season_to_the_projected_season(tmp_path: Path) -> None:
    rosters = {y: [f"{y},AAA,RB,p,Pat,1999-01-02,s,e"] for y in (2022, 2023, 2024, 2025)}
    with cache_of(tmp_path, stats={2023: []}, rosters=rosters) as cache:
        data = build_asof(cache, 2024, first_season=2023)
    assert sorted(k for k in data.provenance if k.startswith("rosters")) == [
        "rosters/2023",
        "rosters/2024",
    ]


def test_games_before_the_first_season_are_dropped(tmp_path: Path) -> None:
    games = [game_row(2022, 1, "AAA", "BBB"), game_row(2023, 1, "AAA", "BBB")]
    with cache_of(tmp_path, stats={2023: []}, games=games) as cache:
        data = build_asof(cache, 2024, first_season=2023)
    assert [g.season for g in data.games] == [2023]


def test_a_helper_that_reads_the_projected_season_raises_a_leak_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Provenance comes from what was actually read, not from a hard-coded list."""
    from ontheclock.projection import asof as asof_module

    stats = {y: [stat_row("p1", y, 1)] for y in (2022, 2023, 2024)}
    real_ids = asof_module._ids

    def sneaky(reads: object, season: int, first: int) -> object:
        list(reads.rows("player_stats", season))  # type: ignore[attr-defined]
        return real_ids(reads, season, first)  # type: ignore[arg-type]

    with cache_of(tmp_path, stats=stats, games=[]) as cache:
        build_asof(cache, 2024, first_season=2022)  # clean first
        monkeypatch.setattr(asof_module, "_ids", sneaky)
        with pytest.raises(LeakError, match=r"player_stats/2024"):
            build_asof(cache, 2024, first_season=2022)


def test_provenance_lists_only_files_that_were_read(tmp_path: Path) -> None:
    stats = {y: [stat_row("p1", y, 1)] for y in (2022, 2023, 2024)}
    with cache_of(tmp_path, stats=stats, games=[]) as cache:
        data = build_asof(cache, 2024, first_season=2022)
    assert set(data.provenance) == {
        "player_stats/2022",
        "player_stats/2023",
        "schedules",
        "draft_picks",
    }


@pytest.mark.parametrize("scores", [("", "20"), ("17", "")])
def test_a_game_with_only_one_score_is_not_a_played_game(
    tmp_path: Path, scores: tuple[str, str]
) -> None:
    games = [game_row(2023, 1, "AAA", "BBB", scores), game_row(2023, 2, "CCC", "DDD")]
    with cache_of(tmp_path, stats={2023: []}, games=games) as cache:
        data = build_asof(cache, 2024, first_season=2023)
    assert [g.week for g in data.games] == [2]


def test_the_last_team_is_the_latest_week_of_the_latest_season(tmp_path: Path) -> None:
    stats = {
        2022: [stat_row("p", 2022, 18, "OLD")],
        2023: [stat_row("p", 2023, 9, "LATE"), stat_row("p", 2023, 3, "EARLY")],
    }
    with cache_of(tmp_path, stats=stats) as cache:
        data = build_asof(cache, 2024, first_season=2022)
    assert data.teams["p"] == TeamAssignment("LATE", "prior_season")
