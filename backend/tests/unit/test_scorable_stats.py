"""Projected first downs and reception lengths are replaced by real rates."""

from typing import Any

import pytest

from ontheclock.adapters.sleeper.projections import (
    SleeperStatRow,
    league_points,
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
