"""The words for a move that only makes sense after one above it (issue #941). Pure.

The helper values each move on the roster the ones above it leave. A phone message names
the first two, so a second that depends on the first says so on the same line, or is left
out: never sent as if it stood alone.
"""

from __future__ import annotations

from collections.abc import Collection

from ontheclock.alerts_push.names import player_name
from ontheclock.alerts_push.words import stop
from ontheclock.api.waivers import WaiverMove


def span(move: WaiverMove, last_week: bool) -> str:
    """The weeks a move's points cover, as the pages say it."""
    if last_week or move.weeks == 1:
        return "this week"
    return "over the next weeks" if move.weeks is None else f"over the next {move.weeks} weeks"


def only_after(move: WaiverMove) -> str:
    """``"Only after you get C.J. Stroud."`` (the dropped player, when he starts this
    week: ``"... Stroud: until then you need Sam Darnold."``); empty for a move that
    stands on its own or an older answer without the field."""
    if not move.after:
        return ""
    text = f"Only after you get {_names([player_name(p) for p in move.after])}"
    if move.drop_starts and move.drop is not None:
        return stop(f"{text}: until then you need {player_name(move.drop)}")
    return stop(text)


def stands(move: WaiverMove, named: Collection[str]) -> bool:
    """Whether every move it depends on is among the ``named`` added players, so the
    line can say so."""
    return all(p.player_id in named for p in move.after)


def _names(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" and {names[-1]}"
