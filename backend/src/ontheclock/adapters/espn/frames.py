"""The ESPN draft room's websocket messages, read without trusting them.

ESPN's draft room talks to ``wss://fantasydraft.espn.com/...`` in plain text, one
space-separated command per line. The browser extension listens to that socket inside
the page (it never sends on it) and forwards the lines it may forward. This module
turns one line into one :data:`Frame`. Nothing here raises: a line it can't read
becomes :class:`Unknown`, so a change to ESPN's protocol shows up as a count instead
of a crash.

What other open-source projects saw on this socket (none of it is documented by ESPN,
and none of it has been checked by us in a live room yet):

========================================  ============================================
``SELECTED <team> <player> <slot> [m]``    A pick: the team, ESPN's player id (team
                                           defenses are negative, ``-16008``), the
                                           roster slot it was filed under, and on some
                                           lines the picker's member id.
``SELECTING <team> <millis>``              That team is on the clock.
``CLOCK <n> <millis> [team]``              A clock tick.
``STATE <n>``                              ``1`` once the draft is running.
``AUTODRAFT <team> <true|false>``          Autopick switched on or off for a team.
``AUTOSUGGEST <player>``                   ESPN's suggestion to *this* user. Not a pick.
``INIT <base64>``                          The room's state on join: every pick so far
                                           as fixed-width binary records.
``TOKEN``, ``JOINED``, ``LEFT``            Session and membership lines. They carry the
                                           user's SWID and a join code, so the
                                           extension never forwards them, and this
                                           module refuses them if they arrive anyway.
``PING``/``PONG``, ``DRAFT_LIST``, ...     Housekeeping.
========================================  ============================================
"""

from __future__ import annotations

import base64
import binascii
import re
import struct
from dataclasses import dataclass

MAX_LINE_CHARS = 262_144
"""Longest line read. An INIT for a 20-round, 16-team draft is well under 64 KB; this
only bounds what a client can make the server decode."""

MAX_TEAM_ID = 64
"""ESPN team ids are small (1 to the league size, with gaps after teams leave)."""

FORWARDED = frozenset({"SELECTED", "SELECTING", "CLOCK", "STATE", "AUTODRAFT", "INIT"})
"""The commands the extension forwards and the server reads. Everything else stays in
the browser."""

SECRET = frozenset({"TOKEN", "JOINED", "LEFT"})
"""Commands that carry the user's account id or a join code."""

_INT = re.compile(r"^-?\d{1,12}$")
_BASE64_JUNK = re.compile(r"[^A-Za-z0-9+/]")


# --------------------------------------------------------------------------- frames


@dataclass(frozen=True, slots=True)
class Selected:
    """A pick was made."""

    team_id: int
    player_id: int
    lineup_slot_id: int | None


@dataclass(frozen=True, slots=True)
class Selecting:
    """A team is on the clock."""

    team_id: int
    millis: int | None


@dataclass(frozen=True, slots=True)
class Clock:
    """A clock tick, ``CLOCK <phase> <millis> [team]``. What the first number means is
    not known (a bare ``CLOCK 4`` was seen after a draft ended); one project reads the
    team on the clock from the fourth word. Shown, never relied on."""

    phase: int | None
    millis: int | None
    team_id: int | None


@dataclass(frozen=True, slots=True)
class State:
    value: int


@dataclass(frozen=True, slots=True)
class Autodraft:
    team_id: int
    on: bool


@dataclass(frozen=True, slots=True)
class InitPick:
    pick_no: int
    team_id: int
    player_id: int


@dataclass(frozen=True, slots=True)
class Init:
    """The room's state on join. ``picks`` is empty when no pick table was found in
    it (a draft that has not started, or a layout we don't know)."""

    picks: tuple[InitPick, ...]


@dataclass(frozen=True, slots=True)
class Ignored:
    """A command we know and have no use for (housekeeping, or one that must not be
    read: see :data:`SECRET`)."""

    command: str


@dataclass(frozen=True, slots=True)
class Unknown:
    """A line we could not read. ``command`` is its first word, cut short, so it can
    be counted and logged without quoting the rest of the line."""

    command: str


Frame = Selected | Selecting | Clock | State | Autodraft | Init | Ignored | Unknown


def is_player_id(value: int) -> bool:
    """ESPN player ids are positive; team defenses are negative (``-16000 - team``).
    ``-1`` and ``0`` mean "no player"."""
    return value > 0 or value < -1


def _int(text: str) -> int | None:
    return int(text) if _INT.fullmatch(text) else None


def _team(text: str) -> int | None:
    value = _int(text)
    return value if value is not None and 1 <= value <= MAX_TEAM_ID else None


def _command(word: str) -> str:
    cleaned = "".join(ch for ch in word[:24] if ch.isalnum() or ch == "_")
    return cleaned.upper() or "?"


def parse_line(line: str, *, league_id: int | None = None) -> Frame:
    """One line from the draft socket as a frame. Never raises.

    ``league_id`` helps find the pick table in an INIT (see :func:`decode_init`)."""
    if not isinstance(line, str) or len(line) > MAX_LINE_CHARS:
        return Unknown("?")
    parts = line.strip().split()
    if not parts:
        return Unknown("?")
    command = _command(parts[0])
    args = parts[1:]
    if command in SECRET:
        return Ignored(command)
    if command == "SELECTED":
        if len(args) < 2:
            return Unknown(command)
        team, player = _team(args[0]), _int(args[1])
        if team is None or player is None or not is_player_id(player):
            return Unknown(command)
        slot = _int(args[2]) if len(args) > 2 else None
        return Selected(team, player, slot)
    if command == "SELECTING":
        if not args or (team := _team(args[0])) is None:
            return Unknown(command)
        return Selecting(team, _int(args[1]) if len(args) > 1 else None)
    if command == "CLOCK":
        return Clock(
            _int(args[0]) if args else None,
            _int(args[1]) if len(args) > 1 else None,
            _team(args[2]) if len(args) > 2 else None,
        )
    if command == "STATE":
        value = _int(args[0]) if args else None
        return State(value) if value is not None else Unknown(command)
    if command == "AUTODRAFT":
        if len(args) < 2 or (team := _team(args[0])) is None:
            return Unknown(command)
        flag = args[1].lower()
        if flag not in ("true", "false"):
            return Unknown(command)
        return Autodraft(team, flag == "true")
    if command == "INIT":
        if not args:
            return Init(())
        return Init(decode_init(args[0], league_id=league_id))
    if command in ("PING", "PONG", "AUTOSUGGEST", "DRAFT_LIST", "ERROR"):
        return Ignored(command)
    return Unknown(command)


