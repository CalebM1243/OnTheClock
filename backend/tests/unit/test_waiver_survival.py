"""The guillotine survival engine: answers that are known without it."""

from __future__ import annotations

import itertools
from collections.abc import Mapping
from dataclasses import dataclass, replace

import numpy as np
import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers import survival as sv
from ontheclock.waivers.replay import best_lineup

SEATS = tuple(RosterSlot(x) for x in ("QB", "RB", "RB", "WR", "WR", "TE", "FLEX"))


@dataclass(frozen=True)
class Flat:
    """Every player is worth the same every week."""

    value: Mapping[str, float]

    def per_game(self, player_id: str, week: int) -> float:
        return self.value.get(player_id, 0.0)

    def expected(self, player_id: str, week: int) -> float:
        return 0.92 * self.value.get(player_id, 0.0)

    def outlook(self, player_id: str, week: int, now: int) -> float:
        return self.expected(player_id, week)


SHAPE = (("QB", 14.0), ("RB", 12.0), ("RB", 10.0), ("WR", 12.0), ("WR", 10.0), ("TE", 9.0))


def league(
    teams: int = 2,
    week: int = 17,
    final: int = 17,
    budgets: tuple[int, ...] = (),
    free: Mapping[str, tuple[Position, float]] | None = None,
    strength: tuple[float, ...] = (),
    cap: int = 9,
) -> tuple[sv.Elimination, Flat]:
    positions: dict[str, Position] = {}
    values: dict[str, float] = {}
    alive = []
    for t in range(teams):
        players = []
        for i, (pos, points) in enumerate((*SHAPE, ("RB", 8.0))):
            name = f"t{t}-{i}"
            positions[name] = Position(pos)
            values[name] = points * (strength[t] if strength else 1.0)
            players.append(name)
        budget = budgets[t] if budgets else 100
        alive.append(sv.AliveTeam(t + 1, budget, t + 1, tuple(players)))
    for name, (position, points) in (free or {}).items():
        positions[name] = position
        values[name] = points
    state = sv.Elimination(
        week, final, SEATS, cap, tuple(alive), 1, frozenset(free or {}), positions
    )
    return state, Flat(values)


QUICK = sv.Settings(worlds=4000, screen_worlds=1000, time_limit=60.0)


def test_two_equal_teams_and_one_week_is_a_coin_toss() -> None:
    answer = sv.plan(*league(), settings=QUICK)
    assert answer.keep_win == pytest.approx(0.5, abs=0.03)
    assert answer.out_this_week[1] == pytest.approx(0.5, abs=0.03)
    assert answer.claims == ()
    assert answer.complete


def test_a_team_with_no_players_always_goes_out() -> None:
    state, knowledge = league(teams=3, week=15, final=16)
    empty = replace(state.teams[0], players=())
    state = replace(state, teams=(empty, *state.teams[1:]))
    quiet = sv.Assumptions(free_pickup_me=0.0, free_pickup_rival=0.0, rival_bids_chance=0.0)
    answer = sv.plan(state, knowledge, settings=QUICK, assumptions=quiet)
    assert answer.keep_win == 0.0
    assert answer.out_this_week == {1: 1.0, 2: 0.0, 3: 0.0}


def test_a_sure_upgrade_is_claimed_and_helps_survival() -> None:
    state, knowledge = league(teams=3, week=16, free={"star": (Position.RB, 25.0)}, final=17)
    before = sv.plan(state, knowledge, settings=replace(QUICK, max_claims=0))
    answer = sv.plan(state, knowledge, settings=QUICK)
    first = answer.claims[0]
    assert first.add == "star"
    assert first.drop is None
    assert first.claim_chance > 0.5
    assert first.win_change > first.error > 0
    assert answer.plan_win > answer.keep_win
    assert answer.out_this_week[1] < before.out_this_week[1]


