"""What a try-draft pack holds, and how it is kept.

A pack is shown to people without an account, so what goes into it is listed here, field
by field: only what we work out ourselves, plus names, positions and NFL teams. No
projections, ADP, injury status, research findings or links, live news or anyone else's
ranks. A new field on the advice or the report stays out until it is added here.
"""

from __future__ import annotations

import gzip
import itertools
import json
import logging
import os
import tempfile
import zlib
from datetime import date, datetime
from pathlib import Path
from typing import Final, Self

from pydantic import Field, model_validator

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import DomainModel
from ontheclock.practice.league import PracticeSettings
from ontheclock.recommend.team import Role

log = logging.getLogger(__name__)

FORMAT: Final = 1
TURNS: Final = 4
CHOICES: Final = 4
MAX_FILE_BYTES: Final = 5_000_000
MAX_UNPACKED_BYTES: Final = 40_000_000
CURRENT: Final = "trydraft.json.gz"
BEFORE: Final = "trydraft-before.json.gz"
PART: Final = "trydraft-part.json.gz"
LEFT_BEHIND: Final = "*.part"
"""What a save that was cut off (a restart) leaves in the folder."""


def paths(length: int) -> list[str]:
    """Every path of ``length`` turns: a digit per turn, the choice taken."""
    digits = "".join(str(n) for n in range(CHOICES))
    return ["".join(p) for p in itertools.product(digits, repeat=length)]


def shape(turns: int) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The paths a pack of ``turns`` turns has a board at, and those it has an ending at."""
    return tuple(p for n in range(turns) for p in paths(n)), tuple(paths(turns))


BOARD_PATHS, ENDING_PATHS = shape(TURNS)


class Seen(DomainModel):
    """One pick on the board."""

    pick_no: int
    player_id: str
    """Sleeper's public id: the page needs it for his picture."""
    name: str
    position: Position | None
    nfl_team: str | None


class Choice(DomainModel):
    """One of the four players offered at a turn: what the page needs to give reasons."""

    player_id: str
    name: str
    position: Position | None
    nfl_team: str | None
    role: Role
    slot: RosterSlot | None
    depth: int | None
    replaces: str | None
    behind_best: float | None
    stays: float | None
    """Chance he is still there at the person's next turn."""
    next_best: float | None


class Board(DomainModel):
    pick_no: int
    round: int
    round_pick: int
    since: tuple[Seen, ...]
    """The picks since the person's last turn."""
    team: tuple[Seen, ...]
    open_slots: tuple[RosterSlot, ...]
    ordered_by: str
    choices: tuple[Choice, ...] = Field(min_length=CHOICES, max_length=CHOICES)
    """Ours first."""


class Passed(DomainModel):
    player_id: str
    name: str
    position: Position | None
    nfl_team: str | None
    chance: float | None
    """The chance we gave that he would last to the person's next turn."""
    taken_at: int | None
    """The pick he went at before that turn (``None``: he was still there)."""


class Result(DomainModel):
    grade: str
    win_rate: float
    playoffs: float | None
    rank: int
    strengths: tuple[str, ...]
    weak_spots: tuple[str, ...]
    team: tuple[Seen, ...]


class Ending(DomainModel):
    since: tuple[Seen, ...]
    """The picks from the person's fourth pick to their fifth turn."""
    passed: tuple[Passed, ...] = Field(min_length=CHOICES - 1, max_length=TURNS * (CHOICES - 1))
    """Three for each of the pack's turns (:meth:`Pack._whole` checks the number)."""
    result: Result


class Kept(DomainModel):
    """For signing in and going on with the same draft. Kept on the server, never sent."""

    seed: int
    settings: PracticeSettings
    picks: dict[str, tuple[str, ...]]
    """Ending path -> every pick's player id up to the person's fifth turn."""


class Pack(DomainModel):
    format: int = FORMAT
    turns: int = Field(TURNS, ge=1, le=TURNS)
    """The person's picks. The live pack has :data:`TURNS`; tests make shorter ones,
    which the server's :class:`PackStore` does not take."""
    id: str = Field(pattern=r"^[0-9a-f]{16}$")
    made: datetime
    took_seconds: float
    season: str
    numbers_season: str
    numbers_date: date | None
    stands_in: bool
    """Last season's numbers stand in for this one's."""
    models: str
    """Which pick models made it: a change means a new pack."""
    boards: dict[str, Board]
    endings: dict[str, Ending]
    kept: Kept

    @model_validator(mode="after")
    def _whole(self) -> Self:
        if self.format != FORMAT:
            raise ValueError("a pack of another format")
        boards, endings = shape(self.turns)
        if set(self.boards) != set(boards):
            raise ValueError("boards are missing")
        if set(self.endings) != set(endings) or set(self.kept.picks) != set(endings):
            raise ValueError("endings are missing")
        if any(len(e.passed) != self.turns * (CHOICES - 1) for e in self.endings.values()):
            raise ValueError("an ending passes over the wrong number of players")
        return self


