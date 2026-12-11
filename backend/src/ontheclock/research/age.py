"""A player's age, worked out by the program and not by a model.

Judges were told to take a player's age from the notes "as they state it" and never
to work one out, because a slip in arithmetic makes a sound finding look wrong. But
notes mostly give a birth date and no age, so one judge refused to place a player on
the age curve at all while another, from the same notes, did the sum itself (the
noise run of 2026-12-11: -4% against no finding for one running back). Subtracting
two dates is the program's work. It reads the birth date the notes give, works out
the age on the day the season starts, and hands that to the judge and to the checker
as a given fact.

Only a birth date that the notes state once is used: two different dates in one set
of notes (a teammate's, a coach's, a misprint) leave the age unknown, and a judge
told it is unknown makes no adjustment for it.
"""

from __future__ import annotations

import re
from datetime import date

MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("january", "jan"),
            ("february", "feb"),
            ("march", "mar"),
            ("april", "apr"),
            ("may",),
            ("june", "jun"),
            ("july", "jul"),
            ("august", "aug"),
            ("september", "sep", "sept"),
            ("october", "oct"),
            ("november", "nov"),
            ("december", "dec"),
        ),
        start=1,
    )
    for name in names
}
SEASON_START = (9, 1)
"""Month and day on which a season is taken to start: the age that matters for a
draft is the age the player plays the season at."""
YOUNGEST, OLDEST = 18, 50
"""An age outside these is a misread date, not a player."""
MAX_NOTES_CHARS = 200_000

_WORDS = "|".join(sorted(MONTHS, key=len, reverse=True))
# What may stand between the word and the date: up to 60 characters of one sentence.
# A full stop ends it, except after "St", "Mt", "Ft", "Jr" or "Sr" ("born in St.
# Louis on ..."), and so does a line break, except straight after "Born:".
_GAP = r"(?:[^\n.;]|(?<=\b[SMF]t)\.|(?<=\b[JS]r)\.){0,60}?"
_BORN = r"\b(?:born|birth\s?date|date of birth|dob)\b(?::[ \t]*\n[ \t]*)?" + _GAP
_PATTERNS = (
    # born June 7, 1996 / born on Jun. 7 1996
    re.compile(
        _BORN
        + rf"\b(?P<month>{_WORDS})\.?\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<year>\d{{4}})\b",
        re.IGNORECASE,
    ),
    # born 7 June 1996
    re.compile(
        _BORN
        + rf"\b(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<month>{_WORDS})\.?,?\s+(?P<year>\d{{4}})\b",
        re.IGNORECASE,
    ),
    # born 1996-06-07
    re.compile(_BORN + r"\b(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})\b", re.IGNORECASE),
    # Birthdate 6/7/1996, DOB: 06/07/1996. American pages give month/day/year, and
    # the pages a gatherer reads about this league are American. Only straight after
    # a word for a date of birth: "born 6/7/1996" could be anyone's way of writing it.
    re.compile(
        r"\b(?:birth\s?date|date of birth|dob)\b:?[ \t]{0,3}"
        r"(?P<month>\d{1,2})/(?P<day>\d{1,2})/(?P<year>\d{4})\b",
        re.IGNORECASE,
    ),
)
_LINE = re.compile(r"^[ \t>*_-]*BORN:[^\n]{0,120}$", re.MULTILINE)
"""The gatherer's own line, whatever list or emphasis marks it put in front."""


def born_in_notes(text: str, season: str | None = None) -> date | None:
    """The one birth date the notes state, or ``None`` when they state none, state
    two that differ, or state one that is no date.

    The gatherer is asked for a line of its own, ``BORN: 1999-10-24 (outlet)``. Where
    the notes have such lines they alone are read: the rest of the notes may name
    other people's birthdays. Notes without one (older ones, or a gatherer that did
    not do as asked) are searched for a birth date in prose.

    With ``season``, a date that would make him an age no player is (his child's, his
    coach's) is passed over before the dates are counted, so that it neither becomes
    his nor makes his unknown. A teammate's date can still be taken for his when it
    is the only one in the notes: the Age line says which date was used, and the
    checker is told to object when the notes give the player another."""
    text = text[:MAX_NOTES_CHARS]
    lines = _LINE.findall(text)
    if lines:
        text = "\n".join(lines)
    found: set[date] = set()
    for pattern in _PATTERNS:
        for match in pattern.finditer(text):
            month = match["month"].lower()
            try:
                found.add(
                    date(
                        int(match["year"]),
                        MONTHS[month] if month in MONTHS else int(month),
                        int(match["day"]),
                    )
                )
            except ValueError:  # 31 June, month 13
                return None
    if season is not None:
        found = {one for one in found if age_at_season_start(one, season) is not None}
    return next(iter(found)) if len(found) == 1 else None


def season_start(season: str) -> date:
    return date(int(season), *SEASON_START)


def age_at_season_start(born: date, season: str) -> int | None:
    """Whole years on the day the season starts, or ``None`` for an age no player
    has (the date was misread, or is someone else's)."""
    start = season_start(season)
    age = start.year - born.year - ((start.month, start.day) < (born.month, born.day))
    return age if YOUNGEST <= age <= OLDEST else None


__all__ = ["SEASON_START", "age_at_season_start", "born_in_notes", "season_start"]
