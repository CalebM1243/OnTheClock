from __future__ import annotations

import numpy as np
import pytest

from ontheclock.domain.enums import DraftType, Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.engine.lineup import fill_lineup
from ontheclock.prediction.adp import AdpEntry, AdpTable
from ontheclock.prediction.state import RECENT_WINDOW, BatchState, DraftSpec, lineup_need
from ontheclock.prediction.universe import (
    OTHER,
    POSITION_GROUPS,
    G,
    Universe,
    group_of,
    universe_size_for,
)
from tests.prediction_helpers import make_spec, make_universe

SUPERFLEX_LINEUP = {
    RosterSlot.QB: 1,
    RosterSlot.RB: 2,
    RosterSlot.WR: 2,
    RosterSlot.TE: 1,
    RosterSlot.WRRB_FLEX: 1,
    RosterSlot.FLEX: 1,
    RosterSlot.SUPER_FLEX: 1,
    RosterSlot.K: 1,
    RosterSlot.DEF: 1,
    RosterSlot.BENCH: 3,
}

# ----------------------------------------------------------------------- universe


def test_groups_cover_offense_and_lump_the_rest() -> None:
    assert [group_of(p) for p in (Position.QB, Position.RB, Position.DEF)] == [0, 1, 5]
    assert group_of(Position.LB) == OTHER
    assert group_of(None) == OTHER
    assert len(POSITION_GROUPS) == G


def test_universe_from_adp_keeps_order_and_truncates() -> None:
    entries = tuple(
        AdpEntry(player_id=f"p{i}", position=Position.WR, adp=i + 1.0, sd=2.0, drafted_share=1)
        for i in range(5)
    )
    universe = Universe.from_adp(AdpTable(key="k", drafts=3, entries=entries), size=3)
    assert universe.player_ids == ("p0", "p1", "p2")
    assert universe.index["p2"] == 2
    assert universe.size == 3


def test_universe_scales_adp_to_the_league_size() -> None:
    universe = make_universe(24, spacing=1.0, sd=6.0)
    assert universe.expected_pick(12)[11] == pytest.approx(12.0)
    assert universe.expected_pick(8)[11] == pytest.approx(8.0)
    assert universe.expected_pick(8)[0] == 1.0  # never before the first pick
    assert universe.spread(8)[0] == pytest.approx(4.0)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"player_ids": ["a", "a"]}, "duplicate"),
        ({"adp": [2.0, 1.0]}, "sorted"),
        ({"adp": [0.0, 1.0]}, "sorted"),
        ({"names": ["only one"]}, "same length"),
        ({"nfl_teams": ["KC"]}, "same length"),
    ],
)
def test_universe_rejects_bad_columns(kwargs: dict[str, list[object]], message: str) -> None:
    columns: dict[str, list[object]] = {
        "player_ids": ["a", "b"],
        "names": ["A", "B"],
        "positions": [Position.QB, None],
        "adp": [1.0, 2.0],
        "sd": [1.0, 1.0],
    }
    with pytest.raises(ValueError, match=message):
        Universe.build(**(columns | kwargs))  # type: ignore[arg-type]


def test_a_universe_knows_teams_only_when_given_them() -> None:
    ids, names, positions = ["a", "b"], ["A", "B"], [Position.QB, None]
    plain = Universe.build(ids, names, positions, [1.0, 2.0], [1.0, 1.0])
    assert (plain.nfl_team(0), plain.nfl_team(1)) == (None, None)
    known = Universe.build(ids, names, positions, [1.0, 2.0], [1.0, 1.0], nfl_teams=["KC", None])
    assert (known.nfl_team(0), known.nfl_team(1)) == ("KC", None)


def test_universe_size_leaves_room_past_the_last_pick() -> None:
    assert universe_size_for(180, 1000) == 310
    assert universe_size_for(180, 200) == 200


# --------------------------------------------------------------------------- spec


