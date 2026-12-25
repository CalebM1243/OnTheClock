"""Yahoo draft-room frames, read into typed objects.

A Yahoo draft room sends text frames, one message each, with the fields split by ``|``.
The frames below were recorded by others in hockey and basketball rooms; none has been
seen in a football room yet (issue #1133 records one), so every reader here is strict
about what it was told and lenient about what it wasn't: a frame that doesn't have the
shape described is :class:`Unknown`, never a guess, and one pick frame in a row that
can't be read marks the board stale (see :mod:`ontheclock.adapters.live_feed`).

========================  ========================================================
``R|1|2|...``             The team that owns every pick, in order, traded picks
                          included. Sent on entry and on each reconnect.
``P|1=6743,1,0|2=...``    Every pick so far: ``pick=player,team,cost``. Sent after ``R``.
``0|6|7519|6|D|0``        Pick 6: player 7519 to team 6, his roster slot, cost.
``D|7|7|30``              Pick 7 is on the clock: team 7, 30 seconds.
``C|12``                  Clock: seconds left.
``u|7|7|6728``            Pick 7 (team 7, player 6728) undone.
``r``                     Draft reset.
``H|S|30|0|0|2``          Status; the last field is 0 before, 1 during, 2 after.
``X|n`` then ``5|team``   Yahoo is about to pick for that team.
========================  ========================================================

Team ids are **not** draft positions in a real league, only in mocks: the order comes from
``R``. Nothing here reads an account: a line is only ever a draft room's public board.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

MAX_LINE_CHARS = 200_000
"""A line longer than this is refused unread. ``R`` and ``P`` list every pick of a draft
(a 14-team, 20-round league is 280 picks, a few KB); this leaves room for a very large one."""
MAX_PICKS_PER_FRAME = 5000
MAX_ID = 10**9

PICK_COMMANDS = frozenset({"0", "P", "R", "u"})
"""Frames that say who picked or who owns a pick: one we can't read means a change."""

FORWARDED = frozenset({"R", "P", "0", "D", "C", "u", "r", "H", "X", "5"})
"""The commands the extension forwards. Anything else is dropped unread."""


@dataclass(frozen=True, slots=True)
class Order:
    """``R``: the team that owns each pick, pick 1 first."""

    owners: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class PickRecord:
    pick_no: int
    player_id: int
    team_id: int
    cost: int


@dataclass(frozen=True, slots=True)
class Picks:
    """``P``: every pick made so far."""

    picks: tuple[PickRecord, ...]


@dataclass(frozen=True, slots=True)
class Pick:
    """``0``: one pick was made."""

    record: PickRecord
    slot: str


@dataclass(frozen=True, slots=True)
class OnClock:
    """``D``: a pick is on the clock."""

    pick_no: int
    team_id: int
    seconds: int


@dataclass(frozen=True, slots=True)
class Tick:
    """``C``: seconds left on the clock."""

    seconds: int


@dataclass(frozen=True, slots=True)
class Undone:
    """``u``: a pick was taken back."""

    pick_no: int
    team_id: int
    player_id: int


@dataclass(frozen=True, slots=True)
class Reset:
    """``r``: the draft was reset."""


@dataclass(frozen=True, slots=True)
class Status:
    """``H|S|...``: 0 before the draft, 1 during, 2 finished."""

    value: int


@dataclass(frozen=True, slots=True)
class Autopick:
    """``X`` / ``5``: Yahoo picks for a team (``5|team``)."""

    team_id: int | None


@dataclass(frozen=True, slots=True)
class Unknown:
    """A frame that is not one of the above, or not shaped as described."""

    command: str


Frame = Order | Picks | Pick | OnClock | Tick | Undone | Reset | Status | Autopick | Unknown


def command_of(line: str) -> str:
    """The frame's kind: its text up to the first ``|`` (at most 8 characters read)."""
    return line.lstrip()[:8].split("|", 1)[0]


def _num(text: str) -> int | None:
    text = text.strip()
    if not text.isdecimal() or len(text) > 12:
        return None
    value = int(text)
    return value if value <= MAX_ID else None


def _nums(parts: list[str]) -> list[int] | None:
    out = [_num(p) for p in parts]
    return None if any(n is None for n in out) else [n for n in out if n is not None]


def _record(text: str) -> PickRecord | None:
    """``pick=player,team,cost``."""
    left, sep, right = text.partition("=")
    fields = right.split(",")
    if not sep or len(fields) != 3:
        return None
    numbers = _nums([left, *fields])
    if numbers is None or numbers[0] < 1 or numbers[1] < 1:
        return None
    return PickRecord(numbers[0], numbers[1], numbers[2], numbers[3])


def parse_line(line: str) -> Frame:
    """One line as a frame. Never raises."""
    if not isinstance(line, str) or len(line) > MAX_LINE_CHARS:
        return Unknown("")
    parts = line.strip().split("|")
    command = parts[0][:8]
    rest = parts[1:]
    try:
        return _parse(command, rest)
    except (ValueError, IndexError):  # pragma: no cover - the readers check their input
        return Unknown(command)


def _positive(numbers: list[int] | None, count: int) -> list[int] | None:
    """``numbers`` when its first ``count`` are all 1 or more."""
    if numbers is None or any(n < 1 for n in numbers[:count]):
        return None
    return numbers


def _order(rest: list[str]) -> Frame | None:
    owners = _nums(rest)
    if not owners or len(owners) > MAX_PICKS_PER_FRAME or min(owners) < 1:
        return None
    return Order(tuple(owners))


def _picks(rest: list[str]) -> Frame | None:
    if len(rest) > MAX_PICKS_PER_FRAME:
        return None
    records = [_record(item) for item in rest if item]
    if any(r is None for r in records):
        return None
    return Picks(tuple(r for r in records if r is not None))


def _one_pick(rest: list[str]) -> Frame | None:
    if len(rest) != 5:
        return None
    numbers = _positive(_nums([rest[0], rest[1], rest[2], rest[4]]), 3)
    if numbers is None:
        return None
    return Pick(PickRecord(numbers[0], numbers[1], numbers[2], numbers[3]), rest[3][:8])


def _on_clock(rest: list[str]) -> Frame | None:
    numbers = _positive(_nums(rest) if len(rest) == 3 else None, 2)
    return None if numbers is None else OnClock(numbers[0], numbers[1], numbers[2])


def _tick(rest: list[str]) -> Frame | None:
    numbers = _nums(rest) if len(rest) == 1 else None
    return None if numbers is None else Tick(numbers[0])


def _undone(rest: list[str]) -> Frame | None:
    numbers = _positive(_nums(rest) if len(rest) == 3 else None, 3)
    return None if numbers is None else Undone(numbers[0], numbers[1], numbers[2])


def _status(rest: list[str]) -> Frame | None:
    if len(rest) >= 2 and rest[0] == "S":
        value = _num(rest[-1])
        if value in (0, 1, 2):
            return Status(value)
    return None


def _autopick_on(rest: list[str]) -> Frame | None:
    numbers = _nums(rest) if len(rest) == 1 else None
    return Autopick(numbers[0]) if numbers else None


_READERS: dict[str, Callable[[list[str]], Frame | None]] = {
    "R": _order,
    "P": _picks,
    "0": _one_pick,
    "D": _on_clock,
    "C": _tick,
    "u": _undone,
    "r": lambda _rest: Reset(),
    "H": _status,
    "X": lambda _rest: Autopick(None),
    "5": _autopick_on,
}


def _parse(command: str, rest: list[str]) -> Frame:
    read = _READERS.get(command)
    frame = None if read is None else read(rest)
    return Unknown(command) if frame is None else frame
