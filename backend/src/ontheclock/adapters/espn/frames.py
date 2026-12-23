"""The ESPN draft room's websocket messages, read without trusting them.

ESPN's draft room talks to ``wss://fantasydraft.espn.com/...`` in plain text, one
space-separated command per line. The browser extension listens to that socket inside
the page (it never sends on it) and forwards the lines it may forward. This module
turns one line into one :data:`Frame`. Nothing here raises: a line it can't read
becomes :class:`Unknown`, so a change to ESPN's protocol shows up as a count instead
of a crash.

What a real room sent (a 12-team public ESPN mock, December 2026, socket
``wss://fantasydraft.espn.com/game-1/league-<id>/JOIN``), checked against the board:

========================================  ============================================
``SELECTED <team> <player> <n> [m]``       A pick: the team, ESPN's player id (team
                                           defenses are negative, ``-16008``), a small
                                           number (1 to 16; every D/ST had 8, so it
                                           is not ESPN's lineup slot id; not read),
                                           and on the user's own picks their SWID.
``SELECTING <team> <millis>``              That team is on the clock (the pick timer,
                                           ``30000``). Sent right after each pick.
``CLOCK <phase> <millis> [team]``          A clock tick every five seconds: phase ``0``
                                           counts down to the start, ``6`` is a pick
                                           clock with the team on it.
``STATE <n>``                              ``1`` once the draft is running, ``2``
                                           when it is over (then ``CLOCK 4`` ticks).
``AUTODRAFT <team> <true|false>``          Autopick for a team (the user's own on join).
``AUTOSUGGEST <player>``                   ESPN's suggestion to *this* user. Not a pick.
``INIT <base64> <#...>``                   The room's state on join, then 2,048 ``#``.
                                           See :func:`decode_init`.
``TOKEN``, ``JOINED``, ``LEFT``            Session and membership lines. They carry the
                                           user's SWID and a join code, so the
                                           extension never forwards them, and this
                                           module refuses them if they arrive anyway.
``PING``/``PONG``                          Keep-alive, every 15 seconds.
========================================  ============================================

An auction ("salary cap") room, recorded in a public 8-team PPR mock in December 2026,
sends no ``SELECTED``. Instead:

========================================  ============================================
``NOMINATION <team> <millis>``             That team is choosing whom to put up.
``BID <team> <player> <amount> <total>     A bid (the nomination is the first one, at
<millis>``                                 $1 or more): the team, the player up, the
                                           bid in dollars, the bid timer's length and
                                           what is left of it.
``SOLD <team> <player> <slot> <price>      A sale: who won, the player, a lineup slot
<n>``                                      (not read), and the price in dollars.
``CLOCK 2 <millis> <team> <player>         The bid clock: the team holding the high
<amount>``                                 bid, the player and the bid.
========================================  ============================================

ESPN's read API lists no picks while a draft runs (``mDraftDetail`` shows every pick
empty until the end), so these lines are the only live source.
"""

from __future__ import annotations

import base64
import binascii
import re
import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import pairwise

MAX_LINE_CHARS = 262_144
"""Longest line read. An INIT for a 20-round, 16-team draft is well under 64 KB; this
only bounds what a client can make the server decode."""

MAX_TEAM_ID = 64
"""ESPN team ids are small (1 to the league size, with gaps after teams leave)."""

MAX_PRICE = 100_000
"""Far above any auction budget (ESPN's default is $200): a bid or price past it is
not read."""

MAX_MILLIS = 86_400_000
"""A day: no clock in a draft room runs longer."""

FORWARDED = frozenset(
    {"SELECTED", "SELECTING", "CLOCK", "STATE", "AUTODRAFT", "INIT", "NOMINATION", "BID", "SOLD"}
)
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
    team on the clock from the fourth word. In an auction the board reads it in two
    places: the bid clock (phase ``2``) and the nomination clock (phase ``1``), whose team
    is the one choosing whom to put up; in a snake draft it is shown, never relied on."""

    phase: int | None
    millis: int | None
    team_id: int | None
    player_id: int | None = None
    """In an auction's bid clock (phase ``2``): the player up."""
    amount: int | None = None
    """In an auction's bid clock: the high bid, held by ``team_id``."""


