"""The training corpus: completed drafts in a compact, platform-free format.

One :class:`CorpusDraft` per draft, stored as gzipped JSON Lines (one draft per line).
The crawler appends to the file and the models stream it, so a corpus of 50,000 drafts
never has to fit in memory at once.

Privacy: no person's account id is stored. Managers appear only as salted hashes
(:class:`UserHasher`), which are stable within one corpus (so a manager's drafts can be
linked for testing cross-league profiles) but can't be reversed or matched against
Sleeper without the salt. League ids are hashed the same way. Draft ids are kept because
they identify a draft, not a person, and let a crawl resume without refetching.
"""

from __future__ import annotations

import gzip
import hashlib
import hmac
import json
import logging
import os
import secrets
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import IO, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot

CORPUS_VERSION = 1

log = logging.getLogger(__name__)


class CorpusModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class CorpusPick(CorpusModel):
    pick_no: int = Field(ge=1)
    round: int = Field(ge=1)
    team: int = Field(ge=1)
    """The team that made the pick, as its original draft slot (board column). Stable for
    the whole draft even when picks were traded."""
    player_id: str
    name: str = ""
    position: Position | None = None
    nfl_team: str | None = None
    is_keeper: bool = False
    amount: int | None = None
    """Auction price, if any."""
    picked_by_known: bool = True
    """False when the platform recorded no account for the selection (some autopicks)."""


class CorpusDraft(CorpusModel):
    version: int = CORPUS_VERSION
    platform: str
    draft_id: str
    league_hash: str | None = None
    """Hashed league id; ``None`` for mock drafts."""
    season: str
    start_time_ms: int | None = None
    draft_type: DraftType
    league_kind: LeagueKind
    teams: int = Field(ge=2)
    rounds: int = Field(ge=1)
    reversal_round: int = 0
    scoring_type: str | None = None
    """Platform label, e.g. ``ppr``, ``half_ppr``, ``2qb``."""
    ppr: float = 0.0
    superflex: bool = False
    te_premium: float = 0.0
    roster_slots: dict[RosterSlot, int]
    auction_budget: int | None = None
    team_managers: dict[int, str | None]
    """Draft slot -> hashed account id of the team's manager (``None`` if unknown)."""
    picks: tuple[CorpusPick, ...]

    @model_validator(mode="after")
    def _check(self) -> Self:
        numbers = [p.pick_no for p in self.picks]
        if numbers != sorted(set(numbers)):
            raise ValueError("picks must be in pick_no order without duplicates")
        for pick in self.picks:
            if pick.team > self.teams:
                raise ValueError(f"pick {pick.pick_no} has team {pick.team} > {self.teams}")
        return self

    @property
    def is_mock(self) -> bool:
        return self.league_kind is LeagueKind.MOCK

    @property
    def total_picks(self) -> int:
        return self.teams * self.rounds

    @property
    def is_complete(self) -> bool:
        """Every board pick is present (keepers included)."""
        return len(self.picks) >= self.total_picks

    @property
    def scoring_bucket(self) -> str:
        """Coarse format label used to group ADP: ``ppr``/``half``/``std`` plus ``-sf``."""
        if self.ppr >= 0.75:
            base = "ppr"
        elif self.ppr >= 0.25:
            base = "half"
        else:
            base = "std"
        return f"{base}-sf" if self.superflex else base


# --------------------------------------------------------------------------- hashing


class UserHasher:
    """Salted, keyed hash for account and league ids (HMAC-SHA256, 16 hex chars)."""

    SALT_ENV = "ONTHECLOCK_CORPUS_SALT"

    def __init__(self, salt: bytes) -> None:
        if len(salt) < 16:
            raise ValueError("salt must be at least 16 bytes")
        self._salt = salt

    @classmethod
    def from_file(cls, path: Path) -> UserHasher:
        """Use the salt in ``path``, creating a random one (mode 600) if it doesn't exist.

        ``ONTHECLOCK_CORPUS_SALT`` (hex) overrides the file.
        """
        if env := os.environ.get(cls.SALT_ENV):
            return cls(bytes.fromhex(env))
        if path.exists():
            return cls(bytes.fromhex(path.read_text().strip()))
        path.parent.mkdir(parents=True, exist_ok=True)
        salt = secrets.token_bytes(32)
        path.write_text(salt.hex() + "\n")
        path.chmod(0o600)
        return cls(salt)

    def __call__(self, raw_id: str | None) -> str | None:
        if raw_id is None or not raw_id.strip():
            return None
        digest = hmac.new(self._salt, raw_id.strip().encode(), hashlib.sha256).hexdigest()
        return digest[:16]


# ------------------------------------------------------------------------- storage


class CorpusWriter:
    """Appends drafts to a gzipped JSON Lines file, flushing after each one so a crawl
    that is interrupted keeps everything it finished."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._fh: IO[str] = gzip.open(path, "at", encoding="utf-8")  # noqa: SIM115
        self.written = 0

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def write(self, draft: CorpusDraft) -> None:
        self._fh.write(draft.model_dump_json() + "\n")
        self._fh.flush()
        self.written += 1

    def close(self) -> None:
        self._fh.close()


def write_drafts(path: Path, drafts: Iterable[CorpusDraft]) -> int:
    """Append drafts to a gzipped JSON Lines file. Returns how many were written."""
    with CorpusWriter(path) as writer:
        for draft in drafts:
            writer.write(draft)
        return writer.written


def read_drafts(path: Path, *, skip_invalid: bool = True) -> Iterator[CorpusDraft]:
    """Stream drafts from a corpus file. Bad lines are skipped (or raise)."""
    for line_no, line in _lines(path):
        try:
            yield CorpusDraft.model_validate_json(line)
        except ValueError as exc:
            if not skip_invalid:
                raise ValueError(f"{path}:{line_no}: {exc}") from exc


def read_draft_ids(path: Path) -> set[str]:
    """Draft ids already in a corpus file, for resuming a crawl."""
    ids: set[str] = set()
    for _, line in _lines(path):
        try:
            ids.add(str(json.loads(line)["draft_id"]))
        except (ValueError, KeyError, TypeError):
            continue
    return ids


def _lines(path: Path) -> Iterator[tuple[int, str]]:
    """Non-empty lines of a gzipped file. A crawl killed mid-write leaves a truncated
    gzip member at the end; reading stops there with a warning instead of failing."""
    if not path.exists():
        return
    line_no = 0
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line_no, line in enumerate(fh, start=1):
                if line.strip():
                    yield line_no, line
    except (EOFError, gzip.BadGzipFile, UnicodeDecodeError) as exc:
        log.warning("%s: stopped reading after line %d (%s)", path, line_no, exc)