def test_spec_computes_snake_and_linear_orders() -> None:
    snake = make_spec(teams=3, rounds=2)
    assert snake.order.tolist() == [0, 1, 2, 2, 1, 0]
    linear = make_spec(teams=3, rounds=2, draft_type=DraftType.LINEAR)
    assert linear.order.tolist() == [0, 1, 2, 0, 1, 2]
    third_round_reversal = make_spec(teams=2, rounds=4, reversal_round=3)
    assert third_round_reversal.order.tolist() == [0, 1, 1, 0, 1, 0, 0, 1]
    assert snake.total_picks == 6


def test_spec_accepts_an_explicit_order_and_validates_it() -> None:
    spec = make_spec(teams=2, rounds=2, order=[1, 1, 0, 0])
    assert spec.order.tolist() == [1, 1, 0, 0]
    with pytest.raises(ValueError, match="valid team"):
        make_spec(teams=2, rounds=2, order=[0, 1, 2, 0])
    with pytest.raises(ValueError, match="valid team"):
        make_spec(teams=2, rounds=2, order=[0, 1])


def test_spec_refuses_auctions() -> None:
    with pytest.raises(ValueError, match="auction"):
        make_spec(draft_type=DraftType.AUCTION)


def test_spec_reads_the_lineup() -> None:
    spec = DraftSpec.build(teams=2, rounds=2, roster_slots=SUPERFLEX_LINEUP)
    assert spec.dedicated.tolist() == [1, 2, 2, 1, 1, 1, 0]
    assert spec.bench == 3
    assert spec.superflex
    assert [int(mask.sum()) for _, mask in spec.flex] == [2, 3, 4]  # narrowest first
    assert not make_spec().superflex
    two_qb = DraftSpec.build(teams=2, rounds=2, roster_slots={RosterSlot.QB: 2})
    assert two_qb.superflex
    idp = DraftSpec.build(teams=2, rounds=2, roster_slots={RosterSlot.LB: 2, RosterSlot.DB: 1})
    assert idp.dedicated[OTHER] == 3


# -------------------------------------------------------------------- lineup need


def test_lineup_need_matches_the_engine_for_nested_lineups() -> None:
    """The vectorized need (from counts) agrees with the engine's player-by-player fill."""
    spec = DraftSpec.build(teams=2, rounds=2, roster_slots=SUPERFLEX_LINEUP)
    requirements = RosterRequirements(slots=SUPERFLEX_LINEUP)
    positions = [Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF]
    rng = np.random.default_rng(0)
    for _ in range(300):
        counts = rng.integers(0, 5, size=len(positions))
        roster = [p for p, n in zip(positions, counts, strict=True) for _ in range(n)]
        rng.shuffle(roster)
        fill = fill_lineup(requirements, roster)
        need = lineup_need(spec, np.array([*counts, 0]))
        for g, position in enumerate(positions):
            dedicated = fill.open_dedicated_slots_for(position)
            assert need.open_dedicated[g] == dedicated
            assert need.open_flex[g] == fill.open_starting_slots_for(position) - dedicated
        assert need.open_bench == fill.open_slots.get(RosterSlot.BENCH, 0)


def test_lineup_need_is_vectorized_over_runs() -> None:
    spec = make_spec()
    counts = np.zeros((3, G), dtype=np.int64)
    counts[1, 1] = 3  # 3 RBs: both RB slots and the flex are full
    counts[2, 1] = 9  # ... and the bench too
    need = lineup_need(spec, counts)
    assert need.open_dedicated[:, 1].tolist() == [2, 0, 0]
    assert need.open_flex[:, 2].tolist() == [1, 0, 0]  # the flex a WR could have used
    assert need.open_bench.tolist() == [6, 6, 0]


# -------------------------------------------------------------------------- state


