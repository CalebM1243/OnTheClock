"""Odds from the current week on and what a roster move does to them (#316)."""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import pytest

from ontheclock.backtest.season import SeasonFormat
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.playoffodds.moves import (
    LeagueState,
    Move,
    OddsPlayer,
    RosterChange,
    odds_delta,
    simulate_from_week,
    slot_order,
)

SLOTS = (
    RosterSlot.QB,
    RosterSlot.RB,
    RosterSlot.RB,
    RosterSlot.WR,
    RosterSlot.WR,
    RosterSlot.TE,
    RosterSlot.FLEX,
)
ROSTER = (
    Position.QB,
    Position.RB,
    Position.RB,
    Position.RB,
    Position.WR,
    Position.WR,
    Position.WR,
    Position.TE,
)
WIRE = {Position.QB: 10.0, Position.RB: 5.0, Position.WR: 5.0, Position.TE: 3.0}


def _schedule(teams: int, weeks: int) -> np.ndarray[Any, Any]:
    ring = list(range(teams))
    out = np.full((weeks, teams), -1, dtype=np.int64)
    for w in range(weeks):
        for a in range(teams // 2):
            x, y = ring[a], ring[teams - 1 - a]
            out[w, x], out[w, y] = y, x
        ring = [ring[0], ring[-1], *ring[1:-1]]
    return out


def _team(t: int, level: float, weeks: int, chance: float = 0.95) -> tuple[OddsPlayer, ...]:
    return tuple(
        OddsPlayer(
            f"t{t}-{i}", pos, level * (1.6 if pos is Position.QB else 1.0), (chance,) * weeks
        )
        for i, pos in enumerate(ROSTER)
    )


def _state(
    teams: int = 8,
    *,
    regular: int = 8,
    playoff_teams: int = 4,
    played: int = 4,
    levels: list[float] | None = None,
    points: np.ndarray[Any, Any] | None = None,
    opponent: np.ndarray[Any, Any] | None = None,
    **fmt_args: Any,
) -> LeagueState:
    fmt = SeasonFormat(regular_weeks=regular, playoff_teams=playoff_teams, **fmt_args)
    levels = levels or [12.0] * teams
    remaining = fmt.weeks - played
    if points is None:
        rng = np.random.default_rng(3)
        points = rng.normal(100, 15, (teams, played)).round(1)
    if opponent is None:
        opponent = _schedule(teams, regular)
    return LeagueState(
        fmt=fmt,
        played=played,
        points=np.asarray(points, dtype=float),
        opponent=opponent,
        rosters=tuple(_team(t, levels[t], remaining) for t in range(teams)),
        slots=SLOTS,
        wire=WIRE,
    )


def _star(state: LeagueState, name: str = "star", rate: float = 30.0) -> OddsPlayer:
    return OddsPlayer(name, Position.RB, rate, (0.95,) * state.remaining)


# ------------------------------------------------------------------------- odds


def test_odds_sum_to_the_field_and_one_title() -> None:
    run = simulate_from_week(_state(levels=[10, 11, 12, 13, 14, 15, 16, 17]), sims=400)
    assert run.playoffs.sum() == pytest.approx(4)
    assert run.titles.sum() == pytest.approx(1)
    assert (run.titles <= run.playoffs + 1e-9).all()
    # Better rosters have better odds.
    assert run.playoffs[7] > run.playoffs[0]
    assert run.titles[7] > run.titles[0]


def test_same_seed_same_odds_and_another_seed_differs() -> None:
    state = _state()
    a = simulate_from_week(state, sims=300, seed=4)
    b = simulate_from_week(state, sims=300, seed=4)
    c = simulate_from_week(state, sims=300, seed=5)
    assert (a.playoffs == b.playoffs).all()
    assert (a.titles == b.titles).all()
    assert not (a.titles == c.titles).all()


def test_completed_weeks_are_fixed_and_only_the_rest_is_played() -> None:
    # Six of eight regular weeks played: teams 0 and 1 have won every game by a mile,
    # teams 6 and 7 lost every one. The rest of the field is level.
    teams, regular, played = 8, 8, 6
    points = np.full((teams, played), 100.0)
    points[0] = points[1] = 400.0
    points[6] = points[7] = 0.0
    state = _state(teams, regular=regular, playoff_teams=2, played=played, points=points)
    run = simulate_from_week(state, sims=300)
    # Two games left cannot catch up four wins: 0 and 1 are in, 6 and 7 are out.
    assert run.playoffs[0] == 1.0
    assert run.playoffs[1] == 1.0
    assert run.playoffs[6] == 0.0
    assert run.playoffs[7] == 0.0
    assert run.titles[6] == 0.0
    assert run.titles[7] == 0.0


def test_the_real_remaining_schedule_decides_a_head_to_head() -> None:
    # Four teams, two make it, one regular week left. After three weeks team 0 is 3-0
    # and the rest are 1-2; team 1 has by far the most points, team 3 the best roster.
    played = np.array([[1, 0, 3, 2], [2, 3, 0, 1], [3, 2, 1, 0]])
    points = np.array([[200, 100, 100], [190, 200, 150], [50, 90, 160], [60, 50, 90]], dtype=float)
    levels = [8.0, 8.0, 8.0, 30.0]

    def odds(last_week: list[int]) -> np.ndarray[Any, Any]:
        opponent = np.vstack([played, [last_week]])
        state = _state(
            4, regular=4, playoff_teams=2, played=3, levels=levels,
            points=points, opponent=opponent,
        )  # fmt: skip
        run = simulate_from_week(state, sims=600)
        assert run.playoffs.sum() == pytest.approx(2)
        assert run.playoffs[0] == 1.0  # three wins: in whatever happens
        return run.playoffs

    # Team 1 against the strong team 3: it needs an upset.
    hard = odds([2, 3, 0, 1])
    # Team 1 against team 2, an even game: a win ties team 3 on wins and points win it.
    even = odds([3, 2, 1, 0])
    assert even[1] > hard[1] + 0.25


def test_unknown_future_pairings_are_drawn() -> None:
    state = _state()
    opponent = state.opponent.copy()
    opponent[6:] = -2
    run = simulate_from_week(
        LeagueState(state.fmt, 4, state.points, opponent, state.rosters, SLOTS, WIRE), sims=200
    )
    assert run.playoffs.sum() == pytest.approx(4)
    assert (run.opponent[:, 6:] >= -1).all()


def test_a_played_week_with_unknown_pairings_is_refused() -> None:
    state = _state()
    opponent = state.opponent.copy()
    opponent[1] = -2
    with pytest.raises(ValueError, match="pairings are unknown"):
        LeagueState(state.fmt, 4, state.points, opponent, state.rosters, SLOTS, WIRE)


def test_a_division_winner_makes_it_however_weak() -> None:
    # Team 7 is the only team of its division: it wins it and is in, though worst.
    points = np.full((8, 4), 120.0)
    points[7] = 10.0
    state = _state(
        points=points,
        levels=[12, 12, 12, 12, 12, 12, 12, 4],
        divisions=(0, 0, 0, 0, 0, 0, 0, 1),
    )
    run = simulate_from_week(state, sims=200)
    assert run.playoffs[7] == 1.0
    plain = simulate_from_week(
        _state(points=points, levels=[12, 12, 12, 12, 12, 12, 12, 4]), sims=200
    )
    assert plain.playoffs[7] < 0.05


def test_the_median_game_counts_wins() -> None:
    # Team 0 lost every game by a hair but beat the median every week: with a median
    # game it has as many wins as a .500 team.
    teams, played = 8, 6
    opponent = _schedule(teams, 8)
    points = np.full((teams, played), 100.0)
    for w in range(played):
        points[opponent[w, 0], w] = 151.0
        points[0, w] = 150.0
    base = _state(teams, played=played, points=points, opponent=opponent)
    median = _state(teams, played=played, points=points, opponent=opponent, median_game=True)
    assert (
        simulate_from_week(median, sims=300).playoffs[0]
        > simulate_from_week(base, sims=300).playoffs[0]
    )


@pytest.mark.parametrize("reseed", [False, True])
def test_reseeding_and_two_week_rounds_still_give_one_champion(reseed: bool) -> None:
    state = _state(
        10, regular=8, playoff_teams=6, levels=list(range(8, 18)),
        reseed=reseed, round_weeks=(1, 1, 2),
    )  # fmt: skip
    run = simulate_from_week(state, sims=300)
    assert run.playoffs.sum() == pytest.approx(6)
    assert run.titles.sum() == pytest.approx(1)


def test_level_teams_get_level_odds() -> None:
    points = np.full((8, 4), 100.0)  # every game so far a tie
    run = simulate_from_week(_state(points=points), sims=2000)
    assert run.playoffs.max() - run.playoffs.min() < 0.12
    assert run.titles.max() - run.titles.min() < 0.08


def test_the_playoffs_already_under_way() -> None:
    # Regular season over (8 weeks) and one playoff week played.
    state = _state(played=9, levels=list(range(8, 16)))
    run = simulate_from_week(state, sims=200)
    assert set(np.unique(run.playoffs)) <= {0.0, 1.0}
    assert run.titles.sum() == pytest.approx(1)


# ------------------------------------------------------------------------ moves


def test_an_empty_move_changes_nothing_exactly() -> None:
    state = _state()
    delta = odds_delta(state, Move(), sims=300)
    for team in delta.teams:
        assert team.playoffs[0] == team.playoffs[1]
        assert team.title[0] == team.title[1]
        assert team.playoffs_interval == (0.0, 0.0)


def test_adding_a_star_raises_the_team_and_lowers_its_rivals() -> None:
    state = _state()
    base = simulate_from_week(state, sims=1000)
    move = Move((RosterChange(2, (_star(state),), ("t2-3",)),))
    delta = odds_delta(state, move, base=base)
    mine = delta.teams[2]
    assert mine.playoffs_change > 0.05
    assert mine.title_change > 0.03
    lo, hi = mine.playoffs_interval
    assert 0 < lo <= mine.playoffs_change <= hi
    rivals = sum(t.playoffs_change for t in delta.teams if t.team != 2)
    assert rivals == pytest.approx(-mine.playoffs_change, abs=1e-9)
    # Only the team that moved was played again: a rival's own points are the same.
    assert (delta.after.weeks[:, 5, :] == base.weeks[:, 5, :]).all()


def test_shared_draws_make_small_deltas_tight() -> None:
    # A marginal swap: the interval should be far narrower than two independent runs'
    # noise (about 2 x 1.6 x sqrt(p(1-p)/n) ~ 5 points at n=1000).
    state = _state()
    move = Move(
        (
            RosterChange(
                1, (OddsPlayer("bench", Position.WR, 6.0, (0.95,) * state.remaining),), ("t1-6",)
            ),
        )
    )
    delta = odds_delta(state, move, sims=1000).teams[1]
    lo, hi = delta.playoffs_interval
    assert hi - lo < 0.03


def test_a_trade_moves_both_teams() -> None:
    state = _state()
    star = _star(state, "t0-star", 28.0)
    rosters = list(state.rosters)
    rosters[0] = (*rosters[0], star)
    state = LeagueState(state.fmt, 4, state.points, state.opponent, tuple(rosters), SLOTS, WIRE)
    filler = state.rosters[5][1]
    trade = Move(
        (
            RosterChange(0, (filler,), ("t0-star",)),
            RosterChange(5, (star,), (filler.player_id,)),
        )
    )
    delta = odds_delta(state, trade, sims=800)
    assert delta.teams[0].playoffs_change < 0 < delta.teams[5].playoffs_change


def test_the_set_lineup_for_next_week() -> None:
    state = _state()
    base = simulate_from_week(state, sims=800)
    team = int(np.argmin(np.abs(base.playoffs - 0.5)))  # a team on the bubble
    # Benching every starter next week (an empty lineup) can only cost odds.
    delta = odds_delta(state, Move(lineup=(team, ())), base=base).teams[team]
    assert delta.playoffs_change < -0.05
    # The best lineup set by hand changes little.
    best = tuple(p.player_id for p in state.rosters[team][:7])
    same = odds_delta(state, Move(lineup=(team, best)), base=base).teams[team]
    assert abs(same.playoffs_change) < abs(delta.playoffs_change)


@pytest.mark.parametrize(
    ("move", "message"),
    [
        (Move((RosterChange(0, (), ("nobody",)),)), "does not have"),
        (Move((RosterChange(9, (), ()),)), "no team"),
        (Move((RosterChange(0, (OddsPlayer("t0-1", Position.RB, 5.0, (1.0,) * 8),)),)), "already"),
        (Move(lineup=(0, ("t1-0",))), "does not have"),
        (Move(lineup=(0, ("t0-0",) * 9)), "more players"),
    ],
)
def test_bad_moves_are_refused(move: Move, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        odds_delta(_state(), move, sims=50)


def test_a_base_of_another_state_is_refused() -> None:
    base = simulate_from_week(_state(), sims=50)
    with pytest.raises(ValueError, match="another state"):
        odds_delta(_state(), Move(), base=base)


def test_bad_states_are_refused() -> None:
    state = _state()
    with pytest.raises(ValueError, match="chance for each week"):
        LeagueState(state.fmt, 5, np.zeros((8, 5)), state.opponent, state.rosters, SLOTS, WIRE)
    with pytest.raises(ValueError, match="0 to 1"):
        OddsPlayer("x", Position.RB, 5.0, (1.5,))
    with pytest.raises(ValueError, match="number"):
        OddsPlayer("x", Position.RB, float("nan"), (1.0,))
    with pytest.raises(ValueError, match="sims"):
        simulate_from_week(state, sims=0)


def test_slot_order_fills_fixed_slots_before_flex() -> None:
    order = slot_order((RosterSlot.FLEX, RosterSlot.SUPER_FLEX, RosterSlot.RB, RosterSlot.BENCH))
    assert order == [RosterSlot.RB, RosterSlot.FLEX, RosterSlot.SUPER_FLEX]


def test_a_delta_is_fast_with_the_base_kept() -> None:
    # The server's budget: one move within a second on a 12-team league once the base
    # run is kept (issue #316). Best of three, so a busy runner doesn't flake it.
    state = _state(12, regular=14, playoff_teams=6, played=6, levels=list(range(8, 20)))
    base = simulate_from_week(state)
    move = Move((RosterChange(4, (_star(state),), ("t4-3",)),))
    took = []
    for _ in range(3):
        started = time.perf_counter()
        odds_delta(state, move, base=base)
        took.append(time.perf_counter() - started)
    assert min(took) < 1.0


def _bad(**changes: Any) -> LeagueState:
    state = _state()
    fields = {
        "fmt": state.fmt,
        "played": state.played,
        "points": state.points,
        "opponent": state.opponent,
        "rosters": state.rosters,
        "slots": SLOTS,
        "wire": WIRE,
    }
    fields.update(changes)
    return LeagueState(**fields)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"played": 10}, "played weeks"),
        ({"points": np.zeros((8, 3))}, "a row per team"),
        ({"opponent": np.zeros((3, 8), dtype=np.int64)}, "regular week"),
        ({"fmt": SeasonFormat(8, 4, divisions=(0, 1))}, "divisions"),
        ({"points": np.full((8, 4), np.nan)}, "numbers"),
        ({"lineups": {8: ()}}, "no team"),
    ],
)
def test_bad_league_states_are_refused(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _bad(**changes)


def test_more_playoff_teams_than_teams_is_refused() -> None:
    state = _state(4, playoff_teams=2)
    with pytest.raises(ValueError, match="playoff teams"):
        LeagueState(
            SeasonFormat(8, 8), 4, state.points, state.opponent, state.rosters, SLOTS, WIRE
        )


def test_an_empty_roster_plays_the_wire() -> None:
    state = _state()
    rosters = list(state.rosters)
    rosters[0] = ()
    empty = _bad(rosters=tuple(rosters))
    run = simulate_from_week(empty, sims=200)
    assert (run.weeks[:, 0, :] > 0).all()  # every slot from the wire
    assert run.playoffs[0] < run.playoffs[1:].max()


def test_one_season_has_no_interval_to_give() -> None:
    state = _state()
    move = Move((RosterChange(2, (_star(state),), ("t2-3",)),))
    delta = odds_delta(state, move, sims=1).teams[2]
    lo, hi = delta.playoffs_interval
    assert lo == hi == delta.playoffs_change
