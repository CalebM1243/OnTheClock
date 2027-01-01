"""The draft report built from a finished draft: power ranking, grades, lineup slots
against the league, and the market's view of the same picks."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import numpy as np
import pytest

from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import DraftContext, Manager, SeasonSettings
from ontheclock.engine import DraftEngine
from ontheclock.engine.state import RosterEntry
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.report.build import (
    GRADES,
    ReportUnavailableError,
    _places_by_points,
    _ranks,
    _sim_player,
    grade_for,
    report_draft,
    wire_rates,
)
from ontheclock.report.simulate import SimSettings
from ontheclock.valuation.value import Baseline
from tests.factories import make_context, make_pick, make_player

QB, RB, WR = Position.QB, Position.RB, Position.WR
S = RosterSlot
LINEUP = [S.QB, S.RB, S.RB, S.WR, S.FLEX, S.BENCH]
QUICK = SimSettings(seasons=300, schedules=30)
TEAMS = 4
ROUNDS = len(LINEUP)
NFL = ("KC", "BUF", "DAL", "PHI", "SF", "MIA", "DET", "GB")


def pool() -> dict[str, tuple[Position, float]]:
    """Players q0.., r0.., w0..: the lower the number the better."""
    out: dict[str, tuple[Position, float]] = {}
    for n in range(10):
        out[f"q{n}"] = (QB, 340.0 - 12 * n)
    for n in range(20):
        out[f"r{n}"] = (RB, 260.0 - 9 * n)
    for n in range(20):
        out[f"w{n}"] = (WR, 250.0 - 8 * n)
    return out


POOL = pool()
BASELINES = [
    Baseline(
        player_id=f"sleeper:{pid}",
        name=pid.upper(),
        position=position,
        points=points,
        nfl_team=NFL[i % len(NFL)],
    )
    for i, (pid, (position, points)) in enumerate(POOL.items())
]
ADP = {
    f"sleeper:{pid}": float(place)
    for place, pid in enumerate(sorted(POOL, key=lambda p: -POOL[p][1]), start=1)
}


def context(**overrides: Any) -> DraftContext:
    return make_context(teams=TEAMS, rounds=ROUNDS, lineup=LINEUP, **overrides)


def needs(taken: list[str]) -> list[Position]:
    """What a team still needs, in the order a sane drafter fills it."""
    have = [POOL[p][0] for p in taken]
    order = [QB, RB, RB, WR]
    for position in have:
        if position in order:
            order.remove(position)
    return order or [RB, WR]


def snake(good: str = "m1", season: SeasonSettings | None = None) -> DraftEngine:
    """A finished draft: ``good`` takes the best player it needs, everyone else the
    worst one it needs (from the top 30 by points)."""
    ctx = context(season_settings=season)
    engine = DraftEngine(ctx)
    left = sorted(POOL, key=lambda p: -POOL[p][1])
    rosters: dict[str, list[str]] = {f"m{i}": [] for i in range(1, TEAMS + 1)}
    for pick_no in range(1, TEAMS * ROUNDS + 1):
        owner = ctx.owner_of_pick(pick_no)
        wanted = needs(rosters[owner])
        fits = [p for p in left if POOL[p][0] in wanted]
        choice = fits[0] if owner == good else fits[: 30 - pick_no][-1]
        left.remove(choice)
        rosters[owner].append(choice)
        player = make_player(choice, POOL[choice][0])
        engine.apply(PickMade(pick=make_pick(ctx, pick_no, player)))
    assert engine.is_complete()
    return engine


def test_grades_follow_the_win_rate() -> None:
    assert grade_for(0.70) == "A+"
    assert grade_for(GRADES[0][0]) == "A+"
    assert grade_for(0.50) == "B-"
    assert grade_for(0.47) == "C"
    assert grade_for(0.30) == "F"
    floors = [floor for floor, _grade in GRADES]
    assert floors == sorted(floors, reverse=True)


def test_waiver_pickups_score_like_a_typical_undrafted_player() -> None:
    undrafted = [(RB, 170.0), (RB, 136.0), (RB, 102.0), (RB, 0.0), (WR, 34.0), (None, 500.0)]
    rates = wire_rates(undrafted, teams=3)
    # The median of the best three backs, per game.
    assert rates[RB] == pytest.approx(136.0 / 17)
    assert rates[WR] == pytest.approx(2.0)
    assert set(rates) == {RB, WR}


def test_no_report_before_the_draft_is_over() -> None:
    engine = DraftEngine(context())
    with pytest.raises(ReportUnavailableError, match="not over"):
        report_draft(engine, BASELINES)
    # The service and the channel treat it like any "no advice for this draft".
    assert issubclass(ReportUnavailableError, AdviceUnavailableError)


def test_the_best_drafted_team_tops_the_power_ranking() -> None:
    report = report_draft(snake("m1"), BASELINES, adp=ADP, sim=QUICK)
    assert report.draft_type is DraftType.SNAKE
    assert report.seasons == QUICK.seasons
    assert [team.power_rank for team in report.teams] == [1, 2, 3, 4]
    top = report.teams[0]
    assert top.manager_id == "m1"
    assert top.slot == 1
    assert top.name == "Team 1"
    assert top.win_rate > 0.6
    assert top.grade.startswith("A")
    assert top.points_low < top.points < top.points_high
    assert 1 <= top.finish_best <= top.finish_worst <= TEAMS
    # Four teams: too few for the default playoffs.
    assert (report.playoff_teams, top.playoffs, top.title) == (None, None, None)
    assert report.regular_weeks == 17
    rates = [team.win_rate for team in report.teams]
    assert rates == sorted(rates, reverse=True)
    assert sum(rates) == pytest.approx(TEAMS / 2, abs=0.01)


def test_each_slot_is_ranked_against_the_league() -> None:
    report = report_draft(snake("m1"), BASELINES, adp=ADP, sim=QUICK)
    top = report.teams[0]
    labels = [slot.label for slot in top.lineup]
    assert labels == ["QB", "RB1", "RB2", "WR", "FLEX", "BENCH"]
    by_label = {slot.label: slot for slot in top.lineup}
    assert by_label["QB"].player_name == "Q0"
    assert by_label["QB"].points == pytest.approx(340.0 / 17, abs=0.05)
    assert by_label["QB"].league_rank == 1
    # A quarter of four teams is one: first is a strength, last a weak spot.
    assert "QB" in top.strengths
    assert not top.weak_spots or set(top.weak_spots) <= set(labels)
    worst = report.teams[-1]
    assert worst.weak_spots
    for team in report.teams:
        for slot in team.lineup:
            assert 1 <= slot.league_rank <= TEAMS
    # Every label is ranked 1 by someone.
    for i in range(len(labels)):
        assert min(team.lineup[i].league_rank for team in report.teams) == 1


def test_a_spot_nobody_has_numbers_for_is_not_ranked() -> None:
    lineup = [S.QB, S.RB, S.DL]
    ctx = make_context(teams=TEAMS, rounds=len(lineup), lineup=lineup)
    engine = DraftEngine(ctx)
    for pick_no in range(1, TEAMS * len(lineup) + 1):
        turn = (pick_no - 1) // TEAMS
        n = pick_no % TEAMS
        name, position = [(f"q{n}", QB), (f"r{n}", RB), (f"d{n}", Position.DL)][turn]
        engine.apply(PickMade(pick=make_pick(ctx, pick_no, make_player(name, position))))
    report = report_draft(engine, BASELINES, sim=QUICK)
    for team in report.teams:
        assert [slot.label for slot in team.lineup] == ["QB", "RB"]
        assert "DL" not in {*team.strengths, *team.weak_spots}


def test_the_market_view_counts_picks_gained_against_adp() -> None:
    report = report_draft(snake("m1"), BASELINES, adp=ADP, sim=QUICK)
    by_team = {team.manager_id: team for team in report.teams}
    good = by_team["m1"].market
    assert good is not None
    assert good.unit == "picks"
    # The good drafter took the best player left: never a reach by more than the
    # players the others skipped ahead of him.
    assert good.gain > 0
    assert good.league_rank == 1
    assert good.best_value is not None
    assert good.best_value.gain > 0
    for team in report.teams[1:]:
        market = team.market
        assert market is not None
        assert market.gain < good.gain
        # One pick counts for at most two rounds either way.
        if market.biggest_reach is not None:
            assert market.biggest_reach.gain >= -2 * TEAMS
            assert market.biggest_reach.pick_no is not None


def test_without_an_adp_list_there_is_no_market_view() -> None:
    report = report_draft(snake(), BASELINES, sim=QUICK)
    assert all(team.market is None for team in report.teams)


def test_a_player_with_no_projection_is_named_and_left_to_the_wire() -> None:
    known = [b for b in BASELINES if b.player_id != "sleeper:q0"]
    report = report_draft(snake("m1"), known, adp=ADP, sim=QUICK)
    top = next(team for team in report.teams if team.manager_id == "m1")
    assert top.without_projection == ("Player q0",)
    assert top.lineup[0].player_name != "Q0"


def test_team_names_come_from_the_platform() -> None:
    managers = (
        Manager(platform_id="m1", draft_slot=1, team_name="  The Champs  "),
        Manager(platform_id="m2", draft_slot=2, display_name="caleb"),
        Manager(platform_id="m3", draft_slot=3, team_name=" ", display_name=None),
        Manager(platform_id="m4", draft_slot=4),
    )
    ctx = context(managers=managers)
    engine = DraftEngine(ctx)
    for event in snake().picks:
        engine.apply(
            PickMade(
                pick=event.model_copy(update={"manager": ctx.manager(event.manager.platform_id)})
            )
        )
    report = report_draft(engine, BASELINES, sim=QUICK)
    names = {team.manager_id: team.name for team in report.teams}
    assert names == {"m1": "The Champs", "m2": "caleb", "m3": "Team 3", "m4": "Team 4"}


def test_the_same_draft_gets_the_same_report() -> None:
    engine = snake()
    first = report_draft(engine, BASELINES, adp=ADP, sim=QUICK)
    second = report_draft(engine, BASELINES, adp=ADP, sim=QUICK)
    assert first == second


def twelve_teams(
    season: SeasonSettings | None = None,
    divisions: tuple[int | None, ...] = (),
    kind: LeagueKind = LeagueKind.REDRAFT,
) -> DraftEngine:
    """A finished twelve-team draft, best players first, in a league with ``season``
    and, if given, a division for each team (in board order)."""
    teams = 12
    lineup = [S.QB, S.RB, S.WR, S.BENCH]
    managers = tuple(
        Manager(platform_id=f"m{i}", draft_slot=i, division=divisions[i - 1] if divisions else None)
        for i in range(1, teams + 1)
    )
    ctx = make_context(
        teams=teams,
        rounds=len(lineup),
        lineup=lineup,
        season_settings=season,
        managers=managers,
        league_kind=kind,
    )
    engine = DraftEngine(ctx)
    order = sorted(POOL, key=lambda p: -POOL[p][1])
    for pick_no, pid in enumerate(order[: teams * len(lineup)], start=1):
        engine.apply(PickMade(pick=make_pick(ctx, pick_no, make_player(pid, POOL[pid][0]))))
    return engine


def test_a_twelve_team_league_has_playoff_and_title_odds() -> None:
    report = report_draft(twelve_teams(), BASELINES, adp=ADP, sim=QUICK)
    assert (report.regular_weeks, report.playoff_teams) == (14, 6)
    # No settings from the league: the common season, and the report says so.
    assert not report.league_settings
    assert (report.round_weeks, report.reseed, report.median_game) == ((), False, False)
    playoffs = [team.playoffs for team in report.teams]
    titles = [team.title for team in report.teams]
    assert all(p is not None for p in playoffs)
    assert sum(p or 0.0 for p in playoffs) == pytest.approx(6.0, abs=0.01)
    assert sum(t or 0.0 for t in titles) == pytest.approx(1.0, abs=0.01)
    # Three in twelve per slot is a strength, three a weak spot.
    for team in report.teams:
        assert not set(team.strengths) & set(team.weak_spots)


def test_a_guillotine_league_has_no_playoffs_and_the_same_grades() -> None:
    """Issue #1627: the lowest score goes out each week, so there is nothing to seed."""
    usual = report_draft(twelve_teams(), BASELINES, adp=ADP, sim=QUICK)
    report = report_draft(twelve_teams(kind=LeagueKind.GUILLOTINE), BASELINES, adp=ADP, sim=QUICK)
    assert (usual.guillotine, report.guillotine) == (False, True)
    assert report.playoff_teams is None
    assert all(team.playoffs is None and team.title is None for team in report.teams)
    other = {"playoffs", "title", "finish_best", "finish_worst"}
    assert [team.model_dump(exclude=other) for team in report.teams] == [
        team.model_dump(exclude=other) for team in usual.teams
    ]
    # Its places are by points alone: the team with the most of them is likely near the top.
    most = max(report.teams, key=lambda team: team.points)
    least = min(report.teams, key=lambda team: team.points)
    assert (most.finish_best, least.finish_worst) == (1, 12)
    assert most.finish_worst < 12