# ----------------------------------------------------------------------------- INIT

_MIN_STRIDE = 16
_MAX_STRIDE = 96
_MAX_DECODED_BYTES = 65_536
"""An INIT of a 20-round, 16-team draft is under 20 KB of binary."""
_MAX_STARTS = 64
"""Places where a table might start that are looked at, at most."""
_MAX_READS = 50_000
"""Records read while looking, at most: whatever a payload holds, decoding it is
bounded work."""


def _b64(blob: str) -> bytes:
    """ESPN pads the blob with characters that are not base64 (``#`` was seen), so
    keep the base64 alphabet only and decode what is whole."""
    cleaned = _BASE64_JUNK.sub("", blob[: _MAX_DECODED_BYTES * 2])
    cleaned = cleaned[: len(cleaned) // 4 * 4]
    try:
        return base64.b64decode(cleaned, validate=True)[:_MAX_DECODED_BYTES]
    except (binascii.Error, ValueError):
        return b""


def _record(raw: bytes, position: int) -> tuple[int, int, int] | None:
    """``(team, pick number, player)`` read at ``position``, if it could be a pick."""
    if position < 0 or position + 12 > len(raw):
        return None
    team, pick_no, player = struct.unpack_from(">iii", raw, position)
    if not 1 <= team <= MAX_TEAM_ID or not is_player_id(player) or pick_no < 1:
        return None
    return team, pick_no, player


def _league_before(raw: bytes, position: int, league_id: int) -> bool:
    return position >= 4 and struct.unpack_from(">i", raw, position - 4)[0] == league_id


def decode_init(blob: str, *, league_id: int | None = None) -> tuple[InitPick, ...]:
    """The picks in an INIT payload, in pick order; empty if none can be found.

    Two projects that read it agree on this much: the payload holds a table of
    fixed-width records, one per pick made, each starting with big-endian 32-bit
    integers ``league id, team id, overall pick, player id`` (one of them reads from
    the team id on, and so saw ``team, pick, player, slot``). They disagree on the
    record width (45 bytes in one live draft), so it is found, not assumed:

    * a record is a place where three integers read as a team id, the overall pick
      number and a player id that could be real;
    * the table is the longest run of such records at one fixed distance from each
      other whose pick numbers count up from 1;
    * a run whose records are each preceded by the league's id wins over any run that
      is not, so a stray ``1`` in unrelated bytes can't capture the parse.

    A run of one record is believed only if nothing longer was found (a draft one pick
    old). Picks after the table's last record are not made yet. The work is bounded
    whatever the payload holds.
    """
    raw = _b64(blob)
    best: tuple[tuple[int, int], tuple[InitPick, ...]] = ((0, 0), ())
    starts = 0
    reads = 0
    for offset in range(len(raw) - 11):
        first = _record(raw, offset)
        if first is None or first[1] != 1:
            continue
        starts += 1
        if starts > _MAX_STARTS:
            break
        anchored = league_id is not None and _league_before(raw, offset, league_id)
        lone = (int(anchored), 1)
        if lone > best[0]:
            best = (lone, (InitPick(1, first[0], first[2]),))
        for stride in range(_MIN_STRIDE, _MAX_STRIDE + 1):
            second = _record(raw, offset + stride)
            if second is None or second[1] != 2:
                continue
            run = _run(raw, offset, stride, league_id if anchored else None, _MAX_READS - reads)
            reads += len(run)
            score = (int(anchored), len(run))
            if score > best[0]:
                best = (score, run)
            if reads >= _MAX_READS:
                return best[1]
    return best[1]


def _run(
    raw: bytes, offset: int, stride: int, league_id: int | None, budget: int
) -> tuple[InitPick, ...]:
    picks: list[InitPick] = []
    position = offset
    while len(picks) < budget:
        record = _record(raw, position)
        if record is None or record[1] != len(picks) + 1:
            break
        if league_id is not None and not _league_before(raw, position, league_id):
            break
        picks.append(InitPick(record[1], record[0], record[2]))
        position += stride
    return tuple(picks)


def encode_init(
    picks: list[tuple[int, int]],
    *,
    league_id: int = 0,
    stride: int = 45,
    lead: bytes = b"\x00" * 7,
    tail: bytes = b"\x00" * 20,
) -> str:
    """An INIT payload holding ``picks`` (team id, player id) in the layout
    :func:`decode_init` reads. For tests and the local replay tool; ESPN's real payload
    has more in it than this."""
    if stride < 16:
        raise ValueError("stride must be at least 16")
    body = bytearray(lead)
    for number, (team, player) in enumerate(picks, start=1):
        record = struct.pack(">iiiii", league_id, team, number, player, 20)
        body += record + b"\x00" * (stride - len(record)) if stride >= 20 else record[:stride]
    body += tail
    return base64.b64encode(bytes(body)).decode()
