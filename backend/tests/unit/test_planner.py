"""The whole-draft planner's ranking: the same answers as the code that was tested
(``fixtures/planner/boards.npz``), and the rules a roster must keep."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.recommend import planner

BOARDS = np.load(Path(__file__).parents[1] / "fixtures" / "planner" / "boards.npz")
CASES = sorted({int(name.split("_")[0]) for name in BOARDS.files})
QB, RB, WR, TE, K, DEF = range(6)
ONE_QB = (1, 2, 2, 4, 4, 8, 16, 32, 14)

pytestmark = pytest.mark.timeout(120)  # the first one may compile


def saved(case: int) -> tuple[planner.PlanInputs, np.ndarray, np.ndarray, np.ndarray, int]:
    """Inputs, the room, and the expected options and scores of one saved board."""

    def get(name: str) -> np.ndarray:
        return np.asarray(BOARDS[f"{case}_{name}"])

    taken = get("taken").astype(np.int64)
    taken[taken == 0] = planner.NEVER  # saved as 0, to stay small
    inputs = planner.PlanInputs(
        board_ids=tuple(f"sleeper:{n}" for n in range(len(get("board_pos")))),
        board_pos=get("board_pos").astype(np.int64),
        board_pts=get("board_pts"),
        own_pos=get("own_pos").astype(np.int64),
        own_pts=get("own_pts"),
        picks=get("picks").astype(np.int64),
        slots=tuple(int(x) for x in get("slots")),
        room=get("room").astype(np.int64),
        waiver=get("waiver"),
    )
    return inputs, taken, get("options"), get("scores"), int(get("seed"))


def test_there_are_enough_saved_boards() -> None:
    assert len(CASES) >= 20


@pytest.mark.parametrize("case", CASES)
def test_a_saved_board_is_ranked_as_the_tested_code_ranked_it(case: int) -> None:
    inputs, taken, options, scores, seed = saved(case)
    got = planner.rank(inputs, taken, np.random.default_rng(seed))
    np.testing.assert_array_equal(got.options, options)
    np.testing.assert_allclose(got.scores, scores, rtol=0, atol=1e-9)
    assert got.options[np.argmax(got.scores)] == options[np.argmax(scores)]


@pytest.mark.parametrize("case", CASES[::3])
def test_whom_we_took_is_kept_for_every_option_played_on_all_runs(case: int) -> None:
    inputs, taken, _, _, seed = saved(case)
    got = planner.rank(inputs, taken, np.random.default_rng(seed))
    runs, turns = len(taken), len(inputs.picks)
    in_the_end = {int(o) for o, s in zip(got.options, got.scores, strict=True) if s > -1e8}
    assert in_the_end <= set(got.paths) <= set(got.options.tolist())
    for option, path in got.paths.items():
        assert path.shape == (runs, turns)
        assert (path[:, 0] == option).all()
        for run in path:
            chosen = run[run >= 0]
            assert len(set(chosen.tolist())) == len(chosen)  # nobody twice
        for k, turn in enumerate(planner.next_turns(inputs, got, option), 1):
            assert turn.pick_no == inputs.picks[k]
            counts = np.bincount(inputs.board_pos[path[path[:, k] >= 0, k]], minlength=6)
            assert turn.runs == runs
            assert turn.times == counts.max()
            assert counts[planner.POSITIONS.index(turn.position)] == turn.times
            assert 1 <= len(turn.players) <= 2
            assert sum(times for _, times in turn.players) <= turn.times
            for who, times in turn.players:
                assert (path[:, k] == who).sum() == times
                assert planner.POSITIONS[inputs.board_pos[who]] is turn.position


def one_way(picks: list[int]) -> tuple[planner.PlanInputs, np.ndarray]:
    """One running back and one receiver to start, and the others take nobody until after
    our last pick: with the back taken, the best receiver is next in every run."""
    inputs = planner.PlanInputs(
        board_ids=("sleeper:rb1", "sleeper:wr1", "sleeper:rb2", "sleeper:wr2"),
        board_pos=np.array([RB, WR, RB, WR], np.int64),
        board_pts=np.array([300.0, 290.0, 60.0, 50.0]),
        own_pos=np.zeros(0, np.int64),
        own_pts=np.zeros(0),
        picks=np.array(picks, np.int64),
        slots=(2, 4),
        room=np.full(6, 99, np.int64),
        waiver=np.zeros(6),
    )
    return inputs, np.full((100, 4), 30, np.int64)


@pytest.mark.parametrize("picks", [[1, 24], [12, 13], [5, 20]])  # the first and last spots too
def test_a_next_pick_that_is_certain_is_said_of_all_runs(picks: list[int]) -> None:
    inputs, taken = one_way(picks)
    got = planner.rank(inputs, taken, np.random.default_rng(1))
    (turn,) = planner.next_turns(inputs, got, 0)
    assert (turn.pick_no, turn.position, turn.runs, turn.times) == (picks[1], Position.WR, 100, 100)
    assert turn.players == ((1, 100),)
    (other,) = planner.next_turns(inputs, got, 1)
    assert other.players == ((0, 100),)


def test_the_last_pick_leads_nowhere_and_an_option_dropped_early_says_nothing() -> None:
    inputs, taken = one_way([5])
    got = planner.rank(inputs, taken, np.random.default_rng(1))
    assert planner.next_turns(inputs, got, 0) == ()
    inputs, taken, *_ = saved(0)
    got = planner.rank(inputs, taken, np.random.default_rng(0))
    dropped = [int(o) for o in got.options if int(o) not in got.paths]
    assert dropped  # the ones played on the first runs only
    assert planner.next_turns(inputs, got, dropped[0]) == ()


def test_a_stop_ends_the_ranking_between_options() -> None:
    inputs, taken, *_ = saved(8)
    asked: list[int] = []

    def stop() -> bool:
        asked.append(1)
        return len(asked) > 3

    with pytest.raises(planner.PlanStopped):
        planner.rank(inputs, taken, np.random.default_rng(0), stop=stop)
    assert len(asked) == 4  # not one option more


def test_a_room_that_does_not_match_the_board_is_refused() -> None:
    inputs, taken, *_ = saved(0)
    with pytest.raises(ValueError, match="board"):
        planner.rank(inputs, taken[:, :-1], np.random.default_rng(0))


def test_more_places_than_a_drawn_week_holds_are_refused() -> None:
    inputs, taken, *_ = saved(0)
    too_many = replace(inputs, picks=np.arange(1, 200))
    with pytest.raises(ValueError, match="roster"):
        planner.rank(too_many, taken, np.random.default_rng(0))


# ------------------------------------------------------------ rules of a whole draft


def draft_board(teams: int = 12) -> tuple[np.ndarray, np.ndarray]:
    """Positions and points of a whole draft class, best first."""
    sizes = (40, 70, 70, 35, 20, 20)
    top = (380.0, 330.0, 320.0, 250.0, 150.0, 140.0)
    drop = (6.0, 4.5, 3.2, 5.0, 2.5, 3.0)
    floor = (60.0, 20.0, 30.0, 20.0, 90.0, 60.0)
    pos = np.concatenate([np.full(n, p) for p, n in enumerate(sizes)])
    pts = np.concatenate(
        [np.maximum(top[p] - drop[p] * np.arange(n), floor[p]) for p, n in enumerate(sizes)]
    )
    order = np.argsort(-pts, kind="stable")
    return pos[order], pts[order]


def play_draft(
    slots: tuple[int, ...],
    *,
    teams: int = 12,
    rounds: int = 15,
    limits: tuple[int, ...] | None = None,
    runs: int = 40,
) -> list[int]:
    """Our roster's positions after a draft in which every pick is the planner's and the
    others take by value over replacement."""
    pos, pts = draft_board()
    replacement = np.array([230.0, 120.0, 130.0, 100.0, 135.0, 120.0])
    value = -(pts - replacement[pos]) + np.where(pos >= K, 90.0, 0.0)
    order = [
        (n % teams if (n // teams) % 2 == 0 else teams - 1 - n % teams)
        for n in range(teams * rounds)
    ]
    seat = 4
    mine = [n + 1 for n, team in enumerate(order) if team == seat]
    gone: set[int] = set()
    own: list[int] = []
    rng = np.random.default_rng(3)
    made = 0
    for turn, pick in enumerate(mine):
        for n in np.argsort(value, kind="stable"):
            if made >= pick - 1:
                break
            if int(n) not in gone:
                gone.add(int(n))
                made += 1
        left = np.array([n for n in range(len(pos)) if n not in gone])
        others = [n + 1 for n, team in enumerate(order) if team != seat and n + 1 > pick]
        taken = np.full((runs, len(left)), planner.NEVER, np.int64)
        for run in range(runs):
            chosen = np.argsort(value[left] + rng.normal(0, 10, len(left)))[: len(others)]
            taken[run, chosen] = others[: len(chosen)]
        have = np.bincount(pos[own], minlength=6)
        room = np.full(6, 99) if limits is None else np.maximum(np.array(limits) - have, 0)
        roster = sorted(own, key=lambda n: -pts[n])
        inputs = planner.PlanInputs(
            board_ids=tuple(str(n) for n in left),
            board_pos=pos[left],
            board_pts=pts[left],
            own_pos=pos[roster].astype(np.int64),
            own_pts=pts[roster],
            picks=np.array(mine[turn:], np.int64),
            slots=slots,
            room=room.astype(np.int64),
            waiver=replacement - 20,
        )
        ranking = planner.rank(inputs, taken, rng)
        best = int(left[ranking.options[int(np.argmax(ranking.scores))]])
        assert best not in gone  # never a player already taken
        gone.add(best)
        own.append(best)
        made += 1
    return [int(pos[n]) for n in own]


def test_no_second_kicker_or_defense_and_every_starting_slot_is_filled() -> None:
    roster = play_draft(ONE_QB)
    counts = np.bincount(roster, minlength=6)
    assert counts[K] == 1
    assert counts[DEF] == 1
    assert counts[QB] >= 1
    assert counts[TE] >= 1
    assert counts[RB] >= 2
    assert counts[WR] >= 2


def test_eight_flex_slots_and_no_rb_or_wr_slots_do_not_fill_the_bench_with_quarterbacks() -> None:
    roster = play_draft((1, 8, *([14] * 8), 16, 32))
    assert np.bincount(roster, minlength=6)[QB] <= 3


def test_position_limits_are_kept() -> None:
    limits = (1, 5, 5, 2, 1, 1)
    roster = play_draft(ONE_QB, limits=limits)
    assert all(np.bincount(roster, minlength=6) <= limits)


# ------------------------------------------------------------------------- inputs


def test_inputs_keep_the_best_of_each_position_points_falling() -> None:
    roster = RosterRequirements(slots={RosterSlot.QB: 1, RosterSlot.FLEX: 2, RosterSlot.BENCH: 3})
    available = [(f"sleeper:{n}", Position.WR, 100.0 + n) for n in range(80)]
    others: list[tuple[str, Position | None, float]] = [
        ("sleeper:q", Position.QB, 300.0),
        ("sleeper:x", None, 500.0),
    ]
    inputs = planner.make_inputs(
        roster=roster,
        available=[*available, *others],
        mine=[(Position.RB, 90.0), (None, 1.0), (Position.TE, 120.0)],
        picks=[3, 8],
        room={Position.QB: 1},
        waiver={Position.WR: 40.0},
    )
    assert inputs.board_ids[0] == "sleeper:q"
    assert len(inputs.board_ids) == 1 + planner.POOL_PER_POSITION
    assert list(inputs.board_pts) == sorted(inputs.board_pts, reverse=True)
    assert list(inputs.own_pos) == [TE, RB]
    assert inputs.slots == (1, 14, 14)  # one QB, two flex
    assert list(inputs.room) == [1, 99, 99, 99, 99, 99]
    assert inputs.waiver[WR] == 40.0


def test_the_simulated_room_is_put_in_the_boards_order() -> None:
    inputs = planner.make_inputs(
        roster=RosterRequirements(slots={RosterSlot.QB: 1}),
        available=[
            ("sleeper:b", Position.QB, 2.0),
            ("sleeper:a", Position.QB, 1.0),
            ("sleeper:new", Position.QB, 0.5),
        ],
        mine=[],
        picks=[1],
        room={},
        waiver={},
    )
    taken = np.array([[5, 7]])
    got = planner.taken_on_board(inputs, ("a", "b"), taken)
    assert got.tolist() == [[7, 5, planner.NEVER]]