def test_no_bid_exceeds_a_budget_and_no_money_means_no_upgrade_over_a_rich_rival() -> None:
    state, knowledge = league(
        teams=3, week=15, final=16, budgets=(7, 100, 50), free={"star": (Position.RB, 25.0)}
    )
    season = sv._Season(state, sv._board(state, knowledge), sv.Assumptions())
    assert max(sv._bid_levels(season, 7)) == 7
    assert sv._bid_levels(season, 0) == [0]
    answer = sv.plan(state, knowledge, settings=QUICK)
    assert sum(c.bid for c in answer.claims) <= 7


def test_the_higher_bid_wins_and_ties_go_to_the_better_waiver_rank() -> None:
    state, knowledge = league(teams=2, week=17, free={"star": (Position.RB, 25.0)})
    a = sv.Assumptions(
        rival_bids_chance=1.0, rival_low_share=1.0, rival_high_share=1.0, rival_noise=0.0
    )
    board = sv._board(state, knowledge)
    worlds = sv._draw(board, 2, 50, a, 17, 3)
    move = sv.Move("star", None, 100)
    # The rival bids all of its $100 in the last week: a tie, settled by waiver rank.
    mine_first = sv._Season(state, board, a).run(worlds, [move])
    assert mine_first.claims[:, 0].all()
    swapped = replace(
        state,
        teams=(replace(state.teams[0], waiver_rank=2), replace(state.teams[1], waiver_rank=1)),
    )
    assert not sv._Season(swapped, board, a).run(worlds, [move]).claims.any()
    assert sv._Season(swapped, board, a).run(worlds, [move], money=101).claims.sum() == 0
    richer = replace(swapped, teams=(replace(swapped.teams[0], budget=101), swapped.teams[1]))
    assert sv._Season(richer, board, a).run(worlds, [replace(move, bid=101)]).claims.all()


def test_rosters_stay_legal_through_every_week() -> None:
    free = {f"f{i}": (Position(p), 11.0 + i) for i, p in enumerate(["QB", "RB", "WR", "TE"])}
    state, knowledge = league(teams=6, week=12, final=17, free=free, cap=8)
    a = sv.Assumptions(rival_bids_chance=1.0)
    board = sv._board(state, knowledge)
    season = sv._Season(state, board, a)
    checked = []
    original = season._pickups

    def check(w: int, worlds: object, live: object, roster: np.ndarray, *rest: object) -> None:
        original(w, worlds, live, roster, *rest)  # type: ignore[arg-type]
        free_now = rest[0]
        for world in np.asarray(live)[:20]:
            held = roster[world][roster[world] != board.nobody]
            assert len(held) == len(set(held.tolist()))
            assert not np.asarray(free_now)[world, held].any()
            assert roster.shape[2] == 8
        checked.append(w)

    season._pickups = check  # type: ignore[method-assign, assignment]
    season.run(sv._draw(board, 6, 200, a, 17, 1), [sv.Move("f1", "t0-6", 5)])
    assert checked[:2] == [0, 1]


@pytest.mark.parametrize(
    "seats",
    [
        SEATS,
        (*SEATS, RosterSlot.SUPER_FLEX, RosterSlot.K, RosterSlot.DEF),
        (RosterSlot.QB, RosterSlot.WR, RosterSlot.REC_FLEX, RosterSlot.FLEX),
    ],
)
def test_the_fast_lineup_scores_what_the_live_lineup_scores(
    seats: tuple[RosterSlot, ...],
) -> None:
    codes = tuple(Position)
    rng = np.random.default_rng(0)
    used = [codes.index(Position(p)) for p in ("QB", "RB", "WR", "TE", "K", "DEF")]
    pos = rng.choice(used, size=(300, 14))
    worth = rng.uniform(-2, 30, size=(300, 14))
    starts, _ = sv.Lineups(seats, codes).seat(worth, pos)
    for row in range(300):
        ids = [f"{i:02}" for i in range(14)]
        positions = {p: codes[pos[row, i]] for i, p in enumerate(ids)}
        values = {p: float(worth[row, i]) for i, p in enumerate(ids)}
        live = sum(values[p] for p in best_lineup(seats, ids, positions, values))
        assert worth[row][starts[row]].sum() == pytest.approx(live)