def test_apply_tracks_rosters_streaks_and_recent_picks() -> None:
    state = BatchState(make_spec(teams=2, rounds=4), universe_size=10)
    state.apply(0, 3, 1)
    state.apply(1, 0, 2)
    state.apply(1, -1, 1)  # a player outside the universe still fills the roster
    state.apply(0, 5, 1)
    assert state.picks_made == 4
    assert state.available[0].tolist() == [False, True, True, False, True, False] + [True] * 4
    assert state.counts[0, 0, 1] == 2
    assert state.counts[0, 1, :3].tolist() == [0, 1, 1]
    assert state.run_length[0].tolist() == [2, 1]
    assert state.last_group[0].tolist() == [1, 1]
    assert state.own_picks[0].tolist() == [2, 2]
    assert state.last_pick_of_group[0, 1, :3].tolist() == [-1, 1, 0]
    assert state.recent[0, :4].tolist() == [1, 2, 1, 1]
    assert state.ranks()[0, :5].tolist() == [0, 1, 2, 2, 3]


def test_recent_picks_wrap_around() -> None:
    state = BatchState(make_spec(teams=2, rounds=20), universe_size=40)
    for i in range(RECENT_WINDOW + 3):
        state.apply(i % 2, i, i % 3)
    expected = [(i % 3) for i in range(3, RECENT_WINDOW + 3)]
    assert sorted(state.recent[0].tolist()) == sorted(expected)


def test_copy_is_independent_and_can_broadcast() -> None:
    state = BatchState(make_spec(), universe_size=6)
    state.apply(0, 2, 1)
    clone = state.copy()
    clone.apply(1, 3, 2)
    assert state.picks_made == 1
    assert state.available[0, 3]
    many = state.copy(runs=4)
    assert many.runs == 4
    assert many.available.shape == (4, 6)
    many.apply(1, np.array([0, 1, 3, 4]), np.array([2, 2, 0, 0]))
    assert many.available[:, 0].tolist() == [False, True, True, True]
    assert state.available[0, 0]
    with pytest.raises(ValueError, match="single-run"):
        many.copy(runs=2)
    with pytest.raises(ValueError, match="runs"):
        BatchState(make_spec(), universe_size=6, runs=0)


def test_a_new_state_has_no_last_position_and_no_recent_picks() -> None:
    state = BatchState(make_spec(teams=2, rounds=4), universe_size=6)
    assert (state.last_group == -1).all()  # group 0 is a real position, never the start
    assert (state.recent == -1).all()
    state.apply(0, 0, 0)
    assert state.run_length[0].tolist() == [1, 0]  # a first pick starts a streak of one


def test_a_kept_player_leaves_the_pool_and_counts_on_the_roster_only() -> None:
    state = BatchState(make_spec(teams=2, rounds=4), universe_size=5, runs=2)
    state.seed_roster(0, 0, 1)
    state.seed_roster(1, 3, 2)
    assert state.available.tolist() == [[False, True, True, False, True]] * 2
    assert state.counts[:, 0, 1].tolist() == [1, 1]
    assert state.kept[:, 1, 2].tolist() == [1, 1]
    state.seed_roster(1, -1, 2)  # kept, but not a player the universe holds
    assert state.available.tolist() == [[False, True, True, False, True]] * 2
    assert state.kept[:, 1, 2].tolist() == [2, 2]
    assert state.picks_made == 0
    assert (state.own_picks == 0).all()
    assert (state.last_group == -1).all()


def test_ranks_follow_a_given_order_of_the_players() -> None:
    state = BatchState(make_spec(teams=2, rounds=4), universe_size=5)
    order = np.array([4, 2, 0, 1, 3])  # best first
    assert state.ranks(order=order)[0].tolist() == [3, 4, 2, 5, 1]
    state.apply(0, 2, 0)
    assert state.ranks(order=order)[0, [4, 0, 1, 3]].tolist() == [1, 2, 3, 4]


def test_every_defensive_slot_is_a_spot_for_the_other_group() -> None:
    spec = DraftSpec.build(
        teams=2, rounds=2, roster_slots={RosterSlot.DL: 2, RosterSlot.QB: 1, RosterSlot.K: 0}
    )
    assert spec.dedicated[OTHER] == 2
    assert int(spec.dedicated.sum()) == 3
