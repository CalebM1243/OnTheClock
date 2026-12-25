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
PASSED: Final = TURNS * (CHOICES - 1)
MAX_FILE_BYTES: Final = 5_000_000
MAX_UNPACKED_BYTES: Final = 40_000_000
CURRENT: Final = "trydraft.json.gz"
BEFORE: Final = "trydraft-before.json.gz"


def paths(length: int) -> list[str]:
    """Every path of ``length`` turns: a digit per turn, the choice taken."""
    digits = "".join(str(n) for n in range(CHOICES))
    return ["".join(p) for p in itertools.product(digits, repeat=length)]


BOARD_PATHS: Final = tuple(p for n in range(TURNS) for p in paths(n))
ENDING_PATHS: Final = tuple(paths(TURNS))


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
    passed: tuple[Passed, ...] = Field(min_length=PASSED, max_length=PASSED)
    result: Result


class Kept(DomainModel):
    """For signing in and going on with the same draft. Kept on the server, never sent."""

    seed: int
    settings: PracticeSettings
    picks: dict[str, tuple[str, ...]]
    """Ending path -> every pick's player id up to the person's fifth turn."""


class Pack(DomainModel):
    format: int = FORMAT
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
        if set(self.boards) != set(BOARD_PATHS):
            raise ValueError("boards are missing")
        if set(self.endings) != set(ENDING_PATHS) or set(self.kept.picks) != set(ENDING_PATHS):
            raise ValueError("endings are missing")
        return self


class PackTooBigError(Exception):
    pass


class PackStore:
    """The pack and the one before it, in ``folder``. A damaged file counts as none.
    Every method blocks: call it off the event loop."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def current(self) -> Pack | None:
        """The newest good pack (the one before, if the newest can't be read)."""
        return self._read(CURRENT) or self._read(BEFORE)

    def before(self) -> Pack | None:
        """The pack before the current one, so a visit isn't cut off by a new one."""
        return self._read(BEFORE) if self._read(CURRENT) is not None else None

    def save(self, pack: Pack) -> None:
        """Swap ``pack`` in whole. Raises ``OSError`` (a full disk) or
        :class:`PackTooBigError`; the packs already kept then stay."""
        body = gzip.compress(pack.model_dump_json().encode(), compresslevel=6)
        if len(body) > MAX_FILE_BYTES:
            raise PackTooBigError(f"the pack is {len(body)} bytes")
        self.folder.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(dir=self.folder, suffix=".part")
        part = Path(name)
        try:
            with os.fdopen(handle, "wb") as out:
                out.write(body)
                out.flush()
                os.fsync(out.fileno())
            if self._read(CURRENT) is not None:  # a damaged one must not replace a good one
                os.replace(self.folder / CURRENT, self.folder / BEFORE)
            os.replace(part, self.folder / CURRENT)
        finally:
            part.unlink(missing_ok=True)

    def _read(self, name: str) -> Pack | None:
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
            return Pack.model_validate(json.loads(body))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, zlib.error) as exc:
            log.warning(
                "the try-draft pack %s is damaged and ignored (%s)", name, type(exc).__name__
            )
            return None