@dataclass(frozen=True, slots=True)
class Nomination:
    """Auction: a team is choosing whom to put up for bids."""

    team_id: int
    millis: int | None


@dataclass(frozen=True, slots=True)
class Bid:
    """Auction: a bid on the player up (the nomination is the first)."""

    team_id: int
    player_id: int
    amount: int
    millis_left: int | None
    """What is left of the bid timer when the room sent it."""


@dataclass(frozen=True, slots=True)
class Sold:
    """Auction: a player was won. Takes the place of ``SELECTED``."""

    team_id: int
    player_id: int
    price: int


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
    price: int | None = field(default=None, compare=False)
    """The word after the lineup slot: in an auction room, what the player sold for
    (``None`` when the record is too short or the word can't be a price). Read only
    for auctions, and not part of what makes two picks the same."""


@dataclass(frozen=True, slots=True)
class BoardPick:
    """One pick of the room's whole board: who owns it, and its player if made."""

    pick_no: int
    team_id: int
    player_id: int | None
    """``None`` for a pick not made yet."""
    price: int | None = field(default=None, compare=False)
    """As :attr:`InitPick.price`."""


@dataclass(frozen=True, slots=True)
class Init:
    """The room's state on join. ``picks`` is empty when no pick table was found in
    it (a draft that has not started, or a layout we don't know)."""

    picks: tuple[InitPick, ...]
    untyped: bool = False
    """The league id was known but no record was typed as a pick, so the picks (if
    any) come from the older, looser search: ESPN's layout may have changed."""
    board: tuple[BoardPick, ...] = ()
    """Every pick of the board, made or not, in pick order, when the room's typed pick
    table could be read whole (see :func:`read_board`); empty otherwise. It says who
    owns each pick (after trades, and in ESPN's keeper rounds, which do not snake) and
    holds picks made past the first empty one: kept players placed before the draft."""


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


Frame = (
    Selected
    | Selecting
    | Clock
    | State
    | Autodraft
    | Init
    | Nomination
    | Bid
    | Sold
    | Ignored
    | Unknown
)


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
    if command in SECRET or command in _IGNORED:
        return Ignored(command)
    if command == "INIT":
        if not args:
            return Init(())
        picks, untyped = read_init(args[0], league_id=league_id)
        board = read_board(args[0], league_id=league_id) if league_id is not None else ()
        return Init(picks, untyped, board)
    read = _READERS.get(command)
    frame = read(args) if read is not None else None
    return frame if frame is not None else Unknown(command)


_IGNORED = frozenset({"PING", "PONG", "AUTOSUGGEST", "DRAFT_LIST", "ERROR"})
"""Commands known and not read: housekeeping, and ESPN's suggestion to this user."""


def _nth(args: list[str], n: int, read: Callable[[str], int | None] = _int) -> int | None:
    """Word ``n`` after the command, read by ``read``; ``None`` if the line is shorter."""
    return read(args[n]) if len(args) > n else None


def _read_selected(args: list[str]) -> Frame | None:
    team, player = _nth(args, 0, _team), _nth(args, 1)
    if team is None or player is None or not is_player_id(player):
        return None
    return Selected(team, player, _nth(args, 2))


MIN_LIVE_PRICE = 1
"""ESPN's lowest bid is $1, so a bid or sale below it is not a reading we trust."""


def _price(text: str) -> int | None:
    value = _int(text)
    return value if value is not None and MIN_LIVE_PRICE <= value <= MAX_PRICE else None


def _millis(text: str) -> int | None:
    value = _int(text)
    return value if value is not None and 0 <= value <= MAX_MILLIS else None


def _read_nomination(args: list[str]) -> Frame | None:
    team = _nth(args, 0, _team)
    return Nomination(team, _nth(args, 1, _millis)) if team is not None else None


