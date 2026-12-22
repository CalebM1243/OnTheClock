"""Pins found by mutation testing the waiver replay and its baseline strategies.

Each test fails if the named rule of the replay changes, which would move the backtest's
numbers without any other test noticing.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace

import pytest

from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.replay import (
    Claim,
    ReplayError,
    ReplayLeague,
    SeatView,
    real_season,
    replay,
    rival_points,
)
from ontheclock.waivers.strategies import Late, SimpleRule, _Lagged, min_bid
from tests.waiver_helpers import DRAFT, WEEKS, base_points, claim, make_season, make_stats


@dataclass(frozen=True)
class Plan:
    """Claims by week, keeping every view it was shown."""

    plan: dict[int, tuple[Claim, ...]] = field(default_factory=dict)
    seen: list[SeatView] = field(default_factory=list)
    name: str = "plan"

    def claims(self, view: SeatView) -> Sequence[Claim]:
        self.seen.append(view)
        return self.plan.get(view.week, ())


def _league(**kwargs: object) -> ReplayLeague:
    stats = make_stats()
    return ReplayLeague.build(make_season(stats, **kwargs), stats)  # type: ignore[arg-type]


def test_reserve_slots_do_not_count_toward_the_roster_cap() -> None:
    positions = ("QB", "RB", "WR", "FLEX", "BN", "BN", "IR", "TAXI")
    assert _league(roster_positions=positions).roster_cap == 6


def test_a_league_without_a_playoff_week_setting_plays_through_week_14() -> None:
    stats = make_stats()
    long = replace(stats, points=stats.points * 5, active=stats.active * 5,
                   teams_playing=stats.teams_playing * 5)  # fmt: skip
    season = make_season(stats, settings={})
    weeks = tuple(
        season.weeks[0].model_copy(update={"week": n, "transactions": ()}) for n in range(1, 19)
    )
    league = ReplayLeague.build(season.model_copy(update={"weeks": weeks}), long)
    assert league.weeks == tuple(range(1, 15))


def test_week_one_takes_only_the_draft_not_that_weeks_pickups() -> None:
    league = _league(rosters={(2, 1): [*DRAFT[2], "spare"]})
    assert league.held_before(2, 1) == frozenset(DRAFT[2])


def test_the_draft_decides_the_starting_roster_over_the_first_weeks() -> None:
    league = _league(rosters={(1, 1): ["q1", "r1", "r2", "w1", "spare"]})
    assert league.initial[1] == frozenset(DRAFT[1])


def test_teams_without_a_matchup_play_nobody() -> None:
    stats = make_stats()
    season = make_season(stats)
    byes = tuple(
        w.model_copy(update={"teams": tuple(
            t.model_copy(update={"matchup_id": None}) for t in w.teams
        )})
        for w in season.weeks
    )  # fmt: skip
    league = ReplayLeague.build(season.model_copy(update={"weeks": byes}), stats)
    assert [league.opponent(t, 1) for t in league.teams] == [None] * 4
    assert real_season(league, 1).wins == 0


def test_only_waiver_claims_compete_with_the_seat() -> None:
    free_add = claim(2, "w9", 3, 50).model_copy(update={"type": "free_agent"})
    league = _league(claims=[free_add])
    assert league.claims_by_run == {}


def test_a_seat_without_a_roster_is_refused_by_name() -> None:
    with pytest.raises(ReplayError, match="no starting roster"):
        replay(_league(), 99, Plan(), Knowledge(make_stats()))


def test_each_run_sees_what_is_left_of_the_season_and_the_budget() -> None:
    league = _league()
    plan = Plan({2: (Claim("w9", "r9", 30),)})
    replay(league, 1, plan, Knowledge(league.stats))
    assert [v.remaining for v in plan.seen] == [(1, 2, 3, 4), (2, 3, 4), (3, 4), (4,)]
    assert [v.budget for v in plan.seen] == [100, 100, 70, 70]


def test_a_claim_may_spend_the_whole_budget() -> None:
    league = _league()
    result = replay(league, 1, Plan({2: (Claim("w9", "r9", 100),)}), Knowledge(league.stats))
    assert (result.adds, result.spent) == (1, 100)


def test_the_dropped_player_leaves_the_roster() -> None:
    league = _league()
    plan = Plan({2: (Claim("w9", "r9", 0),)})
    replay(league, 1, plan, Knowledge(league.stats))
    assert plan.seen[2].roster == frozenset(DRAFT[1]) - {"r9"} | {"w9"}


def test_a_starter_with_no_stats_scores_nothing() -> None:
    stats = make_stats(missing={w: {"w1"} for w in range(1, WEEKS + 1)})
    season = make_season(stats)
    league = ReplayLeague.build(season, stats)
    week = base_points("q1") + base_points("r1") + base_points("r2")
    assert real_season(league, 1).points == (week,) * WEEKS


def test_the_real_manager_makes_no_adds_in_the_report() -> None:
    real = real_season(_league(), 1)
    assert (real.spent, real.adds) == (0, 0)


def test_a_rivals_lost_starters_each_get_a_different_best_substitute() -> None:
    stats = make_stats()
    roster = [*DRAFT[2], "r11"]  # r10 is already on its bench
    league = ReplayLeague.build(make_season(stats, rosters={(2, 1): roster}), stats)
    plain = rival_points(league, 2, 1, frozenset())
    # Team 2 starts r3 and r4; with both gone its bench RBs r10 (4) and r11 (3) come in,
    # one each, the better one first.
    one = rival_points(league, 2, 1, frozenset({"r3"}))
    both = rival_points(league, 2, 1, frozenset({"r3", "r4"}))
    assert one == plain - base_points("r3") + base_points("r10")
    assert both == plain - base_points("r3") - base_points("r4") + base_points("r10") + base_points(
        "r11"
    )


def test_a_team_with_no_week_scores_nothing_and_a_missing_total_reads_zero() -> None:
    league = _league()
    assert rival_points(league, 99, 1, frozenset()) == 0.0
    season = league.season
    blank = season.weeks[0].model_copy(update={"teams": tuple(
        t.model_copy(update={"points": None}) for t in season.weeks[0].teams
    )})  # fmt: skip
    league = ReplayLeague.build(
        season.model_copy(update={"weeks": (blank, *season.weeks[1:])}), make_stats()
    )
    assert rival_points(league, 2, 1, frozenset()) == 0.0


def test_ties_count_half_in_wins_and_all_play() -> None:
    stats = make_stats()
    same = make_season(stats, rosters={(t, w): DRAFT[1] for t in range(1, 5) for w in range(1, 5)})
    real = real_season(ReplayLeague.build(same, stats), 1)
    assert real.wins == WEEKS * 0.5
    assert real.all_play == 0.5


def test_playoff_places_go_to_the_most_wins() -> None:
    league = _league(settings={"playoff_week_start": 5.0, "playoff_teams": 1.0})
    # Team 1 has the best roster; team 3 wins its matchups against team 4 but scores less.
    assert [real_season(league, t).made_playoffs for t in league.teams] == [
        True, False, False, False,
    ]  # fmt: skip
    assert real_season(league, 3).wins == WEEKS


def test_the_simple_rule_needs_a_full_point_of_gain_and_bids_nothing() -> None:
    assert SimpleRule().min_gain == 1.0
    assert Late(SimpleRule()).delay == 1
    league = _league()
    view = SeatView(2, (2, 3, 4), league.initial[1], frozenset({"w9"}), 100, 6, league.seats,
                    league.stats.positions, Knowledge(league.stats))  # fmt: skip
    assert min_bid(view) == 0


def test_a_loss_counts_nothing_in_wins_and_all_play() -> None:
    worst = real_season(_league(), 4)
    assert (worst.wins, worst.all_play) == (0.0, 0.0)


def test_late_news_never_reads_past_the_week_it_is_lagged_to() -> None:
    knowledge = Knowledge(make_stats(preseason={"w2": 20.0}))
    assert knowledge.per_game("w2", 2) != knowledge.per_game("w2", 1)
    assert _Lagged(knowledge, 1).per_game("w2", 2) == knowledge.per_game("w2", 1)
    # A player first seen in week 1 had no known team before the season.
    stats = make_stats()
    new = replace(stats, teams_seen={**stats.teams_seen, "w2": ((1, "AAA"),)})
    assert _Lagged(Knowledge(new), 1).outlook("w2", 2, 1) == 0.0