class Part(DomainModel):
    """A pack that is being made: what is done so far, kept so that a restart of the
    server (every deploy is one) goes on from here and not from the start. Never sent."""

    format: int = FORMAT
    turns: int = Field(TURNS, ge=1, le=TURNS)
    seed: int
    models: str
    season: str
    started: datetime
    worked_seconds: float = 0.0
    boards: dict[str, Board] = Field(default_factory=dict)
    endings: dict[str, Ending] = Field(default_factory=dict)
    picks: dict[str, tuple[str, ...]] = Field(default_factory=dict)
    """As :attr:`Kept.picks`, for the endings made so far."""

    @model_validator(mode="after")
    def _sound(self) -> Self:
        if self.format != FORMAT:
            raise ValueError("a part of another format")
        boards, endings = shape(self.turns)
        if not set(self.boards) <= set(boards):
            raise ValueError("a board at no path")
        if set(self.endings) != set(self.picks) or not set(self.endings) <= set(endings):
            raise ValueError("endings and their picks differ")
        return self


class PackTooBigError(Exception):
    pass


class PackStore:
    """The pack and the one before it, in ``folder``. A damaged file counts as none.
    Every method blocks: call it off the event loop."""

    def __init__(self, folder: Path, *, turns: int = TURNS) -> None:
        """A pack or part of another length than ``turns`` counts as none."""
        self.folder = folder
        self.turns = turns

    def current(self) -> Pack | None:
        """The newest good pack (the one before, if the newest can't be read)."""
        return self._read(CURRENT, Pack) or self._read(BEFORE, Pack)

    def before(self) -> Pack | None:
        """The pack before the current one, so a visit isn't cut off by a new one."""
        return self._read(BEFORE, Pack) if self._read(CURRENT, Pack) is not None else None

    def save(self, pack: Pack) -> None:
        """Swap ``pack`` in whole. Raises ``OSError`` (a full disk) or
        :class:`PackTooBigError`; the packs already kept then stay."""
        self._swap_in(pack.model_dump_json(), CURRENT, keep_before=True)

    def _read[M: (Pack, Part)](self, name: str, kind: type[M]) -> M | None:
        path = self.folder / name
        try:
            with path.open("rb") as handle:
                raw = handle.read(MAX_FILE_BYTES + 1)
            if len(raw) > MAX_FILE_BYTES:
                raise ValueError("too big")
            unpack = zlib.decompressobj(wbits=31)
            body = unpack.decompress(raw, MAX_UNPACKED_BYTES)
            if not unpack.eof:
                raise ValueError("cut off or too big")
            value = kind.model_validate(json.loads(body))
            if value.turns != self.turns:
                raise ValueError("made for another number of turns")
            return value
        except FileNotFoundError:
            return None
        except (OSError, ValueError, zlib.error) as exc:
            log.warning(
                "the try-draft pack %s is damaged and ignored (%s)", name, type(exc).__name__
            )
            return None

    def part(self) -> Part | None:
        """The pack being made when the server last stopped, if any."""
        return self._read(PART, Part)

    def save_part(self, part: Part) -> None:
        """Keep ``part`` in place of the one before. Raises as :meth:`save` does."""
        self._swap_in(part.model_dump_json(), PART)

    def drop_part(self) -> None:
        """Forget the part, and what cut-off saves left behind. Never raises."""
        try:
            for left in (self.folder / PART, *self.folder.glob(LEFT_BEHIND)):
                left.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("the try-draft part could not be removed (%s)", type(exc).__name__)

    def _swap_in(self, text: str, name: str, *, keep_before: bool = False) -> None:
        body = gzip.compress(text.encode(), compresslevel=6)
        if len(body) > MAX_FILE_BYTES:
            raise PackTooBigError(f"the pack is {len(body)} bytes")
        self.folder.mkdir(parents=True, exist_ok=True)
        handle, made = tempfile.mkstemp(dir=self.folder, suffix=".part")
        part = Path(made)
        try:
            with os.fdopen(handle, "wb") as out:
                out.write(body)
                out.flush()
                os.fsync(out.fileno())
            # A damaged one must not replace a good one.
            if keep_before and self._read(CURRENT, Pack) is not None:
                os.replace(self.folder / CURRENT, self.folder / BEFORE)
            os.replace(part, self.folder / name)
        finally:
            part.unlink(missing_ok=True)
