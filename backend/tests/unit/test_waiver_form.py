"""The fitted in-season estimate (waivers/form.py, Knowledge's ``form`` estimate) and
the projection check that scores it."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path

import pytest

from ontheclock import cli
from ontheclock.adapters.sleeper.projections import STANDARD, STAT_ROWS
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.enums import Position
from ontheclock.waivers.form import (
    CHANCE_FIRST,
    FORM_WEIGHTS,
    GAP_FULL_FROM,
    GAP_KEPT,
    NO_PROJECTION_SHARE,
    OPPORTUNITY_RECEPTIONS,
    OPPORTUNITY_STANDARD,
    OTHER_WEIGHTS,
    chance_to_play,
    opportunity_points,
    pull_to_level,
    weights,
)
from ontheclock.waivers.knowledge import ACTIVE_PLAYED_LAST, Estimate, Knowledge, News
from ontheclock.waivers.projection_check import cases, check_projections, players_at
from ontheclock.waivers.stats import SeasonStats
from tests.waiver_helpers import make_stats

# ----------------------------------------------------------------- chance to play


def test_a_player_who_keeps_playing_is_likely_to_play_and_less_sure_later() -> None:
    now = chance_to_play(0, 1.0, 0)
    assert 0.8 < now < 0.95
    later = [chance_to_play(0, 1.0, ahead) for ahead in range(6)]
    assert later == sorted(later, reverse=True)


def test_more_missed_games_in_a_row_mean_less_chance_and_a_return_later() -> None:
    by_streak = [chance_to_play(streak, 0.5, 0) for streak in range(5)]
    assert by_streak == sorted(by_streak, reverse=True)
    assert by_streak[3] == by_streak[4]  # three or more count the same
    missing = [chance_to_play(2, 0.5, ahead) for ahead in range(6)]
    assert missing == sorted(missing)  # a missing player is more likely back later
    assert chance_to_play(1, 0.9, 0) > chance_to_play(1, 0.2, 0)  # often-there plays more


def test_before_any_team_game_the_first_week_rate_holds() -> None:
    assert chance_to_play(None, 0.0, 0) == pytest.approx(1 / (1 + math.exp(-CHANCE_FIRST[0])))
    assert 0.88 < chance_to_play(None, 0.0, 0) < 0.93
    assert chance_to_play(None, 0.0, 5) < chance_to_play(None, 0.0, 0)


def test_odd_inputs_stay_a_probability() -> None:
    for streak in (-3, 0, 99):
        for share in (-1.0, 0.0, 2.0):
            for ahead in (-2, 0, 40):
                assert 0.0 < chance_to_play(streak, share, ahead) < 1.0


# ------------------------------------------------------------- opportunity points


def test_opportunity_points_follow_the_fit() -> None:
    usage = {"rec_tgt": 10.0, "rec_air_yd": 100.0, "rec_rz_tgt": 1.0, "rush_att": 0.0}
    standard = sum(
        w * x for w, x in zip(OPPORTUNITY_STANDARD[Position.WR], (1, 10, 100, 1, 0), strict=True)
    )
    catches = sum(
        w * x for w, x in zip(OPPORTUNITY_RECEPTIONS[Position.WR], (1, 10, 100, 1, 0), strict=True)
    )
    assert opportunity_points(usage, Position.WR, 0.0) == pytest.approx(standard)
    assert opportunity_points(usage, Position.WR, 1.0) == pytest.approx(standard + catches)
    assert 15 < standard + catches < 30  # ten deep targets: a good PPR day


def test_the_te_bonus_counts_for_tight_ends_only() -> None:
    usage = {"rec_tgt": 8.0}
    wr = opportunity_points(usage, Position.WR, 1.0, te_reception_bonus=0.5)
    assert wr == opportunity_points(usage, Position.WR, 1.0)
    te, te_bonus = (
        opportunity_points(usage, Position.TE, 1.0),
        opportunity_points(usage, Position.TE, 1.0, te_reception_bonus=0.5),
    )
    assert te is not None
    assert te_bonus is not None
    assert te_bonus > te


def test_no_opportunity_points_without_a_fit() -> None:
    assert opportunity_points({"fgm": 3.0}, Position.K, 1.0) is None
    assert opportunity_points({}, None, 1.0) is None
    assert opportunity_points({}, Position.QB, 1.0) == pytest.approx(
        OPPORTUNITY_STANDARD[Position.QB][0] + max(0.0, OPPORTUNITY_RECEPTIONS[Position.QB][0])
    )


def test_weights_by_position() -> None:
    assert weights(Position.RB) is FORM_WEIGHTS[Position.RB]
    assert weights(Position.K) is OTHER_WEIGHTS
    assert weights(None) is OTHER_WEIGHTS


# ------------------------------------------------------------- season stats


def _row(pid: str, position: str, stats: dict[str, float]) -> dict[str, object]:
    return {
        "player_id": pid,
        "stats": {"gp": 1, **stats},
        "player": {"position": position, "team": "KC"},
    }


def test_season_stats_keep_each_games_opportunity_points() -> None:
    week = STAT_ROWS.validate_python(
        [
            _row("1", "WR", {"pts_std": 5, "rec_tgt": 10, "rec": 4}),
            _row("2", "K", {"pts_std": 7}),
            {"player_id": "3", "stats": {"rec_tgt": 2}, "player": {"position": "WR"}},  # no game
        ]
    )
    preseason = STAT_ROWS.validate_python([_row("1", "WR", {"pts_std": 100, "rec": 50})])
    stats = SeasonStats.build([week], preseason, league_scoring(1.0))
    assert stats.opportunity_points("1", 1) == pytest.approx(
        opportunity_points({"rec_tgt": 10}, Position.WR, 1.0)
    )
    assert stats.opportunity_points("2", 1) is None  # kickers have no fit
    assert stats.opportunity_points("3", 1) is None
    assert stats.opportunity_points("1", 2) is None


def test_a_league_paying_more_scales_opportunity_points() -> None:
    week = STAT_ROWS.validate_python([_row("q", "QB", {"pass_td": 2, "pass_att": 30})])
    preseason = STAT_ROWS.validate_python(
        [
            _row("q", "QB", {"pts_std": 280, "pass_yd": 4000, "pass_td": 30}),
            _row("w", "WR", {"pts_std": 100, "rec_yd": 1000}),
        ]
    )
    plain = SeasonStats.build([week], preseason, league_scoring(1.0))
    six = dict(STANDARD) | {"pass_td": 6.0, "rec": 1.0}
    rich = SeasonStats.build([week], preseason, league_scoring(1.0, table=six))
    same = SeasonStats.build([week], preseason, league_scoring(1.0, table=dict(STANDARD)))
    base = plain.opportunity_points("q", 1)
    assert base is not None
    # 30 TDs worth 2 more each over 4000 yards / 25 + 30 * 4 points
    assert rich.opportunity_points("q", 1) == pytest.approx(base * (160 + 180) / (160 + 120))
    # the standard table pays QBs as the plain one does
    assert same.opportunity_points("q", 1) == pytest.approx(base)


def _game(pid: str, then: str | None, now: str | None) -> dict[str, object]:
    """A weekly stats row as Sleeper serves it: ``team`` is the team he played the game
    for, the player block's is his team when the file was downloaded."""
    return {
        "player_id": pid,
        "team": then,
        "stats": {"gp": 1, "pts_std": 5},
        "player": {"position": "WR", "team": now},
    }