def test_places_by_points_are_one_to_each_team() -> None:
    points = np.array([[90.0, 120.0, 100.0], [100.0, 100.0, 50.0]])
    assert _places_by_points(points).tolist() == [[2, 0, 1], [0, 1, 2]]


def auction(amounts: dict[str, list[tuple[str, int]]]) -> DraftEngine:
    lineup = [S.QB, S.RB, S.WR]
    ctx = make_context(
        teams=TEAMS, rounds=len(lineup), lineup=lineup, draft_type=DraftType.AUCTION, budget=100
    )
    engine = DraftEngine(ctx)
    pick_no = 0
    for manager, buys in amounts.items():
        for pid, amount in buys:
            pick_no += 1
            player = make_player(pid, POOL[pid][0])
            engine.apply(
                PickMade(pick=make_pick(ctx, pick_no, player, manager_id=manager, amount=amount))
            )
    assert engine.is_complete()
    return engine


def test_an_auction_counts_dollars_against_the_price_the_list_implies() -> None:
    engine = auction(
        {
            "m1": [("q0", 40), ("r0", 40), ("w0", 15)],  # the stars, w0 cheap
            "m2": [("q1", 30), ("r1", 30), ("w1", 30)],
            "m3": [("q2", 20), ("r2", 20), ("w2", 20)],
            "m4": [("q9", 50), ("r9", 30), ("w9", 18)],  # overpaid for the worst
        }
    )
    report = report_draft(engine, BASELINES, adp=ADP, sim=QUICK)
    assert report.draft_type is DraftType.AUCTION
    by_team = {team.manager_id: team for team in report.teams}
    assert report.teams[0].manager_id == "m1"
    m1, m4 = by_team["m1"].market, by_team["m4"].market
    assert m1 is not None
    assert m4 is not None
    assert m1.unit == "dollars"
    assert m1.gain > 0 > m4.gain
    assert m4.biggest_reach is not None
    reach = m4.biggest_reach
    assert reach.paid is not None
    assert reach.expected_price is not None
    assert reach.gain == pytest.approx(reach.expected_price - reach.paid, abs=0.11)
    # The prices the list implies spend the room's money: $1 a player and the rest
    # shared out.
    expected = [
        pick.expected_price
        for team in report.teams
        if team.market is not None
        for pick in (team.market.best_value, team.market.biggest_reach)
        if pick is not None and pick.expected_price is not None
    ]
    assert all(price >= 1.0 for price in expected)


