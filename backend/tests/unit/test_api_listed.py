"""Players our projections leave out are named from Sleeper's own list."""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api.listed import DEFENDER, UNKNOWN_PLAYER, listed_players, with_names
from ontheclock.api.trades import TradePlayerOut, TradeTeamOut
from ontheclock.domain import Position

LISTED = {
    "4148": SleeperPlayer("4148", "Bobby Backer", None, "WAS"),
    "77": SleeperPlayer("77", "Cut Player", Position.WR, None),
    "q1": SleeperPlayer("q1", "Another Name", Position.QB, "DAL"),
}


def _player(pid: str, name: str | None = None) -> TradePlayerOut:
    return TradePlayerOut(player_id=pid, name=name or pid, position=None, team=None,
                          injury=None, ros_points=0.0)  # fmt: skip


def _team(*players: TradePlayerOut) -> TradeTeamOut:
    return TradeTeamOut(team_id="1", label="Lambs", mine=True, record="", tendency=None,
                        players=list(players), reserve=[])  # fmt: skip


def test_only_a_player_shown_by_his_id_gets_a_name_and_club() -> None:
    before = _team(_player("4148"), _player("77"), _player("q1", "Quin Back"), _player("9"))
    after = with_names([before], LISTED)[0]
    shown = [(p.name, p.team) for p in after.players]
    assert shown == [
        ("Bobby Backer", "WAS"),
        ("Cut Player", None),
        ("Quin Back", None),
        (UNKNOWN_PLAYER, None),
    ]
    assert [(p.position, p.ros_points) for p in after.players] == [(None, 0.0)] * 4
    assert before.players[0].name == "4148"


@pytest.mark.parametrize("listed", [{}, LISTED])
def test_an_answer_with_nothing_to_name_is_left_as_it_is(listed: dict[str, SleeperPlayer]) -> None:
    team = _team(_player("q1", "Quin Back"))
    assert with_names(team, listed) is team


def test_a_server_without_the_list_has_no_names() -> None:
    assert listed_players(FastAPI()) == {}


def test_a_defender_stays_a_defender_while_there_is_no_list() -> None:
    team = _team(_player("4148", DEFENDER))
    assert with_names(team, {}) is team
    assert with_names(team, LISTED).players[0].name == "Bobby Backer"