def test_a_weeks_teams_are_the_games_own_not_the_download_days() -> None:
    weeks = [
        STAT_ROWS.validate_python([_game("1", "KC", "KC"), _game("2", "NYJ", "LV")]),
        STAT_ROWS.validate_python([_game("2", "LV", "LV")]),  # KC has its bye
    ]
    stats = SeasonStats.build(weeks, [], league_scoring(1.0))
    assert stats.teams_playing == (frozenset({"KC", "NYJ"}), frozenset({"LV"}))
    assert not stats.has_game("1", 2)
    # traded after week 1: in week 2 he is still the Jet he was last seen as
    assert stats.team_before("2", 2) == "NYJ"
    assert stats.team_before("2", 3) == "LV"


def test_a_bye_is_not_a_missed_game() -> None:
    weeks = [
        STAT_ROWS.validate_python([_game("1", "KC", "KC"), _game("2", "LV", "LV")]),
        # KC has its bye; a man who has since joined KC played for LV
        STAT_ROWS.validate_python([_game("2", "LV", "LV"), _game("3", "LV", "KC")]),
    ]
    preseason = STAT_ROWS.validate_python([_game("1", "KC", "KC"), _game("2", "LV", "LV")])
    stats = SeasonStats.build(weeks, preseason, league_scoring(1.0))
    assert Knowledge(stats).plays("1", 2) == 0.0
    # a bye behind him is no streak of missed games: one game, one played
    stats = SeasonStats.build([*weeks, weeks[0]], preseason, league_scoring(1.0))
    assert Knowledge(stats).plays("1", 3) == pytest.approx(chance_to_play(0, 1.0, 0))