def test_keepers_are_left_out_of_the_market_view_in_a_snake() -> None:
    ctx = context()
    engine = DraftEngine(ctx)
    left = sorted(POOL, key=lambda p: -POOL[p][1])
    rosters: dict[str, list[str]] = {f"m{i}": [] for i in range(1, TEAMS + 1)}
    for pick_no in range(1, TEAMS * ROUNDS + 1):
        owner = ctx.owner_of_pick(pick_no)
        fits = [p for p in left if POOL[p][0] in needs(rosters[owner])]
        # m1's first pick is a keeper: the worst player it could have, far past his ADP.
        choice = fits[-1] if (owner, len(rosters[owner])) == ("m1", 0) else fits[0]
        left.remove(choice)
        rosters[owner].append(choice)
        player = make_player(choice, POOL[choice][0])
        keeper = (owner, len(rosters[owner])) == ("m1", 1)
        engine.apply(PickMade(pick=make_pick(ctx, pick_no, player, is_keeper=keeper)))
    report = report_draft(engine, BASELINES, adp=ADP, sim=QUICK)
    m1 = next(team.market for team in report.teams if team.manager_id == "m1")
    assert m1 is not None
    kept = rosters["m1"][0].upper()
    picks = [p for p in (m1.best_value, m1.biggest_reach) if p is not None]
    assert all(pick.player_name != kept for pick in picks)
    # Counted, the keeper would have been a reach of two whole rounds.
    assert m1.biggest_reach is None or m1.biggest_reach.gain > -2 * TEAMS