def _read_bid(args: list[str]) -> Frame | None:
    team, player, amount = _nth(args, 0, _team), _nth(args, 1), _nth(args, 2, _price)
    if team is None or player is None or not is_player_id(player) or amount is None:
        return None
    return Bid(team, player, amount, _nth(args, 4, _millis))


def _read_sold(args: list[str]) -> Frame | None:
    team, player, price = _nth(args, 0, _team), _nth(args, 1), _nth(args, 3, _price)
    if team is None or player is None or not is_player_id(player) or price is None:
        return None
    return Sold(team, player, price)


def _read_selecting(args: list[str]) -> Frame | None:
    team = _nth(args, 0, _team)
    return Selecting(team, _nth(args, 1)) if team is not None else None


def _read_clock(args: list[str]) -> Frame | None:
    player = _nth(args, 3)
    return Clock(
        _nth(args, 0),
        _nth(args, 1),
        _nth(args, 2, _team),
        player if player is not None and is_player_id(player) else None,
        _nth(args, 4, _price),
    )


def _read_state(args: list[str]) -> Frame | None:
    value = _nth(args, 0)
    return State(value) if value is not None else None


def _read_autodraft(args: list[str]) -> Frame | None:
    team = _nth(args, 0, _team)
    flag = args[1].lower() if len(args) > 1 else None
    if team is None or flag not in ("true", "false"):
        return None
    return Autodraft(team, flag == "true")


_READERS: dict[str, Callable[[list[str]], Frame | None]] = {
    "SELECTED": _read_selected,
    "SELECTING": _read_selecting,
    "CLOCK": _read_clock,
    "STATE": _read_state,
    "AUTODRAFT": _read_autodraft,
    "NOMINATION": _read_nomination,
    "BID": _read_bid,
    "SOLD": _read_sold,
}
"""How each command other than INIT is read; ``None`` from a reader means the line
could not be read."""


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


_PRICE_OFFSET = 16
"""From a pick record's team id to its price: team, pick, player, lineup slot, price.
An auction room's records (December 2026) read ``team, sale number, player, slot,
price, nominating team``; a snake room's records have the same layout."""


def _record_price(raw: bytes, position: int) -> int | None:
    """The price word of the pick record whose team id is at ``position``."""
    at = position + _PRICE_OFFSET
    if at < 0 or at + 4 > len(raw):
        return None
    value: int = struct.unpack_from(">i", raw, at)[0]
    return value if 0 <= value <= MAX_PRICE else None


def _league_before(raw: bytes, position: int, league_id: int) -> bool:
    return position >= 4 and struct.unpack_from(">i", raw, position - 4)[0] == league_id


_PICK_RECORD_TYPE = 3
"""In a live room's INIT every pick record starts ``1, 3, league id`` (two words
before the league id). Seen in a real mock draft, December 2026."""


def _typed(raw: bytes, position: int, league_id: int) -> bool:
    """The record at ``position`` (its team id) is preceded by ``1, 3, league``."""
    return position >= 12 and struct.unpack_from(">iii", raw, position - 12) == (
        1,
        _PICK_RECORD_TYPE,
        league_id,
    )


def decode_init(blob: str, *, league_id: int | None = None) -> tuple[InitPick, ...]:
    """The picks in an INIT payload (see :func:`read_init`)."""
    return read_init(blob, league_id=league_id)[0]


def _has_typed_record(raw: bytes, league_id: int) -> bool:
    """Whether any record in the payload starts ``1, 3, league``, made or not."""
    marker = struct.pack(">iii", 1, _PICK_RECORD_TYPE, league_id)
    return raw.find(marker) >= 0


