"""Projected first downs and reception lengths are replaced by real rates."""

from typing import Any

import pytest

from ontheclock.adapters.sleeper.projections import (
    SleeperStatRow,
    league_points,
    league_table,
    scorable_stats,
    season_baselines,
)
from ontheclock.domain.models import ScoringSettings


def row(
    position: str, stats: dict[str, float], category: str = "proj", player_id: str = "1"
) -> SleeperStatRow:
    data: dict[str, Any] = {
        "player_id": player_id,
        "stats": {"pts_std": 100.0, **stats},
        "player": {"position": position, "fantasy_positions": [position]},
        "category": category,
    }
    return SleeperStatRow.model_validate(data)


# As the payload has them: first downs are yards / 10.
RUNNER = {"rush_att": 255, "rush_yd": 1251, "rush_fd": 125.1, "rec_yd": 533, "rec_fd": 53.3}


def test_projected_first_downs_are_real_rates_not_yards_over_ten() -> None:
    stats = scorable_stats(row("RB", RUNNER))
    assert stats["rush_fd"] == pytest.approx(0.194 * 255)
    assert stats["rec_fd"] == pytest.approx(0.0402 * 533)
    # Sleeper's by-position bonus is not projected: it is the same first downs.
    assert stats["bonus_fd_rb"] == pytest.approx(stats["rush_fd"] + stats["rec_fd"])
    passer = scorable_stats(row("QB", {"pass_yd": 3650, "pass_fd": 365, "rush_fd": 53.5}))
    assert passer["pass_fd"] == pytest.approx(0.0421 * 3650)
    assert passer["rush_fd"] == pytest.approx(0.047 * 0.0)  # no carries, no yards
    assert passer["bonus_fd_qb"] == pytest.approx(passer["pass_fd"] + passer["rush_fd"])


def test_reception_lengths_follow_the_position() -> None:
    bands = {
        "rec": 100.0,
        "rec_0_4": 20.0,
        "rec_5_9": 20.0,
        "rec_10_19": 30.0,
        "rec_20_29": 20.0,
        "rec_30_39": 10.0,
        "rec_40p": 10.0,
    }
    wide = scorable_stats(row("WR", bands))
    tight = scorable_stats(row("TE", bands))
    assert wide["rec_40p"] == pytest.approx(3.3)
    assert tight["rec_40p"] == pytest.approx(1.0)
    assert sum(value for key, value in wide.items() if key in bands and key != "rec") == (
        pytest.approx(98.4)
    )


def test_incompletions_and_the_defense_placeholder() -> None:
    stats = scorable_stats(row("QB", {"pass_att": 474, "pass_cmp": 313}))
    assert stats["pass_inc"] == 161
    assert "yds_allow_0_100" not in scorable_stats(row("DEF", {"yds_allow_0_100": 1}))


def test_results_are_left_alone() -> None:
    result = row("RB", RUNNER, category="stat")
    assert scorable_stats(result) == result.stats
    # Only the rules that differ from standard are added to pts_std.
    standard_but_for_first_downs = {"rush_yd": 0.1, "rec_yd": 0.1, "rush_fd": 1.0}
    assert league_points(result, standard_but_for_first_downs) == pytest.approx(100.0 + 125.1)


def test_a_first_down_league_is_scored_on_the_corrected_numbers() -> None:
    scoring = ScoringSettings(
        raw={"bonus_fd_rb": 1.0, "rec_fd": 0.0, "yds_allow_0_100": 5.0, "bonus_rec_yd_100": 3.0}
    )
    board = season_baselines(
        [row("RB", RUNNER), row("DEF", {"yds_allow_0_100": 1}, player_id="2")], scoring
    )
    points = {one.player_id: one.points for one in board.baselines}
    # The table pays nothing for yards, so they come off and the first downs go on.
    assert points["sleeper:1"] == pytest.approx(
        100.0 - 0.1 * 1251 - 0.1 * 533 + 0.194 * 255 + 0.0402 * 533
    )
    assert points["sleeper:2"] == 100.0
    assert set(board.rules_not_applied) == {"bonus_rec_yd_100", "yds_allow_0_100"}


@pytest.mark.parametrize(
    ("position", "carries_rate", "rec_rate", "shares"),
    [
        ("QB", 0.30 * 100, 0.0418, (0.146, 0.334, 0.330, 0.104, 0.037, 0.033)),
        ("RB", 0.194 * 100, 0.0402, (0.300, 0.361, 0.210, 0.039, 0.012, 0.007)),
        ("WR", 0.047 * 500, 0.0418, (0.146, 0.334, 0.330, 0.104, 0.037, 0.033)),
        ("TE", 0.047 * 500, 0.0441, (0.181, 0.378, 0.306, 0.088, 0.021, 0.010)),
    ],
)
def test_each_positions_rates(
    position: str, carries_rate: float, rec_rate: float, shares: tuple[float, ...]
) -> None:
    bands = ("rec_0_4", "rec_5_9", "rec_10_19", "rec_20_29", "rec_30_39", "rec_40p")
    listed = {"rush_att": 100.0, "rush_yd": 500.0, "rush_fd": 50.0, "rec": 100.0}
    listed |= {"rec_yd": 1000.0, "rec_fd": 100.0} | dict.fromkeys(bands, 1.0)
    stats = scorable_stats(row(position, listed))
    assert stats["rush_fd"] == pytest.approx(carries_rate)
    assert stats["rec_fd"] == pytest.approx(rec_rate * 1000)
    assert [stats[band] for band in bands] == pytest.approx([100 * share for share in shares])
    # A stat the row does not list is not made up.
    bare = scorable_stats(row(position, {"rec": 100.0}))
    assert not set(bare) & {*bands, "rec_fd", "rush_fd", "pass_inc"}