def test_keepers_prices_come_out_of_the_money_left_to_bid() -> None:
    buys = {
        "m1": [("q0", 40), ("r0", 40), ("w0", 15)],
        "m2": [("q1", 30), ("r1", 30), ("w1", 30)],
        "m3": [("q2", 20), ("r2", 20), ("w2", 20)],
        "m4": [("q9", 50), ("r9", 30), ("w9", 18)],
    }

    def prices(keeper_price: int) -> dict[str, float]:
        """Expected prices shown, with m1's quarterback kept at ``keeper_price``."""
        lineup = [S.QB, S.RB, S.WR]
        ctx = make_context(
            teams=TEAMS, rounds=len(lineup), lineup=lineup, draft_type=DraftType.AUCTION, budget=100
        )
        engine = DraftEngine(ctx)
        pick_no = 0
        for manager, team in buys.items():
            for pid, amount in team:
                pick_no += 1
                keeper = pid == "q0"
                pick = make_pick(
                    ctx,
                    pick_no,
                    make_player(pid, POOL[pid][0]),
                    manager_id=manager,
                    amount=keeper_price if keeper else amount,
                    is_keeper=keeper,
                )
                engine.apply(PickMade(pick=pick))
        report = report_draft(engine, BASELINES, adp=ADP, sim=QUICK)
        return {
            pick.player_name: pick.expected_price
            for team in report.teams
            if team.market is not None
            for pick in (team.market.best_value, team.market.biggest_reach)
            if pick is not None and pick.expected_price is not None
        }

    cheap, dear = prices(1), prices(60)
    assert "Player q0" not in cheap
    shared = set(cheap) & set(dear)
    assert shared
    # The dearer the keeper, the less money was left to bid: every drafted player's
    # expected price drops.
    assert all(dear[name] < cheap[name] for name in shared)


