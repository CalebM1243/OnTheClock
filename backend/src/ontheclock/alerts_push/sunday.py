"""The Sunday waiver alert: when it is due and its words (docs/ALERTS.md). Pure: no I/O.

The moves are the Waivers tab's own answer (:class:`~ontheclock.api.waivers.WaiverAdvice`),
so the two can't disagree. Only what can still be done is named: players who can be
added now and whose game hasn't started.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from ontheclock.alerts_push.names import player_name
from ontheclock.alerts_push.night import waking
from ontheclock.alerts_push.order import only_after, span, stands
from ontheclock.alerts_push.words import PICKUPS_LOCKED, stop
from ontheclock.api.waivers import WaiverAdvice, WaiverMove, WaiverStream
from ontheclock.waivers.addable import MONDAY, SUNDAY
from ontheclock.waivers.matchup import EASTERN, Slate

FIRST_MINUTES = 65
LAST_MINUTES = 30
"""The alert goes this long before the day's first kickoff at or after
:data:`EARLIEST_KICKOFF`: 11 AM Central in a normal week."""
EARLIEST_KICKOFF = time(12, 30)
"""Eastern: a London morning game doesn't count."""
UNCHECKED_MINUTES = 35
"""Leagues not read by this long before the kickoff are reported as not checked (the
last check in the window)."""
MOVES_NAMED = 2
"""The confirmed gain is from the first moves; more wouldn't fit a notification."""
CHECK = " Check that {name} isn't on waivers."
"""After a move or swap whose added player can't be told: the line names a drop too."""
UNCHECKED = "Couldn't check your waivers. Look before kickoff."


def sunday_kickoff(slate: Slate, now: datetime) -> datetime | None:
    """The kickoff the waiver alert is due for now, or ``None``."""
    today = now.astimezone(EASTERN)
    if today.weekday() != SUNDAY:
        return None
    afternoon = [
        k
        for k in slate.kickoffs.values()
        if (local := k.astimezone(EASTERN)).date() == today.date()
        and local.time() >= EARLIEST_KICKOFF
    ]
    if not afternoon:
        return None
    first = min(afternoon)
    early, late = timedelta(minutes=LAST_MINUTES), timedelta(minutes=FIRST_MINUTES)
    return first if early <= first - now <= late else None


LATE_WINDOW = timedelta(minutes=15)
"""A late look is sent in the 15 minutes up to its time."""


@dataclass(frozen=True)
class LateLook:
    """One of the three extra looks (issue #747): what it is called and when it ends."""

    end: datetime
    title: str


LATE_LOOKS = (
    (SUNDAY, time(15, 45), "Waivers before the late games"),
    (SUNDAY, time(19, 30), "Waivers before tonight's game"),
    (MONDAY, time(19, 0), "Waivers before Monday's game"),
)
"""Weekday and Eastern time of each look, with its notification title."""


def late_look(slate: Slate, now: datetime) -> LateLook | None:
    """The late look that is due now, or ``None``: only inside its window, and only if
    a game of the week still kicks off later the same day (Eastern)."""
    today = now.astimezone(EASTERN)
    for weekday, clock, title in LATE_LOOKS:
        end = datetime.combine(today.date(), clock, tzinfo=EASTERN)
        if today.weekday() != weekday or not end - LATE_WINDOW <= now <= end:
            continue
        later = any(
            k > now and k.astimezone(EASTERN).date() == today.date()
            for k in slate.kickoffs.values()
        )
        return LateLook(end, title) if later else None
    return None


SATURDAY = 5
SATURDAY_FROM = time(20, 0)
SATURDAY_UNTIL = time(20, 30)
"""Eastern: the Saturday evening lineup message goes at the first check from 8:00 to
8:30 PM, when the final Sunday injury reports are out (issue #789)."""


@dataclass(frozen=True)
class SaturdayLook:
    """The Saturday message due now: when its window ends, and the first Sunday kickoff
    still ahead, which names it in the sent records."""

    end: datetime
    kickoff: datetime


def saturday_look(slate: Slate, now: datetime, zone: str = "") -> SaturdayLook | None:
    """The Saturday evening message due now, or ``None``: inside 8:00 to 8:30 PM Eastern
    on a Saturday (or the half hour from 9 PM before it, for a person whose ``zone`` has
    that window in their night), and only if a game of the week on the next day (Eastern)
    hasn't started."""
    today = now.astimezone(EASTERN).date()
    for day in (today, today + timedelta(days=1)):
        start = datetime.combine(day, SATURDAY_FROM, tzinfo=EASTERN)
        end = datetime.combine(day, SATURDAY_UNTIL, tzinfo=EASTERN)
        opens, closes = waking(start, end, zone)
        if day.weekday() != SATURDAY or not opens <= now <= closes:
            continue
        sunday = day + timedelta(days=1)
        ahead = [
            k for k in slate.kickoffs.values() if k > now and k.astimezone(EASTERN).date() == sunday
        ]
        return SaturdayLook(end, min(ahead)) if ahead else None
    return None


def _move(move: WaiverMove, last_week: bool = False) -> str:
    text = f"add {player_name(move.add)}"
    if move.drop is not None:
        text += f", drop {player_name(move.drop)}"
    elif move.to_ir is not None:
        text += f", move {player_name(move.to_ir)} to IR"
    text = f"{text[0].upper()}{text[1:]} (+{move.gain:.1f} {span(move, last_week)})."
    note = only_after(move)
    return f"{text} {note}" if note else text


def _stream(swap: WaiverStream) -> str:
    text = f"Defense this week: add {player_name(swap.add)}"
    if swap.drop is not None:
        return stop(f"{text}, drop {player_name(swap.drop)}")
    return f"{text}, drop someone to make room." if swap.needs_drop else stop(text)


def waiver_lines(advice: WaiverAdvice, told: Collection[str] = ()) -> list[str]:
    """What to say about one league; empty when there is nothing to do now. ``told``: players
    this account was already told to add, left out unless a later move named needs one."""
    chopped = advice.guillotine
    if chopped is not None and (chopped.you_are_out or chopped.over):
        return []
    # A guillotine team is only told of players it can certainly add.
    open_ = ("now",) if chopped is not None else ("now", "unknown")
    moves: list[WaiverMove] = []
    named: set[str] = set()
    for move in advice.moves[:MOVES_NAMED]:
        # Each move assumes those above it, so stop at the first that can't be made.
        if move.addable not in open_ or move.from_next_week or not stands(move, named):
            break
        named.add(move.add.player_id)
        moves.append(move)
    needed: set[str] = set()
    lines: list[str] = []
    for move in reversed(moves):
        if move.add.player_id in told and move.add.player_id not in needed:
            continue
        needed.update(p.player_id for p in move.after)
        caution = CHECK.format(name=player_name(move.add)) if move.addable == "unknown" else ""
        lines.insert(0, _move(move, advice.last_week) + caution)
    swap = next((s for s in advice.streams if s.addable in open_), None)
    if swap is not None and swap.add.player_id not in told:
        caution = CHECK.format(name=player_name(swap.add)) if swap.addable == "unknown" else ""
        lines.append(_stream(swap) + caution)
    if lines and advice.ir_returns:
        lines.insert(0, f"First move {advice.ir_returns[0].player.name} out of IR.")
    if lines and advice.over_roster is not None:
        lines.insert(0, PICKUPS_LOCKED)
    return lines
