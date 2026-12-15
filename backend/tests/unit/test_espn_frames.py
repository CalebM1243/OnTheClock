"""The ESPN draft room's lines: every line read, none trusted."""

from __future__ import annotations

import base64
import random
import struct
import time

import pytest

from ontheclock.adapters.espn.frames import (
    MAX_LINE_CHARS,
    MAX_TEAM_ID,
    Autodraft,
    BoardPick,
    Clock,
    Ignored,
    Init,
    InitPick,
    Selected,
    Selecting,
    State,
    Unknown,
    decode_init,
    encode_init,
    is_player_id,
    parse_line,
    read_board,
    read_init,
)


@pytest.mark.parametrize(
    ("line", "frame"),
    [
        ("SELECTED 7 3041969 1", Selected(7, 3041969, 1)),
        ("SELECTED 2 3895074 1 {member}", Selected(2, 3895074, 1)),
        ("SELECTED 3 -16008 16", Selected(3, -16008, 16)),
        ("SELECTED 3 4429795", Selected(3, 4429795, None)),
        ("  SELECTED   4  4429795 20  ", Selected(4, 4429795, 20)),
        ("SELECTING 7 30000", Selecting(7, 30000)),
        ("SELECTING 7", Selecting(7, None)),
        ("CLOCK 6 85495 1", Clock(6, 85495, 1)),
        ("CLOCK 4", Clock(4, None, None)),
        ("CLOCK 0 4766", Clock(0, 4766, None)),
        ("STATE 1", State(1)),
        ("AUTODRAFT 5 true", Autodraft(5, True)),
        ("AUTODRAFT 5 false", Autodraft(5, False)),
        ("INIT", Init(())),
        ("PONG PING%201790277383801", Ignored("PONG")),
        ("AUTOSUGGEST 3895074", Ignored("AUTOSUGGEST")),
        ("selected 7 3041969 1", Selected(7, 3041969, 1)),
    ],
)
def test_lines_seen_in_the_room_are_read(line: str, frame: object) -> None:
    assert parse_line(line) == frame


@pytest.mark.parametrize(
    "line",
    ["TOKEN 1:424242:3:{SWID-SECRET}:0", "JOINED 3 {SWID}", "LEFT 5 {SWID} 1"],
)
def test_lines_with_account_data_are_never_read(line: str) -> None:
    frame = parse_line(line)
    assert isinstance(frame, Ignored)
    assert "SWID" not in repr(frame)


@pytest.mark.parametrize(
    "line",
    [
        "",
        "   ",
        "SELECTED",
        "SELECTED 7",
        "SELECTED x 3041969 1",
        "SELECTED 0 3041969 1",  # no team 0
        "SELECTED 65 3041969 1",  # past any league
        "SELECTED 7 -1 1",  # "no player"
        "SELECTED 7 0 1",
        "SELECTED 7 99999999999999 1",  # not a number we read
        "SELECTING",
        "SELECTING abc 1",
        "STATE",
        "STATE x",
        "AUTODRAFT 5",
        "AUTODRAFT 5 maybe",
        "NOMINATED 3 4429795 1",  # an auction line nobody has seen yet
        "\x00\x01garbage",
    ],
)
def test_lines_that_cant_be_read_become_unknown_and_never_raise(line: str) -> None:
    assert isinstance(parse_line(line), Unknown)


def test_unknown_commands_are_named_short_and_clean() -> None:
    frame = parse_line("NEW-THING{with}junk " + "x" * 1000)
    assert isinstance(frame, Unknown)
    assert len(frame.command) <= 24
    assert frame.command.isalnum()


def test_a_line_too_long_is_not_read() -> None:
    assert parse_line("SELECTED 1 2 3 " + "x" * MAX_LINE_CHARS) == Unknown("?")


def test_not_a_string_is_unknown() -> None:
    assert parse_line(None) == Unknown("?")  # type: ignore[arg-type]


def test_player_ids() -> None:
    assert is_player_id(4429795)
    assert is_player_id(-16008)
    assert not is_player_id(-1)
    assert not is_player_id(0)


