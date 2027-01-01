"""Yahoo draft-room frames: each shape the issue (#1134) describes, and what is not one."""

from __future__ import annotations

import pytest

from ontheclock.adapters.yahoo.frames import (
    FORWARDED,
    MAX_LINE_CHARS,
    PICK_COMMANDS,
    Autopick,
    OnClock,
    Order,
    Pick,
    PickRecord,
    Picks,
    Reset,
    Status,
    Tick,
    Undone,
    Unknown,
    command_of,
    parse_line,
)


def test_the_order_is_the_team_of_every_pick_in_order() -> None:
    assert parse_line("R|7|3|11|1|1|11|3|7") == Order((7, 3, 11, 1, 1, 11, 3, 7))


def test_every_pick_so_far() -> None:
    assert parse_line("P|1=6743,1,0|2=6728,4,0") == Picks(
        (PickRecord(1, 6743, 1, 0), PickRecord(2, 6728, 4, 0))
    )
    assert parse_line("P") == Picks(())


def test_one_pick() -> None:
    assert parse_line("0|6|7519|6|D|0") == Pick(PickRecord(6, 7519, 6, 0), "D")


def test_the_clock_and_who_is_on_it() -> None:
    assert parse_line("D|7|7|30") == OnClock(7, 7, 30)
    assert parse_line("C|12") == Tick(12)


def test_an_undone_pick_and_a_reset() -> None:
    assert parse_line("u|7|7|6728") == Undone(7, 7, 6728)
    assert parse_line("r") == Reset()


def test_the_status_says_before_during_or_after() -> None:
    assert [parse_line(f"H|S|30|0|0|{n}") for n in (0, 1, 2)] == [Status(0), Status(1), Status(2)]
    assert parse_line("H|S|30|0|0|7") == Unknown("H")
    assert parse_line("H|T|1") == Unknown("H")


def test_yahoo_picking_for_a_team() -> None:
    assert parse_line("X|1") == Autopick(None)
    assert parse_line("5|9") == Autopick(9)
    assert parse_line("5|nine") == Unknown("5")


@pytest.mark.parametrize(
    "line",
    [
        "0|6|7519|6|D",  # a field short
        "0|6|7519|6|D|0|9",  # a field too many
        "0|six|7519|6|D|0",
        "0|0|7519|6|D|0",  # there is no pick 0
        "0|6|0|6|D|0",  # no player 0
        "0|6|7519|-1|D|0",
        "R",
        "R|1|x|3",
        "R|0|1",
        "P|1=6743,1",  # a field short
        "P|1=6743,1,0|oops",
        "P|=6743,1,0",
        "D|7|7",
        "C|soon",
        "u|7|7",
        "C|99999999999999999",
    ],
)
def test_a_frame_not_shaped_as_described_is_unknown_never_a_guess(line: str) -> None:
    assert isinstance(parse_line(line), Unknown)


@pytest.mark.parametrize("line", ["", "|", "Z|1", "hello world", "{}", "[1,2]"])
def test_a_frame_of_a_kind_nobody_knows_is_unknown(line: str) -> None:
    assert isinstance(parse_line(line), Unknown)


def test_an_unreadable_pick_frame_is_named_by_its_kind() -> None:
    assert parse_line("0|x") == Unknown("0")
    assert parse_line("R|x") == Unknown("R")


def test_a_line_too_long_is_refused_unread() -> None:
    assert parse_line("R|" + "1|" * MAX_LINE_CHARS) == Unknown("")


def test_a_list_of_more_picks_than_any_draft_has_is_not_read() -> None:
    assert isinstance(parse_line("R" + "|1" * 5001), Unknown)
    assert isinstance(parse_line("P" + "|1=2,3,0" * 5001), Unknown)


def test_the_kind_of_a_line_is_its_text_up_to_the_bar() -> None:
    assert command_of("R|1|2") == "R"
    assert command_of("  0|1|2") == "0"
    assert command_of("H|S") == "H"
    assert command_of("a" * 100) == "a" * 8


def test_the_pick_kinds_are_forwarded() -> None:
    assert PICK_COMMANDS <= FORWARDED