def test_best_value_is_only_a_pick_that_beat_its_adp() -> None:
    # Everyone takes the best player left: no pick beats its ADP by much, and the
    # worst drafter's picks are all reaches.
    report = report_draft(snake("m1"), BASELINES, adp=ADP, sim=QUICK)
    for team in report.teams:
        market = team.market
        assert market is not None
        if market.best_value is not None:
            assert market.best_value.gain > 0
        if market.biggest_reach is not None:
            assert market.biggest_reach.gain < 0
    worst = next(team.market for team in report.teams if team.manager_id == "m2")
    assert worst is not None
    assert worst.best_value is None or worst.best_value.gain > 0


def test_a_report_needs_two_teams_with_players() -> None:
    ctx = make_context(teams=2, rounds=1, lineup=[S.QB])
    engine = DraftEngine(ctx)
    for pick_no in (1, 2):
        player = make_player(f"q{pick_no}", QB)
        engine.apply(PickMade(pick=make_pick(ctx, pick_no, player, manager_id="m1")))
    assert engine.is_complete()
    with pytest.raises(ReportUnavailableError, match="at least two teams"):
        report_draft(engine, BASELINES, sim=QUICK)


def test_research_games_are_kept_within_a_season() -> None:
    entry = RosterEntry(player=make_player("r0", RB))

    def games(expected: float) -> float:
        known = SimpleNamespace(
            baseline=BASELINES[10], points=200.0, adjustment=SimpleNamespace(games=expected)
        )
        return _sim_player(entry, cast(Any, known)).games

    assert games(11.5) == 11.5
    assert games(25.0) == 17.0
    assert games(0.0) == 1.0


def test_the_leagues_own_season_sets_the_playoff_odds() -> None:
    own = SeasonSettings(
        regular_weeks=13, playoff_teams=4, round_weeks=(1, 2), reseed=True, median_game=True
    )
    report = report_draft(twelve_teams(own), BASELINES, adp=ADP, sim=QUICK)
    assert report.league_settings
    assert (report.regular_weeks, report.playoff_teams) == (13, 4)
    assert (report.round_weeks, report.reseed, report.median_game) == ((1, 2), True, True)
    playoffs = [team.playoffs or 0.0 for team in report.teams]
    assert sum(playoffs) == pytest.approx(4.0, abs=0.01)
    assert sum(team.title or 0.0 for team in report.teams) == pytest.approx(1.0, abs=0.01)


def test_a_league_whose_season_is_the_common_one_gets_the_same_report() -> None:
    common = report_draft(twelve_teams(), BASELINES, adp=ADP, sim=QUICK)
    own = report_draft(
        twelve_teams(SeasonSettings(regular_weeks=14, playoff_teams=6)),
        BASELINES,
        adp=ADP,
        sim=QUICK,
    )
    assert own.league_settings
    assert own.teams == common.teams
    assert own.model_copy(update={"league_settings": False}) == common


