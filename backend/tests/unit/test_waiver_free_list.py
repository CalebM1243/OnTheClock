"""The free players to browse, worked out on made-up teams: the page's own numbers, in
the order of what each adds to the team."""

from __future__ import annotations

from dataclasses import replace

import pytest

from ontheclock.domain.enums import Position
from ontheclock.waivers.free_list import EACH, MAX_LIMIT, _Pricer, free_players
from ontheclock.waivers.swap import Context, swap
from tests.unit.test_waiver_swap import _context, _locked_bench

ROSTER = ["q1", "q2", "r1", "r2", "r3", "w1", "w2"]
POINTS = {"q1": 20.0, "q2": 1.0, "r1": 15.0, "r2": 14.0, "r3": 2.0, "w1": 12.0, "w2": 11.0,
          "rbest": 16.0, "rnext": 9.0, "rlow": 1.0, "wfree": 13.0, "qfree": 18.0,
          "tfree": 6.0, "rrival": 30.0}  # fmt: skip
FREE = ["rbest", "rnext", "rlow", "wfree", "qfree", "tfree"]


def _league(position_limits: dict[Position, int] | None = None) -> Context:
    return _context(
        ROSTER,
        FREE,
        {"rrival": "The Rivals"},
        points=POINTS,
        position_limits=position_limits or {},
    )


def _ids(ctx: Context, position: Position | None = None, limit: int = 25) -> list[str]:
    return [row.player.player_id for row in free_players(ctx, position, limit).players]


def test_only_players_nobody_has_are_listed() -> None:
    listed = set(_ids(_league()))
    assert listed == set(FREE)
    assert not listed & {*ROSTER, "rrival"}


def test_a_position_lists_only_its_own_players() -> None:
    answer = free_players(_league(), Position.RB)
    assert {row.player.position for row in answer.players} == {Position.RB}
    assert answer.position is Position.RB
    assert len(answer.players) == 3


def _same_as_swap(ctx: Context) -> int:
    """Every row says what the swap answer says for that player; how many could be added."""
    allowed = 0
    for row in free_players(ctx).players:
        asked = swap(ctx, row.player)
        if not asked.allowed:
            assert (row.gain, row.drop, row.to_ir) == (None, None, None), row.player.name
            continue
        allowed += 1
        assert row.gain == pytest.approx(asked.gain), row.player.name
        assert row.drop == asked.drop
        assert row.to_ir == asked.to_ir
        assert row.clears_floor is asked.clears_floor
    return allowed


def test_the_shared_pricing_is_the_helpers_own_for_every_free_player() -> None:
    for ctx in (_league(), _context(ROSTER[:-1], FREE, points=POINTS), _locked_bench()):
        helper = ctx.helper
        assert helper is not None
        pricer = _Pricer(helper)
        for pid in sorted(ctx.view.free):
            view = pricer.view_for(ctx, pid)
            assert pricer.add_value(view, pid) == helper.add_value(view, pid), pid


def test_each_gain_is_the_swap_answers_own() -> None:
    assert _same_as_swap(_league()) == len(FREE)


def test_the_same_with_an_open_spot() -> None:
    assert _same_as_swap(_context(ROSTER[:-1], FREE, points=POINTS)) == len(FREE)


def test_the_same_when_a_position_is_at_its_limit() -> None:
    ctx = _league(position_limits={Position.RB: 3, Position.QB: 2})
    assert 0 < _same_as_swap(ctx) <= len(FREE)


def test_the_same_when_the_pages_drop_is_a_player_worth_keeping() -> None:
    ctx = _league()
    kept = {row.drop.player_id for row in free_players(ctx).players if row.drop is not None}
    assert kept
    assert _same_as_swap(replace(ctx, keep=frozenset(kept))) < len(FREE)


def test_the_same_when_an_open_ir_slot_makes_the_room() -> None:
    ctx = _context(
        ROSTER,
        FREE,
        points={**POINTS, "r3": 0.0},
        injuries={"r3": "IR"},
        stash=["r3"],
        open_ir=1,
    )
    assert _same_as_swap(ctx) == len(FREE)
    row = free_players(ctx, Position.RB).players[0]
    assert row.drop is None
    assert row.to_ir is not None
    assert row.to_ir.player_id == "r3"


def test_the_same_when_a_claim_may_drop_a_locked_bench_player() -> None:
    ctx = _locked_bench()
    assert _same_as_swap(ctx) == 2
    rows = {row.player.player_id: row for row in free_players(ctx).players}
    assert rows["rfree"].drop is not None
    assert rows["rfree"].drop.player_id == "r3"  # the claim runs after his game
    assert rows["wfree"].drop is not None
    assert rows["wfree"].drop.player_id != "r3"  # an add made now can't take that spot


def test_the_same_when_nobody_may_be_dropped() -> None:
    ctx = _league()
    stuck = replace(ctx, view=replace(ctx.view, frozen=frozenset(ROSTER)))
    assert _same_as_swap(stuck) == 0
    assert free_players(stuck).players[0].player.player_id == "qfree"


def test_who_helps_the_team_most_stands_first_then_points_decide() -> None:
    ctx = _league()
    rows = free_players(ctx, Position.RB).players
    gains = [row.gain or 0.0 for row in rows]
    assert rows[0].player.player_id == "rbest"
    assert gains[0] > 0
    assert gains == sorted(gains, reverse=True)
    # Neither of the last two beats anyone who starts: the one expected to score more is first.
    assert [row.player.player_id for row in rows[1:]] == ["rnext", "rlow"]


