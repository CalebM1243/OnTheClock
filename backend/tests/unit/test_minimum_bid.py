"""Bids are never under the league's own minimum (Sleeper's ``waiver_bid_min``)."""

from __future__ import annotations

import pytest

from ontheclock.domain.enums import Position
from ontheclock.waivers.addable import Add
from ontheclock.waivers.live import LiveAdvice, LivePlayer, advise
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waiver_stream import WEEK, Lines, _with_defenses
from tests.unit.test_api_waivers import ROUTE, _api, _league_with, league  # noqa: F401


def test_a_defense_swap_bids_the_minimum(league: FakeSleeperAPI) -> None:  # noqa: F811
    _league_with(league, settings={"waiver_type": 2, "waiver_budget": 100, "waiver_bid_min": 1})
    _with_defenses(league, ["KC"])
    with _api() as api:
        api.app.state.game_lines = Lines(WEEK)  # type: ignore[attr-defined]
        [swap] = api.get(ROUTE, params={"user": "me_user"}).json()["streams"]
    assert swap["bid"] == 1


def test_a_move_bids_at_least_the_minimum(league: FakeSleeperAPI) -> None:  # noqa: F811
    _league_with(league, settings={"waiver_type": 2, "waiver_budget": 100, "waiver_bid_min": 25})
    with _api() as api:
        moves = api.get(ROUTE, params={"user": "me_user"}).json()["moves"]
    assert moves
    assert all(m["bid"] >= 25 for m in moves)


def _advice(budget: int, min_bid: int, addable: dict[str, Add]) -> LiveAdvice:
    mine = {"q1": Position.QB, "r1": Position.RB, "r2": Position.RB, "w1": Position.WR}
    players = {p: LivePlayer(p, p, pos, "KC", None, 5.0, 5.0) for p, pos in mine.items()}
    for pid, position in (("fa1", Position.RB), ("fa2", Position.WR)):
        players[pid] = LivePlayer(pid, pid, position, "KC", None, 30.0, 30.0)
    return advise(
        week=10, roster_positions=["QB", "RB", "RB", "WR", "FLEX"], roster=list(mine),
        rostered=frozenset(mine), players=players, budget_left=budget, projections_at=None,
        addable=addable, min_bid=min_bid,
    )  # fmt: skip


def test_no_claim_when_less_than_the_minimum_is_left() -> None:
    advice = _advice(3, 5, {"fa1": Add.CLAIM, "fa2": Add.CLAIM})
    assert advice.moves == ()


def test_a_player_who_can_be_added_now_needs_no_money() -> None:
    advice = _advice(3, 5, {"fa1": Add.NOW, "fa2": Add.CLAIM})
    assert [m.add.player_id for m in advice.moves] == ["fa1"]


@pytest.mark.parametrize("budget", [0, 4, 5, 9, 10, 11, 100])
@pytest.mark.parametrize("min_bid", [1, 5])
def test_bids_shown_together_never_pass_the_money_left(budget: int, min_bid: int) -> None:
    bids = [m.bid for m in _advice(budget, min_bid, {}).moves]
    assert all(bid is not None and bid >= min_bid for bid in bids)
    assert sum(bid or 0 for bid in bids) <= budget


def test_without_a_minimum_the_moves_are_as_they_were() -> None:
    assert _advice(3, 0, {}).moves == _advice(3, 0, {"fa1": Add.CLAIM}).moves
    assert len(_advice(0, 0, {}).moves) == 2