def test_a_row_without_its_own_team_falls_back_to_the_players() -> None:
    weeks = [STAT_ROWS.validate_python([_game("1", None, "KC")])]
    stats = SeasonStats.build(weeks, [], league_scoring(1.0))
    assert stats.teams_playing == (frozenset({"KC"}),)


def test_a_man_with_no_team_today_keeps_the_team_he_played_for() -> None:
    weeks = [STAT_ROWS.validate_python([_game("1", "KC", None), _game("2", None, None)])]
    stats = SeasonStats.build(weeks, [], league_scoring(1.0))
    assert stats.teams_playing == (frozenset({"KC"}),)
    assert stats.team_before("1", 2) == "KC"
    # a row with no team anywhere gives him none, and his points still count
    assert stats.team_before("2", 2) is None
    assert "2" in stats.week_points(1)


# ------------------------------------------------------------- knowledge


def _form_stats() -> SeasonStats:
    stats = make_stats(preseason={"r1": 10.0})
    opportunity = tuple({"r1": 20.0} for _ in range(stats.weeks))
    return replace(stats, opportunity=opportunity)


def test_form_points_per_game_mix_points_opportunity_and_recency() -> None:
    stats = _form_stats()
    w = FORM_WEIGHTS[Position.RB]
    knowledge = Knowledge(stats)
    assert knowledge.estimate is Estimate.FORM
    assert knowledge.per_game("r1", 1) == pytest.approx(w.prior_scale * 10.0)
    game = w.result_share * 13.0 + (1 - w.result_share) * 20.0  # r1 scores 13 a game
    weights_ = [w.recency**1, w.recency**0]  # weeks 1 and 2 seen from week 3
    expected = (w.prior_games * w.prior_scale * 10.0 + sum(weights_) * game) / (
        w.prior_games + sum(weights_)
    )
    assert knowledge.per_game("r1", 3) == pytest.approx(expected)


def test_recent_games_count_more() -> None:
    stats = make_stats(preseason={"r1": 13.0})
    points = list(stats.points)
    points[0] = {**points[0], "r1": 0.0}  # a bad first game
    old_bad = Knowledge(replace(stats, points=tuple(points))).per_game("r1", 4)
    points = list(stats.points)
    points[2] = {**points[2], "r1": 0.0}  # a bad latest game
    new_bad = Knowledge(replace(stats, points=tuple(points))).per_game("r1", 4)
    assert new_bad < old_bad


def test_form_without_a_projection_averages_games() -> None:
    stats = make_stats(preseason={})
    knowledge = Knowledge(stats)
    assert knowledge.per_game("w1", 1) == 0.0
    assert knowledge.per_game("w1", 3) == pytest.approx(11.0)  # equal games, any weights


def test_form_never_reads_this_week_or_later() -> None:
    plain = Knowledge(make_stats())
    changed = Knowledge(make_stats(missing={3: {"r1", "w1"}, 4: {"r1"}}))
    for player in ("r1", "w1", "q1"):
        for week in (1, 2, 3):
            assert plain.expected(player, week) == changed.expected(player, week)
            assert plain.outlook(player, 4, week) == changed.outlook(player, 4, week)