# ----------------------------------------------------------------------------- INIT


def test_init_round_trip_with_the_league_anchor() -> None:
    picks = [(3, 4429795), (5, -16008), (1, 3916387)]
    blob = encode_init(picks, league_id=424242)
    expected = (
        InitPick(1, 3, 4429795),
        InitPick(2, 5, -16008),
        InitPick(3, 1, 3916387),
    )
    assert decode_init(blob, league_id=424242) == expected
    assert decode_init(blob) == expected
    board = tuple(BoardPick(p.pick_no, p.team_id, p.player_id) for p in expected)
    assert parse_line(f"INIT {blob}", league_id=424242) == Init(expected, board=board)


@pytest.mark.parametrize("stride", [28, 33, 45, 64, 96])
def test_init_record_width_is_found_not_assumed(stride: int) -> None:
    picks = [(i % 12 + 1, 1_000_000 + i) for i in range(40)]
    decoded = decode_init(encode_init(picks, league_id=7, stride=stride), league_id=7)
    assert [(p.team_id, p.player_id) for p in decoded] == picks


def test_init_padding_and_junk_characters_are_skipped() -> None:
    blob = encode_init([(1, 11), (2, 22)], league_id=9)
    assert len(decode_init(blob + "####", league_id=9)) == 2
    assert len(decode_init("##" + blob[:8] + "\n" + blob[8:], league_id=9)) == 2


def test_init_with_one_pick() -> None:
    assert decode_init(encode_init([(4, 4429795)], league_id=1), league_id=1) == (
        InitPick(1, 4, 4429795),
    )


def test_init_of_a_draft_not_started_has_no_picks() -> None:
    assert decode_init(encode_init([], league_id=1), league_id=1) == ()
    assert decode_init(base64.b64encode(b"\x00" * 500).decode()) == ()
    assert decode_init("not base64 at all!!!") == ()
    assert decode_init("") == ()


def test_the_table_stops_at_the_first_pick_not_made() -> None:
    blob = encode_init([(1, 11), (2, 22), (3, 33)], league_id=5)
    raw = bytearray(base64.b64decode(blob))
    # Pick 3's player becomes -1: not made yet. (Lead, the count, two records, then
    # the player is the sixth word of a record.)
    offset = 7 + 4 + 2 * 45 + 20
    raw[offset : offset + 4] = struct.pack(">i", -1)
    assert len(decode_init(base64.b64encode(bytes(raw)).decode(), league_id=5)) == 2


LEAGUE = 2004892041
ROOM_HEAD = (
    "1 1 {L} 8 1 1 {L} 1 0 1 0 0 0 1 1 {L} 0 0 0 0 0 0 0 1 2 {L} 25000 10000 "
    "25000 30000 1 1 {L} 0 0 1 1 {L} 1 3 180000 2000 1 200"
)


def test_a_real_room_init_before_the_draft_has_no_picks() -> None:
    # The first words of a real room's INIT before any pick (a 12-team mock, December
    # 2026; the league id is that public mock room's). Read as records they look like
    # "team 8 took player 1 with pick 1", which once put a phantom pick on the board.
    words = [int(w) for w in ROOM_HEAD.format(L=LEAGUE).split()]
    blob = base64.b64encode(struct.pack(f">{len(words)}i", *words)).decode()
    assert decode_init(blob, league_id=LEAGUE) == ()
    assert (
        decode_init(encode_init([], league_id=LEAGUE, board_size=192, my_team=8), league_id=LEAGUE)
        == ()
    )


def test_a_real_room_init_mid_draft_lists_the_picks_made() -> None:
    made = [(t, 4_000_000 + t) for t in range(1, 13)] + [(12, 4_100_000), (11, 4_100_001)]
    blob = encode_init(made, league_id=LEAGUE, board_size=192, my_team=8)
    decoded = decode_init(blob, league_id=LEAGUE)
    assert [(p.team_id, p.player_id) for p in decoded] == made
    assert [p.pick_no for p in decoded] == list(range(1, 15))


