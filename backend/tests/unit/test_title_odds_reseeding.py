"""Sleeper's bracket of a reseeding league: its earlier rounds carry no links."""

from ontheclock.playoffodds.bracket import Game, field_from_sleeper

SEED = {t: t - 1 for t in range(1, 11)}


def six_teams(**semi_one: int) -> list[dict[str, object]]:
    """Week 15 is over: 3 beat 6, 4 beat 5; 1 and 2 had a bye."""
    return [
        {"m": 1, "r": 1, "t1": 3, "t2": 6, "w": 3, "l": 6},
        {"m": 2, "r": 1, "t1": 4, "t2": 5, "w": 4, "l": 5},
        {"m": 3, "r": 2, "t1": 1, "t2": 4, "w": None, "l": None} | semi_one,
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
