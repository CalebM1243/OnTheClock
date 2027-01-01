"""The check every model-written recap text passes before anybody sees it (docs/STORY.md,
"Written by Claude").

The model never sees a team's or a player's name: it writes tokens (``[T4]``, ``[P2]``) that
the server fills in afterwards. So a text is held to three things here:

* every token is one of this game's (or this week's) teams and players;
* every number, in digits or in words, is one of their facts;
* no word for something the facts don't hold (a day, the weather, an injury, a play, a
  quote), none that mocks a person, and no capitalised name of its own.

What it cannot catch: a claim made of ordinary words only ("nobody saw it coming"), and an
invented name that opens a sentence. The prompt forbids both.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from decimal import Decimal

TOKEN = re.compile(r"\[[TP]\d{1,3}\]")
_NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
_WORD = re.compile("[A-Za-z]+(?:['\u2019][A-Za-z]+)?")
_SENTENCE_END = re.compile(r"[.?:\n]\s*$")


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


_UNITS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen"
)
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety"
NUMBER_WORDS = {word: value for value, word in enumerate(_UNITS.split())} | {
    word: 10 * (i + 2) for i, word in enumerate(_TENS.split())
}
ALWAYS_FINE = frozenset({0, 1})
""""One swap away" and "zero doubt" say nothing that a fact has to back."""
VAGUE_AMOUNTS = _words("dozen dozens hundred hundreds thousand thousands half twice")
"""Amounts the facts never state in these words."""
INVENTED = _words(
    """monday tuesday wednesday thursday friday saturday sunday yesterday tonight morning
    afternoon evening night midnight weather rain rained snow snowed wind windy injury
    injuries injured hurt concussion surgery suspended suspension touchdown touchdowns
    yard yards yardage interception interceptions fumble fumbled catch catches sack sacks
    quarter halftime overtime kickoff primetime said says quoted tweeted texted"""
)
"""Days, times, weather, injuries, plays and quotes: the facts hold none of them."""
UNKIND = _words(
    """stupid idiot idiots idiotic moron dumb ugly fat obese loser losers pathetic worthless
    clueless brainless crazy insane lame dad mom wife husband girlfriend boyfriend divorce
    poor rich salary drunk drugs sick disease god jesus damn hell crap ass shit fuck
    fucking bitch bastard sexy"""
)
"""Nothing about looks, wits, family, money, health or belief, and no profanity."""
PLAIN_CAPITALS = _words("I FAAB MVP QB RB WR TE K DEF Week Game")
_QUOTES = '"\u201c\u201d\u00ab\u00bb'


def allowed_number(value: Decimal | float | int) -> set[Decimal]:
    """The ways one fact may be written: as it is, to one decimal, or whole."""
    exact = Decimal(str(value))
    whole = exact.to_integral_value()
    return {exact, exact.quantize(Decimal("0.1")), whole, abs(exact), abs(whole)}


def faults(
    text: str, *, tokens: Collection[str], numbers: Collection[Decimal], limit: int
) -> list[str]:
    """Why ``text`` may not be shown, in words the model can act on (empty: it may)."""
    found: list[str] = []
    if not text.strip():
        return ["the text is empty"]
    if len(text) > limit:
        found.append(f"over {limit} characters")
    stray = sorted({t for t in TOKEN.findall(text) if t not in tokens})
    found += [f"{t} is not in this game's facts" for t in stray]
    bare = TOKEN.sub(" it ", text)
    if "[" in bare or "]" in bare:
        found.append("a square bracket that is not a token")
    if any(mark in bare for mark in _QUOTES):
        found.append("a quotation: nobody said anything")
    found += _number_faults(bare, numbers)
    found += _word_faults(bare, numbers)
    return found


def _number_faults(bare: str, numbers: Collection[Decimal]) -> list[str]:
    return [
        f"the number {written} is not in the facts"
        for written in _NUMBER.findall(bare)
        if Decimal(written.replace(",", "")) not in numbers
    ]


def _word_faults(bare: str, numbers: Collection[Decimal]) -> list[str]:
    found: list[str] = []
    words = list(_WORD.finditer(bare))
    skip = False
    for i, match in enumerate(words):
        word = match.group()
        low = word.lower().replace("\u2019", "'").removesuffix("'s")
        if low in INVENTED:
            found.append(f"'{word}' says something the facts don't hold")
        elif low in UNKIND:
            found.append(f"'{word}' is about a person, or rude")
        elif low in VAGUE_AMOUNTS:
            found.append(f"'{word}' is not an amount from the facts")
        before = bare[: match.start()].rstrip(" '\u2019(")
        opens = not before or _SENTENCE_END.search(before) is not None
        if word[0].isupper() and not opens and word not in PLAIN_CAPITALS:
            found.append(f"'{word}' looks like a name that is not a token")
        if skip:
            skip = False
            continue
        value = NUMBER_WORDS.get(low)
        if value is None:
            continue
        after = words[i + 1].group().lower() if i + 1 < len(words) else ""
        if value >= 20 and 0 < NUMBER_WORDS.get(after, 0) < 10:
            value, skip = value + NUMBER_WORDS[after], True
        if value not in ALWAYS_FINE and Decimal(value) not in numbers:
            found.append(f"the number '{word}' is not in the facts")
    return found


__all__ = ["TOKEN", "allowed_number", "faults"]