def test_only_typed_records_count_when_the_league_is_known() -> None:
    # Records laid out like picks, preceded by the league id but not by "1, 3", next
    # to a typed table of a draft not started: the typed table says no picks yet.
    untyped = b"".join(
        struct.pack(">iiiiii", 1, 1, LEAGUE, i % 12 + 1, i + 1, 3_000_000 + i) + b"\x00" * 21
        for i in range(6)
    )
    typed = base64.b64decode(encode_init([], league_id=LEAGUE, board_size=24))
    blob = base64.b64encode(untyped + typed).decode()
    assert read_init(blob, league_id=LEAGUE) == ((), False)


def old_layout(picks: list[tuple[int, int]], league: int) -> str:
    """Pick records without the ``1, 3`` type words: ``league, team, pick, player,
    slot``, 45 bytes apart (what the decoder first assumed)."""
    body = b"\x00" * 7
    for number, (team, player) in enumerate(picks, start=1):
        record = struct.pack(">iiiii", league, team, number, player, 20)
        body += record + b"\x00" * (45 - len(record))
    return base64.b64encode(body + b"\x00" * 20).decode()


def test_with_typed_records_only_they_count() -> None:
    # The old layout's records are in the payload too; the typed table wins, and
    # this is not reported as a layout change.
    typed = base64.b64decode(encode_init([(1, 11), (2, 22)], league_id=LEAGUE, board_size=24))
    stray = base64.b64decode(old_layout([(5, 55), (6, 66), (7, 77)], LEAGUE))
    blob = base64.b64encode(stray + typed).decode()
    picks, untyped = read_init(blob, league_id=LEAGUE)
    assert [(p.team_id, p.player_id) for p in picks] == [(1, 11), (2, 22)]
    assert untyped is False
    frame = parse_line(f"INIT {blob}", league_id=LEAGUE)
    assert isinstance(frame, Init)
    assert (frame.picks, frame.untyped) == (picks, False)
    assert [b.pick_no for b in frame.board] == list(range(1, 25))


def test_with_no_typed_record_the_older_search_is_used_and_flagged() -> None:
    blob = old_layout([(3, 33), (4, 44), (5, 55)], LEAGUE)
    picks, untyped = read_init(blob, league_id=LEAGUE)
    assert [(p.team_id, p.player_id) for p in picks] == [(3, 33), (4, 44), (5, 55)]
    assert untyped is True
    frame = parse_line(f"INIT {blob}", league_id=LEAGUE)
    assert isinstance(frame, Init)
    assert frame.untyped


def test_the_older_search_never_believes_a_lone_record() -> None:
    blob = old_layout([(3, 33)], LEAGUE)
    assert read_init(blob, league_id=LEAGUE) == ((), True)
    assert decode_init(blob) == ()


def test_a_known_league_with_an_empty_init_is_not_flagged() -> None:
    assert read_init("", league_id=LEAGUE) == ((), False)


def test_the_league_anchor_beats_a_stray_run_elsewhere() -> None:
    # A longer run that is not preceded by the league id, then the real table.
    stray = b"".join(struct.pack(">iiii", 77, 1 + (i % 3), i + 1, 500 + i) for i in range(5))
    real = base64.b64decode(encode_init([(2, 9001), (3, 9002)], league_id=424242))
    blob = base64.b64encode(stray + real).decode()
    decoded = decode_init(blob, league_id=424242)
    assert [p.player_id for p in decoded] == [9001, 9002]


def test_decoding_hostile_payloads_is_bounded_work() -> None:
    # Every 12 bytes a plausible first record; then every 16 a plausible run.
    payloads = [
        b"".join(struct.pack(">iii", 1, 1, 5) for _ in range(5000)),
        b"".join(struct.pack(">iiii", 1, i % 300 + 1, 5, 0) for i in range(4000)),
    ]
    rng = random.Random(3)  # noqa: S311 - test data
    payloads.append(bytes(rng.getrandbits(8) for _ in range(60_000)))
    for raw in payloads:
        start = time.perf_counter()
        decode_init(base64.b64encode(raw).decode())
        assert time.perf_counter() - start < 2.0


