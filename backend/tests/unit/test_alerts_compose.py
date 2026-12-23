"""Which lines survive when many leagues make a notification too long (issue #926)."""

from __future__ import annotations

from datetime import UTC, datetime

from ontheclock.alerts_push.loop import MAX_LINES, _compose, _Due
from ontheclock.alerts_push.store import League, Told

OUT = "Player O is out. Start Player B (+3.9)."
SWAP = "Start Player C over Player D (+1.4)."
BIG = "Start Player E over Player F (+6.2)."
STUCK = "Player I is on IR. No one on your bench can fill in."
UNCHECKED = "Couldn't check your Sleeper lineup. Look before kickoff."
ASOF = "As of your ESPN visit Sat 8:10 PM."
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
    return _compose(due, names, MORE)


def test_what_fits_is_the_message_as_it_was() -> None:
    out = compose([[SWAP], [OUT, STUCK], [BIG]])
    assert out == [
        "League 0:", SWAP, "League 1:", OUT, STUCK, "League 2:", BIG,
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
    out = _compose(due, long, MORE)
    assert len(out) <= MAX_LINES
    assert len("\n".join(out).encode()) < 4000
    assert not out[-1].endswith(":")


def test_the_unchecked_line_comes_after_swaps_and_before_nobody_to_fill_in() -> None:
    out = compose([[STUCK, UNCHECKED, SWAP] for _ in range(6)])
    first = out.index(SWAP)
    assert first < out.index(UNCHECKED) if UNCHECKED in out else True
    assert STUCK not in out
