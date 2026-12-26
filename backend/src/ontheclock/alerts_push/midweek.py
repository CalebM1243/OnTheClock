"""The Thursday to Saturday waiver message (issue #1882): when it is due and what it names
(docs/ALERTS.md). Pure: no I/O.

News between Wednesday's claims and Sunday (practice reports, Friday's game statuses, a
starter ruled out) is where competitive managers' pickups gain most on ours: they add the
fill-in as the news breaks. The Waivers tab shows the move whenever it is opened; this
tells the person when its first move is a player nobody has told them about this week.
Nothing was measured for it: no past season has the midweek numbers (issue #1883).
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime, timedelta

from ontheclock.alerts_push.evening import END, tonight
from ontheclock.alerts_push.sunday import waiver_lines
from ontheclock.api.waivers import WaiverAdvice
from ontheclock.waivers.addable import Add
from ontheclock.waivers.matchup import EASTERN, Slate

THURSDAY, FRIDAY, SATURDAY = 3, 4, 5
DAYS = frozenset({THURSDAY, FRIDAY, SATURDAY})
"""The evenings (Eastern) with a look: after Wednesday's run, before Sunday's alert."""
MONDAY = 0
TITLE = "Waivers: new since Wednesday"
LIVES = timedelta(hours=18)
"""A phone that is off gets the message until the next afternoon; by then the next
evening's look, or Sunday's alert, says what still stands."""


def midweek_end(slate: Slate, now: datetime, zone: str = "") -> datetime | None:
    """The end of this evening's window (the evening waiver message's own: 8:00 to 8:30 PM
    Eastern, or the half hour from 9 PM for a ``zone`` asleep then) when a look is due now,
    else ``None``: Thursday, Friday and Saturday only, and only while a game of the week
    has yet to start."""
    end = tonight(now, zone)
    if end is None or end.astimezone(EASTERN).weekday() not in DAYS:
        return None
    if not any(kickoff > now for kickoff in slate.kickoffs.values()):
        return None
    return end


def earlier_ends(end: datetime) -> list[datetime]:
    """The ends of this week's evening windows up to ``end``'s own, back to Monday: where
    the evening-before message and the earlier looks of this week keep what they said."""
    day = end.astimezone(EASTERN).date()
    back = (day.weekday() - MONDAY) % 7
    return [datetime.combine(day - timedelta(days=n), END, tzinfo=EASTERN) for n in range(back + 1)]


def answer_adds(advice: WaiverAdvice) -> frozenset[str]:
    """Every player the Waivers answer says to add: what a message about it has told,
    named in its two lines or under "More on your Waivers tab"."""
    moves = {move.add.player_id for move in advice.moves}
    return frozenset(moves | {swap.add.player_id for swap in advice.streams})


def midweek_lines(advice: WaiverAdvice, told: Collection[str] = ()) -> list[str]:
    """What to say about one league; empty unless the answer's first move is news: for a
    player who can be added now (not one to claim, and not one whose state can't be
    told), who helps from this week, and who was in no waiver message of this week
    (``told``). The threshold is the Sunday alert's, the tab's own floor: a move is in the
    answer or it isn't. The words are the Sunday alert's, without the defense swap, which
    the evening and Sunday messages carry."""
    if not advice.moves:
        return []
    top = advice.moves[0]
    if top.addable != Add.NOW.value or top.from_next_week or top.add.player_id in told:
        return []
    # Each move assumes those above it, so with any line the first move is one of them.
    return waiver_lines(advice.model_copy(update={"streams": []}), told)