def test_form_chance_reads_the_run_of_missed_team_games() -> None:
    bye = make_stats(missing={1: {"r1"}, 2: {"r1"}})
    stats = replace(bye, teams_playing=(*bye.teams_playing[:2], frozenset(), bye.teams_playing[3]))
    knowledge = Knowledge(stats)
    assert knowledge.plays("r1", 1) == pytest.approx(chance_to_play(None, 0.0, 0))
    assert knowledge.plays("r1", 2) == pytest.approx(chance_to_play(1, 0.0, 0))
    assert knowledge.plays("r1", 3) == 0.0  # a bye
    assert knowledge.plays("r1", 4) == pytest.approx(chance_to_play(2, 0.0, 0))  # past the bye
    assert knowledge.plays("w1", 4) == pytest.approx(chance_to_play(0, 1.0, 0))
    assert knowledge._chance_later("r1", 4, 2) == pytest.approx(chance_to_play(1, 0.0, 2))
    assert knowledge._chance_later("r1", 3, 2) == 0.0  # the bye again


def test_inactives_news_still_knows_who_plays() -> None:
    stats = make_stats(missing={3: {"w1"}})
    knowledge = Knowledge(stats, News.INACTIVES)
    assert knowledge.plays("w1", 3) == 0.0
    # On the active list after playing week 2: the inactives-mode chance, not form's.
    assert knowledge.plays("r1", 3) == ACTIVE_PLAYED_LAST


# ------------------------------------------------------------- projection check


def test_the_check_scores_every_estimate_against_the_first() -> None:
    stats = _form_stats()
    report = check_projections(stats, last_week=4, ahead=3)
    assert report.cases == len(cases(stats, 4, 3)) > 0
    simple, form = report.scores
    assert simple.estimate == "simple"
    assert form.estimate == "form"
    assert all(d.mean == 0.0 for d in simple.versus_first.values())
    for metric, error in form.errors.items():
        assert form.versus_first[metric].mean == pytest.approx(error - simple.errors[metric])
        assert form.versus_first[metric].low <= form.versus_first[metric].high
    data = report.to_json()
    assert data["cases"] == report.cases
    json.dumps(data)


def test_the_check_reads_only_players_who_matter() -> None:
    stats = make_stats()
    chosen = players_at(stats, 2)
    assert {"q1", "r1", "w1"} <= chosen
    for case in cases(stats, 4, 2):
        assert case.week - case.now < 2
        assert case.now >= 2


def test_the_check_refuses_bad_settings() -> None:
    stats = make_stats()
    with pytest.raises(ValueError, match="no estimates"):
        check_projections(stats, [])
    with pytest.raises(ValueError, match="ahead"):
        check_projections(stats, ahead=0)


def test_projections_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    folder = tmp_path / "weekly"
    folder.mkdir()
    for week in (1, 2, 3):
        rows = [
            {**_row(p, pos, {"pts_std": pts + week, "rec_tgt": 5}), "week": week}
            for p, pos, pts in (("1", "WR", 10), ("2", "RB", 8), ("3", "QB", 18))
        ]
        (folder / f"2025-w{week:02d}.json").write_text(json.dumps(rows))
    pre = tmp_path / "pre.json"
    pre.write_text(
        json.dumps([_row("1", "WR", {"pts_std": 150}), _row("3", "QB", {"pts_std": 300})])
    )
    out = tmp_path / "report.json"
    code = cli.main(
        [
            "backtest", "projections", "--season", "2025", "--weekly-stats", str(folder),
            "--projections", str(pre), "--last-week", "3", "--out", str(out),
        ]
    )  # fmt: skip
    assert code == 0
    assert "form:" in capsys.readouterr().out
    assert json.loads(out.read_text())["estimates"][1]["estimate"] == "form"
    for bad in (["--estimates", "form,form"], ["--estimates", "magic"], ["--ppr", "9"]):
        with pytest.raises(SystemExit):
            cli.main(
                [
                    "backtest", "projections", "--season", "2025", "--weekly-stats",
                    str(folder), "--projections", str(pre), *bad,
                ]
            )  # fmt: skip


