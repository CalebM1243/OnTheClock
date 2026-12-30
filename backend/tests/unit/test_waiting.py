"""What waiting costs at each position (#3231): the table's two columns."""

from __future__ import annotations

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.recommend.live import advise_draft
from ontheclock.recommend.waiting import PositionWait, position_waits
from tests.unit.test_recommend_live import (
    BASELINES,
    POINTS,
    context_for,
    drafted,
    report_for,
)

QB, RB, WR = Position.QB, Position.RB, Position.WR


def test_certain_impossible_and_equal_chances() -> None:
    players = [
        (QB, 300.0, 1.0, 1.0),  # sure to stay: waiting costs nothing
        (QB, 250.0, 1.0, 1.0),
        (RB, 200.0, 1.0, 0.0),  # sure to go: the next one is what is left
        (RB, 150.0, 1.0, 1.0),
        (WR, 190.0, 1.0, 0.5),  # half and half
        (WR, 170.0, 1.0, 0.5),
        (None, 500.0, 1.0, 1.0),
        (Position.K, 100.0, 1.0, 1.0),  # not asked for
    ]
    rows = {p: (now, later) for p, now, later in position_waits(players, {QB, RB, WR})}
    assert rows == {QB: (300.0, 300.0), RB: (200.0, 150.0), WR: (190.0, 0.5 * 190 + 0.25 * 170)}


def table(waits: tuple[PositionWait, ...] | None) -> dict[Position, tuple[float, float]]:
    assert waits is not None
    return {row.position: (row.now, row.later) for row in waits}


def test_on_the_clock_the_first_column_is_who_is_there_now() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1")
    odds = {"q2": (0.3, 1.0), "r2": (0.3, 0.0), "w2": (0.3, 0.0)}
    result = advise_draft(engine, "m1", BASELINES, report=report_for(engine, "m1", odds))
    assert table(result.waiting) == {QB: (280.0, 280.0), RB: (180.0, 150.0), WR: (170.0, 140.0)}
    full = {row.position: (row.have, row.spots, row.full) for row in result.waiting or ()}
    assert full == {QB: (0, 1, False), RB: (1, 1, True), WR: (0, 1, False)}


def test_while_others_pick_the_columns_are_the_next_turn_and_the_one_after() -> None:
    engine = drafted(context_for())
    odds = {pid: (1.0, 1.0) for pid in POINTS} | {"q1": (0.0, 0.0), "r1": (1.0, 0.0)}
    result = advise_draft(engine, "m2", BASELINES, report=report_for(engine, "m2", odds))
    assert table(result.waiting) == {QB: (280.0, 280.0), RB: (200.0, 180.0), WR: (190.0, 190.0)}


def test_back_to_back_picks_wait_until_after_the_pair() -> None:
    engine = drafted(context_for(), "r1")
    odds = {pid: (1.0, 1.0) for pid in POINTS if pid != "r1"}
    report = report_for(engine, "m2", odds, {pid: 1.0 for pid in odds} | {"w1": 0.0})
    paired = report.model_copy(
        update={
            "following_pick_no": 3,
            "picks_before_following": 0,
            "after_pick_no": 6,
            "picks_before_after": 2,
        }
    )
    result = advise_draft(engine, "m2", BASELINES, report=paired)
    assert table(result.waiting)[WR] == (190.0, 170.0)


def test_two_quarterbacks_keep_the_position_open() -> None:
    lineup = [RosterSlot.QB, RosterSlot.SUPER_FLEX, RosterSlot.RB, RosterSlot.BENCH]
    context = context_for().model_copy()
    context = context.model_copy(
        update={"roster": context.roster.from_slot_list(lineup)},
    )
    engine = drafted(context, "q1")
    result = advise_draft(
        engine, "m1", BASELINES, report=report_for(engine, "m1", {"q2": (1.0, 0.0)})
    )
    rows = {row.position: row for row in result.waiting or ()}
    # A second passer can start in the super flex, so one is not the end of it.
    assert (rows[QB].have, rows[QB].spots, rows[QB].full) == (1, 1, False)
    assert Position.WR in rows


def test_no_predictions_and_the_last_turn_give_no_table() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1")
    assert advise_draft(engine, "m1", BASELINES).waiting is None
    last = drafted(context_for(), "r1", "q1", "w1", "q2", "r2", "w2", "q3")
    report = report_for(last, "m1", {"w3": (1.0, None)})
    assert advise_draft(last, "m1", BASELINES, report=report).waiting is None