def read_init(blob: str, *, league_id: int | None = None) -> tuple[tuple[InitPick, ...], bool]:
    """The picks in an INIT payload, in pick order; empty if none can be found.

    What a real room sent (a 12-team ESPN mock, December 2026): the payload is a run
    of big-endian records. The pick table is one record per pick on the board, made
    or not, 45 bytes apart, each starting with 32-bit integers ``1, 3, league id,
    team id, overall pick, player id, lineup slot``; a pick not made yet has player
    ``-1``. Before the draft starts every player is ``-1``. Other records (the room's
    settings, each team's roster) start ``1, 1, league id`` or ``1, 2, league id``,
    and one near the very start reads ``league, 8, 1, 1`` (the user's team id, then
    two ones), which looks like "team 8 took player 1 with pick 1". So:

    * with the league's id and any record typed as a pick (``1, 3, league``, made or
      not), only typed records count, and the table is the longest run of them, at
      one fixed distance from each other, whose pick numbers count up from 1 and
      whose players are real (the first ``-1`` is the first pick not made yet). A
      room before the draft has typed records and no picks;
    * otherwise (no league id, or ESPN changed the layout and nothing is typed) the
      older search is used: the longest run of records that could be picks,
      with a known league only runs whose records are preceded by its id, without
      one preferring runs preceded by any one large number. A lone record is never
      believed there. The second value of the result says that
      a known league's INIT had no typed record, so a layout change gets noticed.

    The work is bounded whatever the payload holds.
    """
    raw = _b64(blob)
    typed_only = league_id is not None and _has_typed_record(raw, league_id)
    untyped = league_id is not None and not typed_only and bool(raw)
    return _search(raw, league_id, typed_only), untyped


def _search(raw: bytes, league_id: int | None, typed_only: bool) -> tuple[InitPick, ...]:
    best: tuple[tuple[int, int], tuple[InitPick, ...]] = ((0, 0), ())
    starts = 0
    reads = 0
    for offset in range(len(raw) - 11):
        first = _record(raw, offset)
        if first is None or first[1] != 1:
            continue
        typed = typed_only and league_id is not None and _typed(raw, offset, league_id)
        if typed_only and not typed:
            continue
        starts += 1
        if starts > _MAX_STARTS:
            break
        if typed:
            lone = (1, 1)
            if lone > best[0]:
                best = (lone, (InitPick(1, first[0], first[2], _record_price(raw, offset)),))
        elif league_id is not None and not _league_before(raw, offset, league_id):
            continue  # a known league's picks are preceded by its id
        anchor = _league_word(raw, offset) if league_id is None else league_id
        for stride in range(_MIN_STRIDE, _MAX_STRIDE + 1):
            second = _record(raw, offset + stride)
            if second is None or second[1] != 2:
                continue
            if typed and not _typed(raw, offset + stride, league_id or 0):
                continue
            run = _run(raw, offset, stride, anchor, typed, _MAX_READS - reads)
            reads += len(run)
            if not typed and len(run) < 2:
                continue  # the looser search never believes a lone record
            score = (int(typed or anchor is not None), len(run))
            if score > best[0]:
                best = (score, run)
            if reads >= _MAX_READS:
                return best[1]
    return best[1]


MAX_BOARD_PICKS = 64 * 100
"""The most picks a board can have (64 teams, 100 rounds): bounds :func:`read_board`."""


def read_board(blob: str, *, league_id: int) -> tuple[BoardPick, ...]:
    """Every pick of the room's board, made or not, from an INIT; empty unless the
    whole table reads cleanly.

    Each typed pick record (``1, 3, league id, team, pick, player``) is read wherever
    it is, a player of ``-1`` meaning a pick not made yet. The table is believed only
    when its pick numbers are exactly 1 to N, each once, at one fixed distance apart
    (as a real room sends them): anything else, and nothing is read from it. Bounded:
    at most :data:`MAX_BOARD_PICKS` records."""
    raw = _b64(blob)
    marker = struct.pack(">iii", 1, _PICK_RECORD_TYPE, league_id)
    rows: list[tuple[int, BoardPick]] = []
    position = raw.find(marker)
    while position >= 0:
        if len(rows) >= MAX_BOARD_PICKS:
            return ()
        start = position + len(marker)
        if start + 12 > len(raw):
            break
        team, pick_no, player = struct.unpack_from(">iii", raw, start)
        if not 1 <= team <= MAX_TEAM_ID or not 1 <= pick_no <= MAX_BOARD_PICKS:
            return ()
        if player == -1:
            rows.append((position, BoardPick(pick_no, team, None)))
        elif is_player_id(player):
            rows.append((position, BoardPick(pick_no, team, player, _record_price(raw, start))))
        else:
            return ()
        position = raw.find(marker, start)
    if not rows:
        return ()
    if [row.pick_no for _, row in rows] != list(range(1, len(rows) + 1)):
        return ()
    gaps = {b - a for (a, _), (b, _) in pairwise(rows)}
    if len(gaps) > 1:
        return ()
    return tuple(row for _, row in rows)


