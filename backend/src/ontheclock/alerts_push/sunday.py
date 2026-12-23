"""The Sunday waiver alert: when it is due and its words (docs/ALERTS.md). Pure: no I/O.

The moves are the Waivers tab's own answer (:class:`~ontheclock.api.waivers.WaiverAdvice`),
so the two can't disagree. Only what can still be done is named: players who can be
added now and whose game hasn't started.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from ontheclock.api.waivers import WaiverAdvice, WaiverMove, WaiverStream
from ontheclock.waivers.addable import SUNDAY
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


def _move(move: WaiverMove) -> str:
    text = f"add {move.add.name}"
    if move.drop is not None:
        text += f", drop {move.drop.name}"
    elif move.to_ir is not None:
        text += f", move {move.to_ir.name} to IR"
    return f"{text[0].upper()}{text[1:]} (+{move.gain:.1f} over the next weeks)."


def _stream(swap: WaiverStream) -> str:
    text = f"Defense this week: add {swap.add.name}"
    if swap.drop is not None:
        return f"{text}, drop {swap.drop.name}."
    return f"{text}, drop someone to make room." if swap.needs_drop else f"{text}."


def waiver_lines(advice: WaiverAdvice) -> list[str]:
    """What to say about one league; empty when there is nothing to do now."""
    chopped = advice.guillotine
    if chopped is not None and (chopped.you_are_out or chopped.over):
        return []
    # A guillotine team is only told of players it can certainly add.
    open_ = ("now",) if chopped is not None else ("now", "unknown")
    lines: list[str] = []
    for move in advice.moves[:MOVES_NAMED]:
        # Each move assumes those above it, so stop at the first that can't be made.
        if move.addable not in open_ or move.from_next_week:
            break
        caution = CHECK.format(name=move.add.name) if move.addable == "unknown" else ""
        lines.append(_move(move) + caution)
    swap = next((s for s in advice.streams if s.addable in open_), None)
    if swap is not None:
        caution = CHECK.format(name=swap.add.name) if swap.addable == "unknown" else ""
        lines.append(_stream(swap) + caution)
    if lines and advice.ir_returns:
        lines.insert(0, f"First move {advice.ir_returns[0].player.name} out of IR.")
    return lines