def test_a_small_league_with_its_own_playoffs_gets_playoff_odds() -> None:
    # Four teams: too few for the common playoffs, but this league says two make it.
    two = SeasonSettings(regular_weeks=14, playoff_teams=2)
    report = report_draft(snake("m1", two), BASELINES, adp=ADP, sim=QUICK)
    assert (report.league_settings, report.playoff_teams) == (True, 2)
    playoffs = [team.playoffs or 0.0 for team in report.teams]
    assert sum(playoffs) == pytest.approx(2.0, abs=0.01)
    assert report.teams[0].manager_id == "m1"
    assert playoffs[0] == max(playoffs)
    # A field bigger than the league: everyone is in.
    six = SeasonSettings(regular_weeks=14, playoff_teams=6)
    everyone = report_draft(snake("m1", six), BASELINES, adp=ADP, sim=QUICK)
    assert everyone.playoff_teams == TEAMS
    assert all(team.playoffs == 1.0 for team in everyone.teams)


def test_division_winners_take_the_top_seeds() -> None:
    plain = report_draft(twelve_teams(), BASELINES, adp=ADP, sim=QUICK)
    assert plain.divisions == 0
    # The twelfth team alone in its division wins it every season.
    split = report_draft(twelve_teams(divisions=(1,) * 11 + (2,)), BASELINES, adp=ADP, sim=QUICK)
    assert split.divisions == 2
    assert not split.league_settings  # divisions alone don't make the season the league's
    lone = next(team for team in split.teams if team.manager_id == "m12")
    before = next(team for team in plain.teams if team.manager_id == "m12")
    assert lone.playoffs == 1.0
    assert before.playoffs is not None
    assert before.playoffs < 1.0
    assert lone.finish_worst <= 2
    assert sum(team.playoffs or 0.0 for team in split.teams) == pytest.approx(6.0, abs=0.01)
    # With the league's own season too.
    own = SeasonSettings(regular_weeks=14, playoff_teams=4)
    both = report_draft(
        twelve_teams(own, divisions=(1,) * 11 + (2,)), BASELINES, adp=ADP, sim=QUICK
    )
    assert (both.league_settings, both.playoff_teams, both.divisions) == (True, 4, 2)


def test_a_league_without_divisions_gets_the_same_report() -> None:
    plain = report_draft(twelve_teams(), BASELINES, adp=ADP, sim=QUICK)
    # Every team in one division, or one team in a second and the rest in none: no
    # two divisions with teams, so no division seeding.
    for divisions in ((1,) * 12, (None,) * 11 + (2,)):
        same = report_draft(twelve_teams(divisions=divisions), BASELINES, adp=ADP, sim=QUICK)
        assert same == plain


def test_a_pick_taken_exactly_at_its_adp_is_neither_value_nor_reach() -> None:
    engine = snake("m1")
    on_the_dot = {
        entry.player.player_key: float(entry.pick_no or 0)
        for team in engine.snapshot().teams
        for entry in team.entries
    }
    report = report_draft(engine, BASELINES, adp=on_the_dot, sim=QUICK)
    for team in report.teams:
        market = team.market
        assert market is not None
        assert market.gain == 0
        assert market.best_value is None
        assert market.biggest_reach is None
        assert market.league_rank == 1  # all tied: they share the best rank


def test_ranks_give_ties_the_better_place_and_ignore_float_dust() -> None:
    assert _ranks([3.0, 5.0, 3.0, 1.0]) == [2, 1, 2, 4]
    assert _ranks([1.0, 1.0 + 5e-10]) == [1, 1]  # the same number, to a billionth
    assert _ranks([1.0, 1.0 + 5e-9]) == [2, 1]
    assert _ranks([]) == []


def test_a_kept_player_counts_in_the_grade_like_any_pick() -> None:
    def m1(keeps: bool) -> tuple[float, str]:
        ctx = context()
        engine = DraftEngine(ctx)
        left = sorted(POOL, key=lambda p: -POOL[p][1])
        rosters: dict[str, list[str]] = {f"m{i}": [] for i in range(1, TEAMS + 1)}
        for pick_no in range(1, TEAMS * ROUNDS + 1):
            owner = ctx.owner_of_pick(pick_no)
            choice = next(p for p in left if POOL[p][0] in needs(rosters[owner]))
            keeper = keeps and owner == "m1" and not rosters[owner]
            left.remove(choice)
            rosters[owner].append(choice)
            player = make_player(choice, POOL[choice][0])
            engine.apply(PickMade(pick=make_pick(ctx, pick_no, player, is_keeper=keeper)))
        report = report_draft(engine, BASELINES, adp=ADP, sim=QUICK)
        team = next(t for t in report.teams if t.manager_id == "m1")
        return team.points, team.grade

    assert m1(keeps=True) == m1(keeps=False)