def test_points_are_the_pages_outlook_for_this_week_and_the_weeks_counted() -> None:
    ctx = _league()
    answer = free_players(ctx, Position.WR)
    row = answer.players[0]
    view = ctx.view
    assert answer.week == view.week == 11
    assert answer.weeks == 4
    assert row.this_week == pytest.approx(view.knowledge.outlook("wfree", 11, 11))
    assert row.ahead == pytest.approx(
        sum(view.knowledge.outlook("wfree", week, 11) for week in view.remaining[:4])
    )


def test_the_limit_keeps_those_expected_to_score_most() -> None:
    assert _ids(_league(), Position.RB, limit=2) == ["rbest", "rnext"]
    assert _ids(_league(), Position.RB, limit=0) == ["rbest"]


def test_no_list_is_longer_than_the_most() -> None:
    many = [f"w{n}x" for n in range(MAX_LIMIT + 10)]
    ctx = _context(ROSTER, many, points=POINTS)
    assert len(free_players(ctx, Position.WR, limit=500).players) == MAX_LIMIT


def test_without_a_position_each_one_gives_its_best_few() -> None:
    many = [f"w{n}x" for n in range(EACH + 4)]
    points = {**POINTS, **{pid: float(n) for n, pid in enumerate(many)}}
    ctx = _context(ROSTER, [*FREE, *many], points=points)
    rows = free_players(ctx).players
    receivers = [row.player.player_id for row in rows if row.player.position is Position.WR]
    assert len(receivers) == EACH
    assert "wfree" in receivers  # 13 points: more than any of the others
    assert "w0x" not in receivers
    assert {row.player.position for row in rows} == {
        Position.QB,
        Position.RB,
        Position.WR,
        Position.TE,
    }


def test_without_a_position_those_who_do_not_help_stand_position_after_position() -> None:
    ctx = replace(_league(), out="Your team has been knocked out.")
    places = [row.player.position for row in free_players(ctx).players]
    assert places == [
        Position.QB,
        Position.RB,
        Position.RB,
        Position.RB,
        Position.WR,
        Position.TE,
    ]


def test_the_positions_with_someone_free_are_named_in_tab_order() -> None:
    answer = free_players(_league(), Position.TE)
    assert answer.positions == (Position.QB, Position.RB, Position.WR, Position.TE)
    assert free_players(_context(ROSTER, ["tfree"], points=POINTS)).positions == (Position.TE,)


def test_a_position_the_lineup_cannot_start_is_not_listed() -> None:
    lineup = ["RB", "RB", "WR", "FLEX", "BN", "BN", "BN"]
    ctx = _context(ROSTER, FREE, {}, points=POINTS, lineup=lineup)
    answer = free_players(ctx)
    assert answer.positions == (Position.RB, Position.WR, Position.TE)
    assert "qfree" not in _ids(ctx)
    assert _ids(ctx, Position.QB) == []


def test_a_position_with_nobody_free_is_an_empty_list() -> None:
    answer = free_players(_context(ROSTER, ["tfree"], points=POINTS), Position.RB)
    assert answer.players == ()


def test_a_player_without_a_position_is_left_out() -> None:
    assert "xfree" not in _ids(_context(ROSTER, ["xfree", "tfree"], points=POINTS))


def test_with_an_open_spot_nobody_is_dropped() -> None:
    ctx = _context(ROSTER[:-1], FREE, points=POINTS)
    row = free_players(ctx, Position.RB).players[0]
    assert row.drop is None
    assert row.to_ir is None
    assert row.gain is not None
    assert row.gain > 0


def test_a_team_that_is_out_sees_the_players_without_gains() -> None:
    ctx = replace(_league(), out="Your team has been knocked out.")
    rows = free_players(ctx).players
    assert {row.player.player_id for row in rows} == set(FREE)
    assert all(row.gain is None and row.drop is None for row in rows)
    assert rows[0].player.player_id == "qfree"


def test_a_move_the_league_does_not_allow_shows_no_gain() -> None:
    ctx = _league(position_limits={Position.RB: 3})
    rows = {row.player.player_id: row for row in free_players(ctx).players}
    # Three running backs already: the page's drop for a fourth would have to be one of them.
    for pid in ("rbest", "rnext", "rlow"):
        asked = swap(ctx, ctx.players[pid])
        assert (rows[pid].gain is None) is (not asked.allowed)


def test_the_order_is_the_same_on_every_read() -> None:
    assert _ids(_league()) == _ids(_league())


def test_your_players_are_priced_as_the_free_ones_are() -> None:
    before = free_players(_league())
    mine = {row.player.player_id: row for row in before.mine}
    assert set(mine) == set(ROSTER)
    # The same man, dropped: the free list says the number the roster said.
    freed = _context([p for p in ROSTER if p != "r3"], [*FREE, "r3"], points=POINTS)
    listed = {row.player.player_id: row for row in free_players(freed, Position.RB).players}
    assert listed["r3"].ahead == mine["r3"].ahead
    assert listed["r3"].this_week == mine["r3"].this_week


def test_the_best_free_player_of_each_of_your_positions_is_given() -> None:
    answer = free_players(_league())
    assert [row.player.player_id for row in answer.best] == ["qfree", "rbest", "wfree"]


def test_one_position_gives_no_roster() -> None:
    answer = free_players(_league(), Position.RB)
    assert (answer.mine, answer.best) == ((), ())


def test_a_player_in_an_ir_slot_is_marked() -> None:
    ctx = _context(ROSTER, FREE, points=POINTS, injuries={"r9": "IR"}, reserve=["r9"])
    marked = [row.player.player_id for row in free_players(ctx).mine if row.reserve]
    assert marked == ["r9"]
