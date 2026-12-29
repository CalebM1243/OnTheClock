"""A trade between three teams (issue #2982)."""

from __future__ import annotations

import hashlib

import pytest

from ontheclock.api.trade_three import Move, ThreeSide, TradeThreeRequest, three_out
from ontheclock.api.trades import analysis_out
from ontheclock.trades.analysis import TradeError, analyze_three, analyze_trade
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.points import PlayerPoints
from tests.trade_helpers import make_league

ROUND = [("1", {"r1": "2"}), ("2", {"r2": "3"}), ("3", {"r3": "1"})]


def test_a_two_team_answer_is_the_same_to_the_byte() -> None:
    # The answer this request had before the three-team check was added.
    result = analyze_trade(make_league(), "1", "2", ["r1"], ["r2"])
    said = analysis_out(make_league(), result).model_dump_json(by_alias=True)
    assert hashlib.sha256(said.encode()).hexdigest() == (
        "ed0ab8feb1db41514a1ca598d27af90d2d3c2b87e5873c2899ca1d10263a6fda"
    )


def test_a_three_way_swap_equals_each_side_by_hand() -> None:
    league = make_league()
    result = analyze_three(league, ROUND)
    lineups = Lineups(PlayerPoints(league))
    for side, (team_id, gets) in zip(
        result.sides, [("1", "r3"), ("2", "r1"), ("3", "r2")], strict=True
    ):
        team = league.team(team_id)
        assert team is not None
        (given,) = dict(ROUND)[team_id]
        after, dropped = lineups.fit((set(team.active) - {given}) | {gets}, league.roster_cap)
        assert (side.team_id, side.gives, side.gets) == (team_id, (given,), (gets,))
        assert side.lineup_after == lineups.points(after)
        assert side.lineup_before == lineups.points(team.active)
        assert side.dropped == tuple(dropped)


def test_a_team_over_its_roster_must_drop() -> None:
    out = analyze_three(
        make_league(),
        [("1", {"r5": "2"}), ("2", {"r2": "1", "w6": "3"}), ("3", {"q3": "1"})],
    )
    me = out.sides[0]
    assert set(me.gets) == {"r2", "q3"}
    assert len(me.dropped) == 1


@pytest.mark.parametrize(
    ("asked", "words"),
    [
        ([("1", {"r1": "2"}), ("1", {"r5": "3"}), ("3", {"r3": "1"})], "different teams"),
        ([("1", {"r1": "1"}), ("2", {"r2": "3"}), ("3", {"r3": "1"})], "other two teams"),
        ([("1", {"r1": "4"}), ("2", {"r2": "3"}), ("3", {"r3": "1"})], "other two teams"),
        ([("1", {"r1": "2"}), ("2", {"r2": "1"}), ("3", {"r3": "1"})], "give a player and get"),
        ([("1", {"r1": "2"}), ("2", {"r2": "1"}), ("3", {})], "give a player and get"),
        ([("1", {"r2": "2"}), ("2", {"r6": "3"}), ("3", {"r3": "1"})], "not on that team"),
        ([("1", {"r1": "2"}), ("2", {"r2": "3"}), ("9", {"r3": "1"})], "not in the league"),
    ],
)
def test_refused(asked: list[tuple[str, dict[str, str]]], words: str) -> None:
    with pytest.raises(TradeError, match=words):
        analyze_three(make_league(), asked)


def test_the_season_over_refuses() -> None:
    with pytest.raises(TradeError, match="season is over"):
        analyze_three(make_league(week=20), ROUND)


def test_the_answer_names_each_side_in_the_order_asked() -> None:
    sides = [
        ThreeSide(team=team, gives=[Move(player=p, to=to) for p, to in moves.items()])
        for team, moves in ROUND
    ]
    out = three_out(make_league(), TradeThreeRequest(sides=sides))
    assert [s.team_id for s in out.sides] == ["1", "2", "3"]
    assert [s.gets[0].player_id for s in out.sides] == ["r3", "r1", "r2"]
    assert out.weeks_counted > 0
    assert all(not s.weekly and not s.starts for s in out.sides)


def test_one_player_cannot_go_to_two_teams() -> None:
    sides = [
        ThreeSide(team=t, gives=[Move(player=p, to=to) for p, to in m.items()]) for t, m in ROUND
    ]
    sides[0].gives.append(Move(player="r1", to="3"))
    with pytest.raises(TradeError, match="only go to one team"):
        three_out(make_league(), TradeThreeRequest(sides=sides))
