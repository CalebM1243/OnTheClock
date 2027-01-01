"""Points a page shows for games that were played (#1597): what the league really paid,
while the points the advice reads stay as they were."""

from __future__ import annotations

import math
from typing import Any

import pytest

from ontheclock.adapters.sleeper.projections import (
    STANDARD,
    STAT_ROWS,
    SleeperStatRow,
    league_points,
    played_scorer,
    result_points,
    unpaid_points,
)
from ontheclock.backtest.scoring import league_scoring, week_points
from ontheclock.waivers.live_form import _pack, form_stats, form_stats_of
from ontheclock.waivers.player_games import played_weeks, season_line
from ontheclock.waivers.shown import ShownStats
from ontheclock.waivers.stats import SeasonStats


def _row(pid: str, position: str, stats: dict[str, float], **more: Any) -> dict[str, Any]:
    team = pid if position == "DEF" else "KC"
    player = {"position": position, "team": team}
    return {"player_id": pid, "team": team, "player": player, "stats": {"gp": 1, **stats}, **more}


def _one(raw: dict[str, Any]) -> SleeperStatRow:
    return STAT_ROWS.validate_python([raw])[0]


ALLOWED_17 = {"pts_std": 5.0, "sack": 3.0, "int": 1.0, "pts_allow": 17.0, "pts_allow_14_20": 1.0}
"""A defense's real game: ``pts_std`` pays its 3 sacks and its interception, and nothing
for the 17 points it allowed."""


@pytest.mark.parametrize(("pays", "scored"), [(1.0, 6.0), (7.0, 12.0), (0.0, 5.0)])
def test_a_defense_that_allowed_17_gets_what_its_league_pays(pays: float, scored: float) -> None:
    table = {**STANDARD, "pts_allow_14_20": pays}
    assert result_points(_one(_row("BUF", "DEF", ALLOWED_17)), table) == scored
    assert league_points(_one(_row("BUF", "DEF", ALLOWED_17)), table) == scored - 1.0


def test_a_league_that_does_not_list_the_band_pays_nothing_for_it() -> None:
    table = {key: pays for key, pays in STANDARD.items() if key != "pts_allow_14_20"}
    assert result_points(_one(_row("BUF", "DEF", ALLOWED_17)), table) == 5.0


def test_a_defense_that_allowed_another_number_is_as_before() -> None:
    row = _one(_row("BUF", "DEF", {"pts_std": 7.0, "sack": 3.0, "pts_allow_7_13": 1.0}))
    assert result_points(row, STANDARD) == league_points(row, STANDARD) == 7.0


def test_a_running_backs_tackle_counts_only_where_the_league_pays_for_it() -> None:
    row = _one(_row("rb", "RB", {"pts_std": 8.0, "rush_yd": 80.0, "idp_tkl": 2.0, "idp_ff": 1.0}))
    assert result_points(row, STANDARD) == 8.0
    assert result_points(row, {**STANDARD, "idp_tkl": 1.5}) == 11.0
    # A two-way player is paid for everything the league lists.
    assert result_points(row, {**STANDARD, "idp_tkl": 1.5, "idp_ff": 4.0}) == 15.0


def test_a_stat_corrected_after_the_game_counts() -> None:
    """Week 5 of 2025: a receiver's fumble recovered for a touchdown is in his stats and not
    in his ``pts_std``. Sleeper's own score for him has it."""
    row = _one(_row("wr", "WR", {"pts_std": 0.6, "rec": 1, "rec_yd": 6, "fum_rec_td": 1}))
    table = {**STANDARD, "rec": 1.0, "fum_rec_td": 6.0}
    assert result_points(row, table) == pytest.approx(7.6)
    assert played_scorer(table)(row.stats) == pytest.approx(7.6)
    assert unpaid_points(row, table) == pytest.approx(7.6 - (league_points(row, table) or 0))