def test_random_lines_never_raise() -> None:
    rng = random.Random(11)  # noqa: S311 - test data
    words = ["SELECTED", "SELECTING", "CLOCK", "INIT", "STATE", "AUTODRAFT", "TOKEN", "x"]
    for _ in range(3000):
        parts = [rng.choice(words)] + [
            str(rng.randint(-20000, 5_000_000)) if rng.random() < 0.7 else "abc"
            for _ in range(rng.randint(0, 5))
        ]
        parse_line(" ".join(parts))


# --------------------------------------- edges that mutation testing found unchecked


def _typed_rows(rows: list[tuple[int, int, int]], league: int, gaps: list[int]) -> str:
    """Typed pick records (team, pick number, player) from the payload's first byte,
    each followed by the given number of padding bytes."""
    body = b"".join(
        struct.pack(">iiiiiii", 1, 3, league, team, pick_no, player, 20) + b"\x00" * gap
        for (team, pick_no, player), gap in zip(rows, gaps, strict=True)
    )
    return base64.b64encode(body).decode()


def test_a_payload_that_starts_with_a_pick_record_is_read() -> None:
    blob = _typed_rows([(2, 1, 11), (3, 2, 22)], LEAGUE, [17, 17])
    assert read_init(blob, league_id=LEAGUE) == ((InitPick(1, 2, 11), InitPick(2, 3, 22)), False)
    assert read_board(blob, league_id=LEAGUE) == (BoardPick(1, 2, 11), BoardPick(2, 3, 22))


def test_the_first_and_last_team_ids_are_read() -> None:
    blob = encode_init([(1, 11), (MAX_TEAM_ID, 22)], league_id=LEAGUE)
    assert decode_init(blob, league_id=LEAGUE) == (InitPick(1, 1, 11), InitPick(2, MAX_TEAM_ID, 22))


@pytest.mark.parametrize(
    ("rows", "gaps"),
    [
        ([(0, 1, 11), (3, 2, 22)], [17, 17]),  # no team 0
        ([(2, 1, 11), (MAX_TEAM_ID + 1, 2, 22)], [17, 17]),
        ([(2, 1, 11), (3, 0, 22)], [17, 17]),  # no pick 0
        ([(2, 1, 11), (3, 2, 22), (4, 3, 33)], [17, 18, 17]),  # spaced unevenly
    ],
)
def test_a_board_with_one_record_out_of_place_is_not_read(
    rows: list[tuple[int, int, int]], gaps: list[int]
) -> None:
    assert read_board(_typed_rows(rows, LEAGUE, gaps), league_id=LEAGUE) == ()


def test_the_older_search_believes_two_records() -> None:
    blob = old_layout([(3, 33), (4, 44)], LEAGUE)
    picks, untyped = read_init(blob, league_id=LEAGUE)
    assert [(p.team_id, p.player_id) for p in picks] == [(3, 33), (4, 44)]
    assert untyped


def test_without_a_league_id_a_run_after_a_large_number_beats_a_longer_one() -> None:
    # Three records after a zero word (no league), then two after a league-sized one.
    loose = b"".join(struct.pack(">iiii", 0, 2 + i, i + 1, 700 + i) for i in range(3))
    anchored = b"".join(struct.pack(">iiii", LEAGUE, 5 + i, i + 1, 900 + i) for i in range(2))
    # (Four bytes more make a whole number of base64 groups: no padding to drop.)
    blob = base64.b64encode(loose + anchored + b"\x00" * 4).decode()
    assert [p.player_id for p in decode_init(blob)] == [900, 901]


@pytest.mark.parametrize(
    ("team", "frame"),
    [
        (0, Unknown("SELECTING")),
        (1, Selecting(1, 30000)),
        (MAX_TEAM_ID, Selecting(MAX_TEAM_ID, 30000)),
        (MAX_TEAM_ID + 1, Unknown("SELECTING")),
    ],
)
def test_a_line_names_a_team_from_1_to_the_most_a_league_has(team: int, frame: object) -> None:
    assert parse_line(f"SELECTING {team} 30000") == frame