def _league_word(raw: bytes, position: int) -> int | None:
    """The word before a record, if it could be a league id (they are large)."""
    if position < 4:
        return None
    value: int = struct.unpack_from(">i", raw, position - 4)[0]
    return value if value > MAX_TEAM_ID else None


def _run(
    raw: bytes,
    offset: int,
    stride: int,
    league_id: int | None,
    typed: bool,
    budget: int,
) -> tuple[InitPick, ...]:
    picks: list[InitPick] = []
    position = offset
    while len(picks) < budget:
        record = _record(raw, position)
        if record is None or record[1] != len(picks) + 1:
            break
        if typed and league_id is not None:
            if not _typed(raw, position, league_id):
                break
        elif league_id is not None and not _league_before(raw, position, league_id):
            break
        picks.append(InitPick(record[1], record[0], record[2], _record_price(raw, position)))
        position += stride
    return tuple(picks)


_ROOM_HEAD = (1, 1, None, "team", 1, 1, None, 1, 0, 1, 0, 0, 0, 1, 1, None)
"""The first words of a real room's INIT (``None`` is the league id, ``"team"`` the
user's team id). Read as records they look like "team T took player 1 with pick 1",
which is why only typed records count as picks. The two zeros in the middle stand for
a 64-bit time the room sent (milliseconds, the room's start); they are not read."""


def encode_init(
    picks: list[tuple[int, int]],
    *,
    league_id: int = 0,
    stride: int = 45,
    lead: bytes = b"\x00" * 7,
    tail: bytes = b"\x00" * 20,
    board_size: int | None = None,
    my_team: int | None = None,
    slot: int = 20,
    board_teams: list[int] | None = None,
    prices: list[int] | None = None,
) -> str:
    """An INIT payload holding ``picks`` (team id, player id) in the layout a real
    room sends: pick records ``1, 3, league, team, pick, player, slot``, ``stride``
    bytes apart. ``board_size`` adds the picks not made yet (player ``-1``), as ESPN
    lists every pick on the board: owned as ``board_teams`` says (the owner of every
    pick of the board, made or not), else by a 12-team snake of teams 1 to 12.
    ``prices`` (one per pick in ``picks``) adds the price and the nominating team after
    the slot, as an auction room does. ``my_team`` starts the payload with the words a
    real room starts with (see :data:`_ROOM_HEAD`). For tests and the local replay
    tool; ESPN's real payload has more in it than this."""
    if stride < (36 if prices is not None else 28):
        raise ValueError("stride must be at least 28 (36 with prices)")
    body = bytearray(lead)
    if my_team is not None:
        words = [
            league_id if word is None else my_team if word == "team" else int(word)
            for word in _ROOM_HEAD
        ]
        body += struct.pack(f">{len(words)}i", *words)
    rows = list(picks)
    if board_size is not None:
        owners = board_teams or [
            (n % 12) + 1 if (n // 12) % 2 == 0 else 12 - (n % 12) for n in range(board_size)
        ]
        rows += [(owners[n], -1) for n in range(len(rows), board_size)]
    if rows:
        body += struct.pack(">i", len(rows))
    if prices is not None and len(prices) != len(picks):
        raise ValueError("one price per pick")
    for number, (team, player) in enumerate(rows, start=1):
        record = struct.pack(
            ">iiiiiii", 1, _PICK_RECORD_TYPE, league_id, team, number, player, slot
        )
        if prices is not None and number <= len(prices):
            record += struct.pack(">ii", prices[number - 1], team)
        body += record + b"\x00" * (stride - len(record))
    body += tail
    return base64.b64encode(bytes(body)).decode()
