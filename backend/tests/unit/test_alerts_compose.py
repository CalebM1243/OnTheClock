"""Which lines survive when many leagues make a notification too long (issue #926)."""

from __future__ import annotations

from datetime import UTC, datetime

from ontheclock.alerts_push.espn import read_note
from ontheclock.alerts_push.loop import MAX_LINES, _compose, _Due, _urgent_first
from ontheclock.alerts_push.store import League, Told

OUT = "Player O is out. Start Player B (+3.9)."
SWAP = "Start Player C over Player D (+1.4)."
BIG = "Start Player E over Player F (+6.2)."
STUCK = "Player I is on IR. No one on your bench can fill in."
UNCHECKED = "Couldn't check your Sleeper lineup. Look before kickoff."
ASOF = read_note(datetime(2027, 10, 3, 0, 10, tzinfo=UTC), "America/New_York")
MORE = "More in your lineup."
KICK = datetime(2027, 10, 3, 17, 0, tzinfo=UTC)


def leagues(blocks: list[list[str]]) -> tuple[list[_Due], dict[tuple[str, str], str]]:
    due: list[_Due] = []
    names: dict[tuple[str, str], str] = {}
    for i, lines in enumerate(blocks):
        league = League("sleeper", str(i), f"L{i}")
        names[("sleeper", str(i))] = f"League {i}"
        due.append(_Due(league, KICK, tuple(lines), Told(1), Told(0)))
    return due, names


def compose(blocks: list[list[str]]) -> list[str]:
    due, names = leagues(blocks)
    return _compose(_urgent_first(due), names, MORE)


def test_what_fits_is_said_whole_the_most_urgent_league_first() -> None:
    out = compose([[SWAP], [OUT, STUCK], [BIG]])
    assert out == [
        "League 1:", OUT, STUCK, "League 2:", BIG, "League 0:", SWAP,
    ]  # fmt: skip


def test_two_equal_lines_merge_only_inside_one_league() -> None:
    out = compose([[SWAP, SWAP], [SWAP]])
    assert out == ["League 0:", SWAP, "League 1:", SWAP]


def test_ten_leagues_with_two_lines_each_keep_every_starter_out_with_a_cover() -> None:
    blocks = [[STUCK, SWAP] for _ in range(6)] + [[STUCK, OUT] for _ in range(4)]
    out = compose(blocks)
    assert len(out) <= MAX_LINES
    covered = [f"League {i}:" for i in range(6, 10)]
    for name in covered:
        assert name in out
    assert out.count(OUT) == 4
    assert STUCK not in out  # nobody-to-fill-in goes first
    assert out[-1].startswith(MORE)
    assert "Also check: League" in out[-1]
    assert not out[-1].endswith(":")


def test_a_starter_out_with_a_cover_in_a_later_league_is_not_cut_for_an_earlier_swap() -> None:
    blocks = [[SWAP, SWAP + "x"] for _ in range(5)] + [[STUCK, OUT]]
    out = compose(blocks)
    assert "League 5:" in out
    assert OUT in out


def test_swaps_go_by_gain_and_the_leagues_left_out_are_named() -> None:
    blocks = [[SWAP] for _ in range(8)] + [[BIG]]
    out = compose(blocks)
    assert out[0] == "League 8:"  # the biggest gain first
    assert out[1] == BIG
    assert len(out) <= MAX_LINES
    assert out[-1].startswith("Also check: League")
    assert "more" in out[-1]  # three names, then "and N more"


def test_an_espn_league_that_is_shown_keeps_its_age_line() -> None:
    blocks = [[OUT, SWAP, ASOF] for _ in range(5)]
    out = compose(blocks)
    shown = [i for i, line in enumerate(out) if line.endswith(":") and "League" in line]
    for i in shown:
        assert ASOF in out[i + 1 : i + 4]


def test_the_message_fits_the_push_limit_with_ten_long_names() -> None:
    due, names = leagues([[OUT, SWAP, STUCK] for _ in range(10)])
    long = {k: "N" * 40 + str(i) for i, k in enumerate(names)}
    out = _compose(_urgent_first(due), long, MORE)
    assert len(out) <= MAX_LINES
    assert len("\n".join(out).encode()) < 4000
    assert not out[-1].endswith(":")


def test_the_unchecked_line_comes_after_swaps_and_before_nobody_to_fill_in() -> None:
    out = compose([[STUCK, UNCHECKED, SWAP] for _ in range(6)])
    first = out.index(SWAP)
    assert first < out.index(UNCHECKED) if UNCHECKED in out else True
    assert STUCK not in out


def test_nobody_to_fill_in_is_cut_first_even_when_it_is_listed_first() -> None:
    out = compose([[STUCK, SWAP] for _ in range(10)])
    assert STUCK not in out
    shown = [line for line in out if line.startswith("League ") and line.endswith(":")]
    assert shown
    assert out.count(SWAP) == len(shown)  # every league left in keeps its swap


def test_a_starter_out_with_a_cover_beats_a_bigger_swap_in_the_same_league() -> None:
    out = compose([[BIG, OUT] for _ in range(7)])
    shown = [line for line in out if line.startswith("League ") and line.endswith(":")]
    assert shown
    assert BIG not in out
    assert out.count(OUT) == len(shown)


def test_the_larger_gain_stays_when_a_league_can_keep_only_one_swap() -> None:
    out = compose([[SWAP, BIG] for _ in range(7)])
    shown = [line for line in out if line.startswith("League ") and line.endswith(":")]
    assert shown
    assert SWAP not in out
    assert out.count(BIG) == len(shown)


def test_also_check_names_exactly_three_and_counts_the_rest() -> None:
    four_left = compose([[SWAP] for _ in range(9)])
    assert four_left[-1] == "Also check: League 5, League 6, League 7 and 1 more."
    three_left = compose([[SWAP] for _ in range(8)])
    assert three_left[-1] == "Also check: League 5, League 6, League 7."
    assert len(four_left) <= MAX_LINES


def test_one_league_with_too_many_lines_is_cut_by_importance_not_by_order() -> None:
    swaps = [f"Start Player C{i} over Player D{i} (+{i}.0)." for i in range(1, 13)]
    out = compose([[STUCK, *swaps]])
    assert len(out) <= MAX_LINES
    assert out[0] == "League 0:"
    assert STUCK not in out
    assert swaps[-1] in out  # the biggest gain stays
    assert swaps[0] not in out  # the smallest goes
    assert out[-1] == MORE  # nothing left out, but lines were cut


def test_a_line_that_could_not_check_stays_over_nobody_to_fill_in_listed_first() -> None:
    out = compose([[STUCK, UNCHECKED] for _ in range(7)])
    shown = [line for line in out if line.startswith("League ") and line.endswith(":")]
    assert shown
    assert STUCK not in out
    assert out.count(UNCHECKED) == len(shown)
