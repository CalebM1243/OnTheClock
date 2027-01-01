"""Sleeper's bracket of a reseeding league: its earlier rounds carry no links."""

import pytest

from ontheclock.playoffodds.bracket import Game, field_from_sleeper

SEED = {t: t - 1 for t in range(1, 11)}


def six_teams(**semi_one: int) -> list[dict[str, object]]:
    """Week 15 is over: 3 beat 6, 4 beat 5; 1 and 2 had a bye."""
    semi: dict[str, object] = {"m": 3, "r": 2, "t1": 1, "t2": 4, "w": None, "l": None}
    return [
        {"m": 1, "r": 1, "t1": 3, "t2": 6, "w": 3, "l": 6},
        {"m": 2, "r": 1, "t1": 4, "t2": 5, "w": 4, "l": 5},
        semi | semi_one,
        {"m": 4, "r": 2, "t1": 2, "t2": 3, "w": None, "l": None},
        {"m": 5, "r": 2, "p": 5, "t1": 5, "t2": 6, "w": None, "l": None},
        {"m": 6, "r": 3, "p": 1, "t1": None, "t2": None, "w": None, "l": None,
         "t1_from": {"w": 3}, "t2_from": {"w": 4}},
        {"m": 7, "r": 3, "p": 3, "t1": None, "t2": None, "w": None, "l": None,
         "t1_from": {"l": 3}, "t2_from": {"l": 4}},
    ]  # fmt: skip


def test_the_first_round_counts_though_nothing_links_to_it() -> None:
    parsed = field_from_sleeper(six_teams(), seed=SEED, reseed=True, week_counts=(1, 1, 1))
    assert parsed.field is not None
    assert (parsed.field.round_index, parsed.field.rounds) == (1, 3)
    assert parsed.field.games == (Game(1, 4), Game(2, 3))
    assert parsed.out == {6: 0, 5: 0}


def test_two_week_rounds_keep_their_length() -> None:
    raw = six_teams(w=4, l=1)
    raw[3] |= {"w": 2, "l": 3}
    raw[5] |= {"t1": 4, "t2": 2}
    parsed = field_from_sleeper(raw, seed=SEED, reseed=True, week_counts=(2, 2, 2))
    assert parsed.field is not None
    assert (parsed.field.round_index, parsed.field.week_counts) == (2, (2, 2, 2))


def test_eight_teams_leave_the_unmarked_consolation_games_out() -> None:
    raw: list[dict[str, object]] = [
        {"m": m, "r": 1, "t1": a, "t2": b, "w": a, "l": b}
        for m, (a, b) in enumerate([(1, 8), (2, 7), (3, 6), (4, 5)], 1)
    ]
    raw += [
        {"m": 5, "r": 2, "t1": 1, "t2": 4, "w": None, "l": None},
        {"m": 6, "r": 2, "t1": 2, "t2": 3, "w": None, "l": None},
        {"m": 7, "r": 2, "t1": 5, "t2": 8, "w": None, "l": None},  # losers, no "p", no link
        {"m": 8, "r": 2, "t1": 6, "t2": 7, "w": None, "l": None},
        {"m": 9, "r": 3, "p": 1, "w": None, "t1_from": {"w": 5}, "t2_from": {"w": 6}},
    ]
    parsed = field_from_sleeper(raw, seed=SEED, reseed=True, week_counts=(1, 1, 1))
    assert parsed.field is not None
    assert parsed.field.round_index == 1
    assert sorted(parsed.field.teams()) == [1, 2, 3, 4]
    assert parsed.out == {8: 0, 7: 0, 6: 0, 5: 0}


def test_a_first_round_still_being_played_is_not_read_as_the_semifinals() -> None:
    raw = six_teams()
    raw[1] |= {"w": None, "l": None}
    with pytest.raises(ValueError, match="still being played"):
        field_from_sleeper(raw, seed=SEED, reseed=True, week_counts=(1, 1, 1))


def sixteen_teams(*, losers_sent: bool = True) -> list[dict[str, object]]:
    """Round 3 of 4: rounds 1 and 2 are unlinked, and round 2 also holds games that are not
    on the way to the title, none of them played."""

    def won(m: int, r: int, a: int, b: int) -> dict[str, object]:
        game: dict[str, object] = {"m": m, "r": r, "t1": a, "t2": b, "w": a}
        return game | ({"l": b} if losers_sent else {})

    return [
        *(won(m, 1, m, 17 - m) for m in range(1, 9)),
        *(won(8 + m, 2, m, 9 - m) for m in range(1, 5)),
        {"m": 13, "r": 2, "p": 9, "t1": None, "t2": None, "w": None},
        {"m": 14, "r": 2, "t1": None, "t2": None, "w": None, "t1_from": {"l": 1}},
        {"m": 15, "r": 2, "t1": 9, "t2": 16, "w": None},  # losers, no "p", no link
        {"m": 16, "r": 3, "t1": 1, "t2": 4, "w": None},
        {"m": 17, "r": 3, "t1": 2, "t2": 3, "w": None},
        {"m": 18, "r": 4, "p": 1, "w": None, "t1_from": {"w": 16}, "t2_from": {"w": 17}},
    ]


@pytest.mark.parametrize("losers_sent", [True, False])
def test_two_unlinked_rounds_leave_out_every_game_not_for_the_title(losers_sent: bool) -> None:
    raw = sixteen_teams(losers_sent=losers_sent)
    seed = {t: t - 1 for t in range(1, 17)}
    parsed = field_from_sleeper(raw, seed=seed, reseed=True, week_counts=(1, 1, 1, 1))
    assert parsed.field is not None
    assert (parsed.field.round_index, parsed.field.rounds) == (2, 4)
    assert parsed.field.games == (Game(1, 4), Game(2, 3))
    assert parsed.out == {t: 0 for t in range(9, 17)} | {t: 1 for t in range(5, 9)}