def test_the_chance_follows_the_fitted_terms_exactly() -> None:
    from ontheclock.waivers.form import (
        CHANCE_AHEAD,
        CHANCE_SHARE,
        CHANCE_SHARE_PLAYING,
        CHANCE_START,
    )

    def logistic(x: float) -> float:
        return 1 / (1 + math.exp(-x))

    playing = (
        CHANCE_START[0]
        + CHANCE_AHEAD[0] * math.log(3)
        + (CHANCE_SHARE + CHANCE_SHARE_PLAYING) * 0.8
    )
    assert chance_to_play(0, 0.8, 2) == pytest.approx(logistic(playing))
    missing = CHANCE_START[1] + CHANCE_AHEAD[1] * math.log(2) + CHANCE_SHARE * 0.8
    assert chance_to_play(1, 0.8, 1) == pytest.approx(logistic(missing))  # no playing term


def test_long_absences_and_odd_shares_are_capped() -> None:
    assert chance_to_play(10, 0.3, 1) == chance_to_play(3, 0.3, 1)
    assert chance_to_play(3, 0.3, 1) != chance_to_play(2, 0.3, 1)
    assert chance_to_play(0, 1.7, 0) == chance_to_play(0, 1.0, 0)
    assert chance_to_play(2, -0.4, 0) == chance_to_play(2, 0.0, 0)
    assert chance_to_play(1, 0.5, -3) == chance_to_play(1, 0.5, 0)


def test_expected_catches_never_go_below_zero() -> None:
    usage = {"rush_rz_att": 10.0}  # the QB catch fit dips below zero here
    standard = sum(
        w * x for w, x in zip(OPPORTUNITY_STANDARD[Position.QB], (1, 0, 0, 0, 10), strict=True)
    )
    assert opportunity_points(usage, Position.QB, 1.0) == pytest.approx(standard)


def test_opportunity_points_outside_the_season_are_none() -> None:
    stats = replace(make_stats(), opportunity=({"r1": 5.0}, {"r1": 6.0}))
    assert stats.opportunity_points("r1", 1) == 5.0
    assert stats.opportunity_points("r1", 2) == 6.0
    assert stats.opportunity_points("r1", 0) is None  # never wraps to the last week
    assert stats.opportunity_points("r1", -1) is None
    assert stats.opportunity_points("r1", 3) is None


# ------------------------------------------------------- no preseason projection


def _level(position: Position) -> float:
    level = make_stats().position_level(position)
    assert level is not None
    return level


def test_one_big_game_without_a_projection_is_not_taken_at_face_value() -> None:
    k = Knowledge(make_stats())  # "star" has no projection; 50 points from week 2
    w = FORM_WEIGHTS[Position.RB]
    prior = NO_PROJECTION_SHARE[Position.RB] * _level(Position.RB)
    assert k.per_game("star", 3) == pytest.approx(
        (w.prior_games * prior + 50.0) / (w.prior_games + 1)
    )
    assert prior < k.per_game("star", 3) < k.per_game("star", 4) < 50.0


def test_without_a_projection_or_a_game_a_player_is_worth_nothing() -> None:
    assert Knowledge(make_stats()).per_game("star", 2) == 0.0


def test_a_position_nobody_is_projected_at_counts_games_in_full() -> None:
    stats = make_stats(preseason={"q1": 18.0})
    assert stats.position_level(Position.RB) is None
    assert Knowledge(stats).per_game("star", 3) == pytest.approx(50.0)


def test_kickers_and_defenses_without_a_projection_count_their_games() -> None:
    stats = make_stats()
    for position in (Position.K, Position.DEF):
        # Another man at the position is projected, so it has a level to lean on.
        theirs = replace(
            stats,
            positions={**stats.positions, "star": position, "other": position},
            preseason={**stats.preseason, "other": 8.0},
        )
        assert theirs.position_level(position) == pytest.approx(8.0)
        # His games count in full, then the position's pull applies.
        level = (50.0 + 8.0) / 2
        assert Knowledge(theirs).per_game("star", 3) == pytest.approx(
            pull_to_level(50.0, level, GAP_KEPT[position])
        )


def test_the_shares_are_the_fitted_ones() -> None:
    assert NO_PROJECTION_SHARE == {
        Position.QB: 0.4,
        Position.RB: 0.15,
        Position.WR: 0.15,
        Position.TE: 0.15,
    }


