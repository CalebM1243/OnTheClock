"""The edges of reading an ESPN draft room: the longest line and batch that are still
read, a board whose last pick ends at its end, and what happens around an ``INIT`` that
can't be read."""

from __future__ import annotations

import base64
import struct

from ontheclock.adapters.espn.frames import (
    MAX_LINE_CHARS,
    BoardPick,
    decode_init,
    encode_init,
    read_board,
)
from tests.unit.test_espn_source import Clock, make_feeds, owner_line, start

LEAGUE = 424242
DAMAGED = "INIT !!!!"


def init_line(picks: list[tuple[int, int]], **layout: object) -> str:
    return f"INIT {encode_init(picks, league_id=LEAGUE, **layout)}"  # type: ignore[arg-type]


def first_picks(source: object, count: int) -> list[tuple[int, int]]:
    owner = source.context.owner_of_pick  # type: ignore[attr-defined]
    return [(int(owner(n)), 2000 + n) for n in range(1, count + 1)]


def longest(line: str) -> str:
    """``line`` made exactly as long as a line may be (padding is skipped when decoding)."""
    return line + "#" * (MAX_LINE_CHARS - len(line))


def test_an_init_of_exactly_the_longest_length_is_read() -> None:
    source = start(make_feeds(Clock()))
    line = longest(init_line(first_picks(source, 3)))
    assert len(line) == MAX_LINE_CHARS

    result = source.push([line])

    assert result.picks == 3
    assert source.lines_refused == 0


def test_a_line_one_character_too_long_is_refused() -> None:
    source = start(make_feeds(Clock()))

    source.push([longest(init_line(first_picks(source, 3))) + "#"])

    assert source.lines_refused == 1
    assert not source.tracker.picks


def test_a_batch_of_exactly_the_most_lines_is_read() -> None:
    source = start(make_feeds(Clock(), max_lines=3))

    assert source.push(["STATE 1"] * 3).lines == 3


def test_a_newest_board_with_no_picks_that_cannot_be_read_falls_back_on_one_before() -> None:
    # The room before the draft: every pick on the board, none made yet.
    source = start(make_feeds(Clock()))

    source.push([init_line([], board_size=20), DAMAGED])

    assert source.lines_refused == 1  # the damaged one, not the board


def test_picks_from_an_init_without_a_whole_board_are_not_lost_to_a_damaged_one() -> None:
    # A pick table with one bad row after it: the picks are found, the board is not.
    source = start(make_feeds(Clock()))
    bad_row = struct.pack(">iiiiii", 1, 3, LEAGUE, 0, 99, -1) + bytes(8)
    line = init_line(first_picks(source, 3), tail=bad_row)
    assert not read_board(line.removeprefix("INIT "), league_id=LEAGUE)

    assert source.push([line, DAMAGED]).picks == 3


def test_an_only_init_that_cannot_be_read_still_reaches_the_tracker() -> None:
    source = start(make_feeds(Clock()))

    result = source.push([DAMAGED])

    assert result.lines == 1
    assert source.lines_refused == 0


def test_pick_lines_sent_ahead_of_a_damaged_init_are_still_applied() -> None:
    source = start(make_feeds(Clock()))
    lines = [owner_line(source, 1, 4429795), owner_line(source, 2, 4429796), DAMAGED]

    assert source.push(lines).picks == 2


def test_a_board_whose_last_pick_ends_at_its_last_byte_keeps_that_pick() -> None:
    # Two typed records: 1, 3, league, team, pick, player. Nothing follows the last.
    first = struct.pack(">iiiiii", 1, 3, LEAGUE, 3, 1, 11)
    last = struct.pack(">iiiiii", 1, 3, LEAGUE, 5, 2, 22)
    blob = base64.b64encode(first + bytes(21) + last).decode()

    picks = decode_init(blob, league_id=LEAGUE)

    assert [(p.team_id, p.player_id) for p in picks] == [(3, 11), (5, 22)]
    assert read_board(blob, league_id=LEAGUE) == (BoardPick(1, 3, 11), BoardPick(2, 5, 22))
