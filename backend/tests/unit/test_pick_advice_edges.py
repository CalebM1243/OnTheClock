"""The recommended pick where a silent mistake would show an old or a wrong number: what no
test noticed when the code was broken on purpose."""

from __future__ import annotations

from ontheclock.domain.enums import Position
from ontheclock.recommend.auction import advise_auction
from ontheclock.recommend.picks import Candidate, advise
from ontheclock.recommend.team import Role, TeamModel
from tests.unit import test_sessions_planning as planning
from tests.unit.test_recommend_auction import ADP, BASELINES, auction, sold
from tests.unit.test_recommend_picks import BACK, KICKER, LEVELS, LINEUP, MINE
from tests.unit.test_sessions_advice import report_for
from tests.unit.test_sessions_planning import Room

pytestmark = planning.pytestmark
room = planning.room
"""A followed draft with the planner on, as its own fixture there."""


async def test_the_planners_order_shows_the_newest_odds_for_the_board(room: Room) -> None:
    await room.advice()
    await room.planned()
    before = await room.advice()
    assert before.advice.advice.ordered_by == "planner"
    assert before.advice.advice.options[0].stays == 0.5

    room.odds.report = report_for(room.followed, "m1", 0.1)
    after = await room.advice()

    assert after.advice.advice.ordered_by == "planner"
    assert room.service.planning.plans == 1
    assert {option.stays for option in after.advice.advice.options} == {0.1}


def test_the_last_starting_spot_gets_the_money_and_only_for_players_who_fill_it() -> None:
    # The passer's spot is the only one left, with $20 to spend: a bid that stops at $1 loses
    # every passer worth having, and a back fills nothing.
    engine = sold(auction(), ("r1", "m1", 30), ("w1", "m1", 30), ("r2", "m1", 20))
    advice, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
    assert (advice.budget_left, advice.spots_left) == (20, 1)
    bids = {option.player_id: option.bid_up_to for option in advice.options}
    assert bids["sleeper:q1"] == 20
    others = [option for option in advice.options if option.position is not Position.QB]
    assert others
    assert all(option.bid_up_to == 0 for option in others)


def test_a_player_already_on_the_bench_is_not_said_to_move_there() -> None:
    model = TeamModel(LINEUP, LEVELS)
    mine = [*MINE, BACK]  # a starter and his backup; the kicker's spot is open
    (option,) = advise(model, mine, [Candidate(KICKER)], spots=3).options
    assert option.role is Role.STARTER
    assert option.replaces is None
