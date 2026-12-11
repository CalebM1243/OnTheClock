"""A player's age is worked out by the program from the birth date in the notes."""

from __future__ import annotations

from datetime import date

import pytest

from ontheclock.research.age import age_at_season_start, born_in_notes, season_start


@pytest.mark.parametrize(
    ("text", "born"),
    [
        ("Born June 7, 1996, per a made-up page.", date(1996, 6, 7)),
        ("He was born on Oct. 24 1999 (made-up page).", date(1999, 10, 24)),
        ("born September 25th, 1999", date(1999, 9, 25)),
        ("Born 7 June 1996 in a made-up town.", date(1996, 6, 7)),
        ("BORN: 2002-03-20", date(2002, 3, 20)),
        ("Date of birth: March 1, 2000", date(2000, 3, 1)),
        ("Birthdate: Sept 3, 2001", date(2001, 9, 3)),
        # The same date said twice, in two ways, is one date.
        ("Born June 7, 1996. Elsewhere: born 1996-06-07.", date(1996, 6, 7)),
    ],
)
def test_a_birth_date_the_notes_state_is_read(text: str, born: date) -> None:
    assert born_in_notes(f"ROLE\nMade-up lines.\n{text}\nMore made-up lines.") == born


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Nothing about when he was born.",
        "He is 27 years old.",  # an age is not a birth date, and is not turned into one
        "Born in 1996.",  # no day
        "Born June 7, 1996. His backup was born March 2, 2001.",  # two dates: whose?
        "Born June 31, 1996.",  # no such day
        "born 1996-13-07",
        "He signed on June 7, 1996.",  # a date, but not of a birth
        "Born a leader. The trade came on June 7, 2024, and then more was said.",
    ],
)
def test_no_birth_date_is_made_up(text: str) -> None:
    assert born_in_notes(text) is None


def test_a_date_far_from_the_word_born_is_not_taken_for_a_birth_date() -> None:
    far = "Born" + " and raised in a made-up town with a long name" * 3 + " June 7, 1996"
    assert born_in_notes(far) is None
    # Nor one in the next sentence or on the next line.
    assert born_in_notes("He was born. On June 7, 1996, something else happened.") is None
    assert born_in_notes("Born\nJune 7, 1996") is None


def test_the_age_is_the_one_he_starts_the_season_at() -> None:
    assert season_start("2027") == date(2027, 9, 1)
    assert age_at_season_start(date(1999, 8, 31), "2027") == 28
    assert age_at_season_start(date(1999, 9, 1), "2027") == 28  # his birthday
    assert age_at_season_start(date(1999, 9, 2), "2027") == 27
    assert age_at_season_start(date(2000, 2, 29), "2027") == 27


@pytest.mark.parametrize("born", [date(2015, 1, 1), date(2027, 12, 1), date(1960, 1, 1)])
def test_an_age_no_player_has_is_no_age(born: date) -> None:
    assert age_at_season_start(born, "2027") is None


def test_a_very_long_text_is_read_in_bounded_time() -> None:
    text = ("born " * 50_000) + "Born June 7, 1996."
    assert born_in_notes(text) in {None, date(1996, 6, 7)}


def test_the_gatherers_own_line_is_read_before_anything_else() -> None:
    notes = (
        "AGE AND CONTRACT\n"
        "BORN: 1999-10-24 (a made-up statistics page)\n"
        "His backup was born March 2, 2001, the same page says.\n"
    )
    assert born_in_notes(notes) == date(1999, 10, 24)
    # Whatever list or emphasis marks the model put round it.
    assert born_in_notes("- **BORN: 1999-10-24** (made-up page)") == date(1999, 10, 24)
    assert born_in_notes("> BORN: 1999-10-24") == date(1999, 10, 24)


def test_a_gatherer_that_found_no_birth_date_is_taken_at_its_word() -> None:
    assert born_in_notes("BORN: not found") is None
    # Even if a date of birth turns up in the prose: whose it is, nobody checked.
    assert born_in_notes("BORN: not found\nA teammate was born June 7, 1996.") is None
    # Two lines that differ are no answer, and a line that is no date is none.
    assert born_in_notes("BORN: 1999-10-24\nBORN: 1999-10-25") is None
    assert born_in_notes("BORN: 1999-13-45") is None
    assert born_in_notes("BORN: October 1999") is None


@pytest.mark.parametrize(
    ("text", "born"),
    [
        ("Birthdate 6/7/1996 (30)", date(1996, 6, 7)),  # month first, as American pages do
        ("DOB: 06/07/1996", date(1996, 6, 7)),
        ("Born:\nJune 7, 1996", date(1996, 6, 7)),
        ("born in St. Louis on June 7, 1996", date(1996, 6, 7)),
        ("Born to a made-up family in Ft. Worth, Jr. by name, on June 7, 1996", date(1996, 6, 7)),
    ],
)
def test_more_ways_pages_write_a_birth_date(text: str, born: date) -> None:
    assert born_in_notes(text) == born


def test_a_slashed_date_is_read_only_after_a_word_for_a_date_of_birth() -> None:
    assert born_in_notes("born 6/7/1996") is None
    assert born_in_notes("The game of 6/7/2026. Birthdate unknown.") is None
    assert born_in_notes("DOB: 13/40/1996") is None


def test_a_date_that_is_no_players_is_passed_over_before_dates_are_counted() -> None:
    notes = "Born June 7, 1996. His son was born March 3, 2025. His coach was born May 1, 1958."
    # Without the season nobody can say which is impossible: three dates, no answer.
    assert born_in_notes(notes) is None
    assert born_in_notes(notes, "2027") == date(1996, 6, 7)
    # Two that could both be a player's are still no answer.
    two = "Born June 7, 1996. A teammate was born March 3, 2003."
    assert born_in_notes(two, "2027") is None
    # And a lone impossible date is nobody's.
    assert born_in_notes("His son was born March 3, 2025.", "2027") is None


@pytest.mark.parametrize(
    "hostile",
    ["born " * 40_000, "born St." * 25_000, "Born:\n" * 30_000, "dob: " + "1/" * 90_000],
)
def test_hostile_notes_are_read_in_bounded_time(hostile: str) -> None:
    assert born_in_notes(hostile, "2027") is None