def test_points_a_correction_took_away_do_not_count() -> None:
    row = _one(_row("JAX", "DEF", {"pts_std": 4.0, "sack": 3.0}))
    assert result_points(row, STANDARD) == 3.0
    assert league_points(row, STANDARD) == 4.0  # the advice's number stays


def test_a_projection_is_never_changed() -> None:
    table = {**STANDARD, "idp_tkl": 1.5}
    for raw in (_row("BUF", "DEF", ALLOWED_17), _row("rb", "RB", {"pts_std": 8, "idp_tkl": 2})):
        row = _one({**raw, "category": "proj"})
        assert result_points(row, table) == league_points(row, table)


def test_a_player_without_points_has_none() -> None:
    assert result_points(_one(_row("BUF", "DEF", {"pts_allow_14_20": 1.0})), STANDARD) is None


WEEKS = [
    [
        _row("BUF", "DEF", ALLOWED_17),
        _row("NYJ", "DEF", {"pts_std": 5.5, "sack": 5.5}),
        _row("rb", "RB", {"pts_std": 8.0, "rush_yd": 80.0, "idp_tkl": 1.0}),
        # Only a tackle, and so no ``pts_std`` in the row at all.
        _row("tackler", "WR", {"idp_tkl": 1.0}),
        # Listed again: his first row counts.
        _row("NYJ", "DEF", ALLOWED_17),
    ],
    [_row("BUF", "DEF", ALLOWED_17), _row("NYJ", "DEF", {"pts_std": 5.0, "sack": 5.0})],
    [_row("BUF", "DEF", ALLOWED_17), _row("rb", "RB", {"pts_std": 3.0})],
]
SCORING = league_scoring(0.0, table={**STANDARD, "idp_tkl": 1.0})


def _built() -> tuple[SeasonStats, SeasonStats]:
    """The season as the pages keep it, and as January's test builds it. Week 3 is this
    week: its games are not read."""
    weekly = [STAT_ROWS.validate_python(rows) for rows in WEEKS]
    held = [_pack(rows, {}) for rows in weekly]
    return form_stats_of(3, held, [], SCORING), form_stats(3, weekly, [], SCORING)


def test_the_points_the_advice_reads_stay_as_they_were() -> None:
    pages, plain = _built()
    for week in (1, 2):
        rows = STAT_ROWS.validate_python(WEEKS[week - 1])
        assert pages.week_points(week) == week_points(rows, ppr=0.0, scoring=SCORING)
        assert plain.shown_points(week) == plain.week_points(week)
    assert pages.week_points(1)["BUF"] == 5.0
    assert pages.week_points(1)["rb"] == 8.0
    assert all(getattr(pages, name) == getattr(plain, name) for name in vars(plain))


def test_only_the_points_that_differ_are_kept() -> None:
    pages, _ = _built()
    assert isinstance(pages, ShownStats)
    assert pages.corrected == ({"BUF": 6.0, "rb": 9.0, "tackler": 1.0}, {"BUF": 6.0})
    assert pages.shown_points(1) == {"BUF": 6.0, "NYJ": 5.5, "rb": 9.0, "tackler": 1.0}
    assert pages.shown_points(0) == pages.shown_points(3) == {}


def test_a_season_is_the_sum_of_its_weeks_and_ranked_on_them() -> None:
    pages, plain = _built()
    for player in ("BUF", "NYJ", "rb", "tackler"):
        line = season_line(pages, player)
        assert line is not None
        shown = [week.points for week in played_weeks(pages, player) if week.points is not None]
        assert line.points == pytest.approx(math.fsum(shown))
        assert line.games == len(shown)
    after, before = season_line(pages, "BUF"), season_line(plain, "BUF")
    assert before is not None
    assert after is not None
    assert (before.points, before.rank) == (10.0, 2)  # behind the 10.5 of NYJ
    assert (after.points, after.rank) == (12.0, 1)
