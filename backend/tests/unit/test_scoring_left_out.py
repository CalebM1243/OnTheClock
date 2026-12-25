"""A Sleeper league's scoring that the prep pages can't hold is named, not dropped."""

from __future__ import annotations

import pytest

from ontheclock.adapters.sleeper.schemas import SleeperDraft, SleeperLeague
from ontheclock.recommend.keeper_league import LeagueFormat, format_of


def _left_out(**scoring: float) -> list[str]:
    league = SleeperLeague.model_validate({
        "league_id": "1", "season": "2027", "status": "pre_draft", "total_rosters": 12,
        "roster_positions": ["QB", "RB", "WR", "TE", "FLEX", "BN"],
        "scoring_settings": {"pass_td": 4, **scoring},
    })  # fmt: skip
    return list(format_of(league, None, "u").scoring_left_out)


@pytest.mark.parametrize(
    ("scoring", "left_out"),
    [
        ({"rec": 1.0}, []),
        ({"rec": 0.5, "bonus_rec_te": 0.5}, []),  # the pages hold a tight end premium
        ({"rec": 0.25}, ["receptions"]),  # shown as half PPR today
        ({"rec": 0.0, "rec_0_4": 0.5, "rec_10_19": 1.5}, ["receptions"]),  # shown as standard
        ({"rush_fd": 1.0, "rec_fd": 1.0}, ["first_downs"]),
        ({"rush_att": 0.25, "bonus_rush_yd_100": 5.0}, ["carries", "yardage_bonuses"]),
    ],
)
def test_what_the_pages_leave_out_is_named(scoring: dict[str, float], left_out: list[str]) -> None:
    assert _left_out(**scoring) == left_out


def _read(teams: int, budget: int) -> LeagueFormat:
    league = SleeperLeague.model_validate({
        "league_id": "1", "season": "2027", "status": "pre_draft", "total_rosters": teams,
        "roster_positions": ["QB", "RB", "WR", "TE", "BN"],
        "scoring_settings": {"rec": 0.25, "rush_att": 0.0},
    })  # fmt: skip
    draft = SleeperDraft.model_validate({
        "draft_id": "2", "league_id": "1", "season": "2027", "status": "pre_draft",
        "type": "auction", "settings": {"budget": budget, "teams": teams, "rounds": 15},
    })  # fmt: skip
    return format_of(league, draft, "u")


def test_the_real_size_and_budget_come_along_only_when_cut() -> None:
    cut = _read(24, 1500)
    assert (cut.teams, cut.league_teams, cut.budget, cut.league_budget) == (20, 24, 1000, 1500)
    fits = _read(12, 200)
    assert (fits.league_teams, fits.league_budget) == (None, None)
    # A rule that pays nothing is not named; the odd points a catch are.
    assert (fits.scoring_left_out, fits.catch_points) == (("receptions",), 0.25)