def test_a_level_with_few_projections_is_their_mean() -> None:
    stats = make_stats(preseason={"r1": 10.0, "r2": 4.0})
    assert stats.position_level(Position.RB) == pytest.approx(7.0)


def test_a_positions_level_is_its_two_dozen_best_projections() -> None:
    ids = [f"p{i}" for i in range(30)]
    stats = replace(
        make_stats(),
        positions={p: Position.WR for p in ids},
        preseason={p: float(i) for i, p in enumerate(ids)},
    )
    assert stats.position_level(Position.WR) == pytest.approx(sum(range(6, 30)) / 24)
    assert stats.position_level(Position.TE) is None


def test_a_quiet_game_without_a_projection_is_not_raised_to_the_prior() -> None:
    stats = make_stats()
    quiet = replace(stats, points=tuple({**week, "star": 0.2} for week in stats.points))
    assert Knowledge(quiet).per_game("star", 3) == pytest.approx(0.2)


# ------------------------------------------------------------- kickers, defenses


def _defenses(projected: dict[str, float]) -> SeasonStats:
    return replace(
        make_stats(),
        points=({}, {}, {}, {}),
        positions={p: Position.DEF for p in projected},
        preseason=projected,
    )


def test_a_defense_far_above_the_average_keeps_a_quarter_of_the_gap() -> None:
    stats = _defenses({"a": 10.0, "b": 6.0, "c": 5.0})
    level = 7.0
    k = Knowledge(stats)
    assert k.per_game("a", 1) == pytest.approx(level + GAP_KEPT[Position.DEF] * 3.0)
    assert k.per_game("c", 1) == pytest.approx(level - GAP_KEPT[Position.DEF] * 2.0)


def test_the_pull_keeps_order_and_leaves_zero_alone() -> None:
    values = [0.0, 0.1, 1.0, 3.4, 3.5, 3.6, 7.0, 12.0]
    pulled = [pull_to_level(v, 7.0, 0.25) for v in values]
    assert pulled[0] == 0.0
    assert pulled == sorted(pulled)
    assert len(set(pulled)) == len(pulled)
    assert pull_to_level(3.5 - 1e-9, 7.0, 0.25) == pytest.approx(pull_to_level(3.5, 7.0, 0.25))
    assert pull_to_level(2.0, 0.0, 0.25) == pytest.approx(0.25 * 2.0)


def test_a_defense_on_a_bye_still_scores_nothing() -> None:
    stats = _defenses({"a": 10.0, "b": 6.0})
    bye = replace(stats, teams_playing=(frozenset(), *stats.teams_playing[1:]))
    assert Knowledge(bye).expected("a", 1) == 0.0


def test_other_positions_are_not_pulled() -> None:
    assert Position.RB not in GAP_KEPT
    assert Knowledge(make_stats()).per_game("r1", 1) == pytest.approx(
        13.0 * FORM_WEIGHTS[Position.RB].prior_scale
    )


def test_the_pull_is_the_fitted_one() -> None:
    assert GAP_KEPT == {Position.K: 0.2, Position.DEF: 0.25}
    assert GAP_FULL_FROM == 0.5


def test_the_level_is_that_of_the_two_dozen_best_estimates() -> None:
    k = Knowledge(_defenses({f"d{i}": float(i) for i in range(30)}))
    level = 17.5  # the mean of 6 to 29; all thirty would give 14.5
    assert k.per_game("d29", 1) == pytest.approx(level + 0.25 * (29 - level))
    assert k.per_game("d10", 1) == pytest.approx(level + 0.25 * (10 - level))
    # Under half the level (8.75) it is scaled: 8.75 goes to 15.3125, so 7 goes to 12.25.
    assert k.per_game("d7", 1) == pytest.approx(12.25)


def test_each_week_has_its_own_level() -> None:
    stats = replace(
        _defenses({"a": 10.0, "b": 6.0, "c": 5.0}),
        points=({"a": 2.0, "b": 20.0, "c": 20.0}, {"b": 20.0, "c": 20.0}, {}, {}),
    )
    asked = Knowledge(stats)
    first = asked.per_game("a", 1)
    later = asked.per_game("a", 3)
    assert later == pytest.approx(Knowledge(stats).per_game("a", 3))
    assert later != pytest.approx(first)
