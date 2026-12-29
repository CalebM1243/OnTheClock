"""Finding an nflverse player in Sleeper's list (#2646): one fit or nothing."""

from __future__ import annotations

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import listed_match


def _man(name: str, position: Position | None, team: str | None) -> SleeperPlayer:
    return SleeperPlayer(name, name, position, team)


LIST = {
    "1": _man("Sam Jones", Position.WR, "KC"),
    "2": _man("Two Alike", Position.RB, "DEN"),
    "3": _man("Two Alike", Position.RB, "DEN"),
    "4": _man("Kenneth Walker III", Position.RB, "SEA"),
    "5": _man("Puka Nacua", Position.WR, "LAR"),
    "6": _man("Travis Etienne Jr.", Position.RB, "JAX"),
    "7": _man("No Club", Position.QB, None),
    "8": _man("No Spot", None, "KC"),
}


def test_one_man_of_the_name_club_and_position() -> None:
    match = listed_match(LIST)
    assert match("Sam Jones", "KC", "WR") == "1"
    assert match("Kenneth Walker", "SEA", "RB") == "4"
    assert match("Puka Nacua", "LA", "WR") == "5"
    assert match("Travis Etienne", "JAC", "RB") == "6"


def test_two_that_fit_another_position_or_a_changed_club_is_nobody() -> None:
    match = listed_match(LIST)
    assert match("Two Alike", "DEN", "RB") is None
    assert match("Sam Jones", "KC", "TE") is None
    assert match("Sam Jones", "BUF", "WR") is None
    assert match("Jones", "KC", "WR") is None


def test_no_club_no_position_or_no_list_is_nobody() -> None:
    match = listed_match(LIST)
    assert match("No Club", None, "QB") is None
    assert match("No Spot", "KC", "LT") is None
    assert listed_match({})("Sam Jones", "KC", "WR") is None