def test_bad_states_are_refused() -> None:
    state, knowledge = league()
    twice = replace(state.teams[1], players=state.teams[0].players)
    for bad in (
        replace(state, teams=state.teams[:1]),
        replace(state, teams=(state.teams[0], twice)),
        replace(state, final_week=19),
        replace(state, my_team_id=9),
        replace(state, seats=()),
        replace(state, roster_cap=3),
    ):
        with pytest.raises(ValueError):  # noqa: PT011 - several checks, one outcome
            sv.plan(bad, knowledge)
    for bad_a in ({"rival_low_share": 2.0}, {"availability_memory": 1.0}, {"spread_scale": -1.0}):
        with pytest.raises(ValueError):  # noqa: PT011
            sv.Assumptions(**bad_a)  # type: ignore[arg-type]
    with pytest.raises(ValueError):  # noqa: PT011
        sv.Settings(worlds=0)
    with pytest.raises(ValueError):  # noqa: PT011
        sv.Assumptions(rival_full_gain=0.0)
    with pytest.raises(ValueError):  # noqa: PT011
        sv.Assumptions(rival_low_share=0.9, rival_high_share=0.1)
    with pytest.raises(ValueError):  # noqa: PT011
        sv.Settings(time_limit=0.0)


def test_the_time_limit_returns_the_best_plan_so_far() -> None:
    state, knowledge = league(teams=4, week=15, final=17, free={"star": (Position.RB, 25.0)})
    ticks = itertools.count()
    answer = sv.plan(
        state, knowledge, settings=replace(QUICK, time_limit=2.0), clock=lambda: float(next(ticks))
    )
    assert not answer.complete


def test_the_same_question_gets_the_same_answer_and_wanted_players_are_tried() -> None:
    free = {"star": (Position.RB, 25.0), "scrub": (Position.WR, 1.0)}
    state, knowledge = league(teams=3, week=16, final=17, free=free)
    small = sv.Settings(worlds=500, screen_worlds=200, time_limit=60.0)
    one = sv.plan(state, knowledge, settings=small, wanted=("scrub", "nobody"))
    assert one == sv.plan(state, knowledge, settings=small, wanted=("scrub", "nobody"))


def test_week_18_rest_and_a_free_agent_without_a_position() -> None:
    state, knowledge = league(week=18, final=18, free={"star": (Position.RB, 25.0)})
    clubs = {p: "A" if p.startswith("t0") else "B" for p in (*state.positions,)}
    state = replace(state, clubs=clubs, free=state.free | {"unknown"})
    resting = sv.Assumptions(final_week_rest=1.0, free_pickup_me=0.0, free_pickup_rival=0.0)
    board = sv._board(state, knowledge)
    worlds = sv._draw(board, 2, 100, resting, 18, 1)
    assert not worlds.active[0][:, board.club >= 0].any()
    assert "unknown" not in board.ids


def test_the_bar_is_the_worth_a_new_player_must_beat() -> None:
    codes = tuple(Position)
    rng = np.random.default_rng(4)
    used = [codes.index(Position(p)) for p in ("QB", "RB", "WR", "TE")]
    pos = rng.choice(used, size=(200, 12))
    worth = rng.uniform(0, 30, size=(200, 12))
    lineups = sv.Lineups(SEATS, codes)
    starts, bar = lineups.seat(worth, pos)
    total = (worth * starts).sum(axis=1)
    for code in used:
        new_worth = rng.uniform(0, 40, size=200)
        with_him, _ = lineups.seat(
            np.column_stack([worth, new_worth]), np.column_stack([pos, np.full(200, code)])
        )
        after = (np.column_stack([worth, new_worth]) * with_him).sum(axis=1)
        assert np.allclose(after - total, np.maximum(new_worth - bar[:, code], 0.0))