def test_the_shutout_placeholder_goes_from_season_rows_only() -> None:
    season = row("DEF", {"pts_allow_0": 1})
    assert "pts_allow_0" not in scorable_stats(season)
    assert scorable_stats(season.model_copy(update={"week": 3}))["pts_allow_0"] == 1
    board = season_baselines([season], ScoringSettings(raw={"pts_allow_0": 5.0}))
    assert board.baselines[0].points == 100.0
    assert "pts_allow_0" in board.rules_not_applied


def defense(
    stats: dict[str, float], category: str = "proj", week: int | None = 5
) -> SleeperStatRow:
    data: dict[str, Any] = {
        "player_id": "LAR",
        "stats": {"pts_std": 7.0, **stats},
        "player": {"position": "DEF", "fantasy_positions": ["DEF"]},
        "category": category,
        "week": week,
    }
    return SleeperStatRow.model_validate(data)


def test_projected_defense_is_paid_its_own_punt_return_yards() -> None:
    stats = scorable_stats(defense({"def_pr_yd": 113.0, "pr_yd": 15.0, "def_kr_yd": 98.0}))
    assert stats["def_pr_yd"] == 15.0
    assert stats["def_kr_yd"] == 98.0  # kick returns are left as projected


def test_projected_defense_without_pr_yd_gets_the_fitted_mean() -> None:
    stats = scorable_stats(defense({"def_pr_yd": 113.0}))
    assert stats["def_pr_yd"] == pytest.approx(15.2)


def test_projected_defense_without_def_pr_yd_gets_none_added() -> None:
    assert "def_pr_yd" not in scorable_stats(defense({"pr_yd": 15.0, "sack": 2.0}))


def test_defense_result_is_paid_for_what_happened() -> None:
    result = defense({"def_pr_yd": 21.0, "pr_yd": 3.0}, category="stat")
    assert scorable_stats(result)["def_pr_yd"] == 21.0


def test_season_defense_and_other_positions_are_not_touched() -> None:
    season = defense({"def_pr_yd": 900.0, "pr_yd": 250.0}, week=None)
    assert scorable_stats(season)["def_pr_yd"] == 900.0
    player = row("WR", {"def_pr_yd": 113.0, "pr_yd": 15.0, "rec": 4.0})
    assert scorable_stats(player)["def_pr_yd"] == 113.0


def test_league_paying_return_yards_reads_a_defense_at_its_real_worth() -> None:
    scoring = ScoringSettings(raw={"def_pr_yd": 0.05, "sack": 1.0})
    projected = defense({"def_pr_yd": 113.0, "pr_yd": 15.0, "sack": 2.0})
    # standard 7.0 + 0.05 x 15 yards, not 0.05 x 113.
    assert league_points(projected, league_table(scoring)) == pytest.approx(7.75)


def test_league_not_paying_return_yards_gets_the_same_numbers() -> None:
    table = league_table(ScoringSettings(raw={"sack": 1.0}))
    corrected = defense({"def_pr_yd": 113.0, "pr_yd": 15.0, "sack": 2.0})
    untouched = defense({"def_pr_yd": 7.0, "pr_yd": 99.0, "sack": 2.0})
    assert league_points(corrected, table) == league_points(untouched, table)


def test_projected_defense_row_is_not_paid_a_second_time_through_pr_yd() -> None:
    stats = scorable_stats(defense({"def_pr_yd": 112.0, "pr_yd": 15.0, "def_kr_yd": 97.0}))
    assert "pr_yd" not in stats
    both = league_table(ScoringSettings(raw={"def_pr_yd": 0.05, "pr_yd": 0.05, "sack": 1.0}))
    assert league_points(defense({"def_pr_yd": 112.0, "pr_yd": 15.0, "sack": 2.0}), both) == (
        pytest.approx(7.75)
    )


def test_league_paying_players_only_reads_a_defense_at_standard_points() -> None:
    table = league_table(ScoringSettings(raw={"pr_yd": 0.05, "sack": 1.0}))
    projected = defense({"def_pr_yd": 112.0, "pr_yd": 15.0, "sack": 2.0})
    assert league_points(projected, table) == pytest.approx(7.0)


def test_result_rows_keep_pr_yd() -> None:
    result = defense({"pr_yd": 4.0, "def_pr_yd": 21.0}, category="stat")
    assert scorable_stats(result)["pr_yd"] == 4.0
