"""The training corpus: completed drafts in a compact, platform-free format.

One :class:`CorpusDraft` per draft, stored as gzipped JSON Lines (one draft per line).
A corpus is a directory of shard files; every crawl run writes a new shard, so a run
that is killed (crash, power loss) can only damage the tail of its own shard, and the
next run never appends to a damaged file. The models stream the shards, so a corpus of
50,000 drafts never has to fit in memory at once.

Privacy: no platform id that leads back to a person is stored. Managers, leagues *and
drafts* appear only as salted hashes (:class:`UserHasher`). Draft ids are hashed too,
because a public ``/draft/<id>`` lookup returns its managers' account ids. Hashes are
stable within one corpus (so a manager's drafts can be linked when testing cross-league
profiles) but can't be reversed or matched against the platform without the salt.
Start times are kept only to the ISO week (the day and hour would help single out a
draft; the week is enough to order drafts in time).
"""

from __future__ import annotations

import gzip
import hashlib
import hmac
import json
import logging
import os
import secrets
import zlib
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot

CORPUS_VERSION = 4
"""Version written into every new draft. 2 added ``scoring_table``, 3
``platform_player_type``, 4 each pick's
``status``, ``injury_status``, ``news_updated`` and ``status_late``. Reading a draft of
a newer version than this code knows fails with :class:`CorpusTooNewError` instead of
skipping it: a corpus written by newer code needs newer code to read it."""


class CorpusTooNewError(ValueError):
    """A corpus line was written by a newer version of this code."""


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
    status: str | None = None
    """The player's roster status as the platform stored it with the pick (``Active``,
    ``Inactive``...). ``None`` if it didn't say and for corpora before version 4."""
    injury_status: str | None = None
    """His injury tag at the pick (``PUP``, ``Questionable``...); ``None`` for none."""
    news_updated: int | None = None
    """When his news last changed, as of the pick (Unix epoch milliseconds)."""
    status_late: bool = False
    """True when the news stamp was later than the draft, so the three fields above
    were not the draft-day ones and were dropped."""


def scoring_bucket(ppr: float, superflex: bool) -> str:
    """Coarse format label used to group ADP: ``ppr``/``half``/``std`` plus ``-sf``."""
    if ppr >= 0.75:
        base = "ppr"
    elif ppr >= 0.25:
        base = "half"
    else:
        base = "std"
    return f"{base}-sf" if superflex else base


class CorpusDraft(CorpusModel):
    version: int = CORPUS_VERSION
    platform: str
    draft_hash: str
    """Hashed platform draft id (for de-duplication and resuming a crawl)."""
    league_hash: str | None = None
    """Hashed league id; ``None`` for mock drafts."""
    season: str
    start_month: str | None = None
    """``YYYY-MM`` the draft started."""
    start_week: str | None = Field(default=None, pattern=r"^\d{4}-W\d{2}$")
    """ISO week the draft started, e.g. ``2026-W33`` (sorts in time order). ADP for a
    draft is built from drafts of earlier weeks only."""
    draft_type: DraftType
    league_kind: LeagueKind
    platform_league_type: int | None = None
    """The platform's own number for the league's type, as it sent it (Sleeper: 0
    redraft, 1 keeper, 2 dynasty). ``None`` for mocks and for corpora written before
    this field. Kept because ``league_kind`` has to guess for numbers it doesn't know."""
    best_ball: bool | None = None
    """``None`` if the platform didn't say (mocks, older corpora)."""
    platform_player_type: int | None = None
    """Who the draft room offered, by the platform's own number (Sleeper's draft
    ``player_type``: 0 every player; a dynasty league's rookie draft is expected to
    say otherwise). ``None`` if it didn't say and for corpora before version 3."""
    teams: int = Field(ge=2)
    rounds: int = Field(ge=1)
    reversal_round: int = 0
    scoring_type: str | None = None
    """Platform label, e.g. ``ppr``, ``half_ppr``, ``2qb``."""
    ppr: float = 0.0
    superflex: bool = False
    te_premium: float = 0.0
    scoring_table: dict[str, float] | None = None
    """The league's points per stat, by the platform's own stat keys (Sleeper:
    ``pass_td``, ``rec``, ``bonus_rec_te``...), so a replay can score a team the way its
    league did. ``None`` for mocks (they only have a label) and for corpora written
    before this field."""
    roster_slots: dict[RosterSlot, int]
    position_limits: dict[Position, int] | None = None
    """The most players of a position one team may hold, where the draft room enforced
    it. Empty if the draft enforced none; ``None`` for corpora written before this
    field, where it is not known."""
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
        for position, limit in (self.position_limits or {}).items():
            if limit < 1:
                raise ValueError(f"position limit for {position} must be at least 1")
        return self

    @property
    def is_mock(self) -> bool:
        return self.league_kind is LeagueKind.MOCK

    @property
    def total_picks(self) -> int:
        return self.teams * self.rounds

    @property
    def lineup(self) -> dict[RosterSlot, int]:
        """``roster_slots`` with a spot for every round. A Sleeper mock lists its
        starting slots and no bench, and drafts stored before the adapter learned that
        say the same: the rounds past the listed slots are bench spots (as
        :meth:`~ontheclock.domain.models.RosterRequirements.for_rounds` reads a live
        draft). Read as stored, such a team looks full once its starters are picked."""
        extra = self.rounds - sum(self.roster_slots.values())
        if extra <= 0:
            return dict(self.roster_slots)
        slots = dict(self.roster_slots)
        slots[RosterSlot.BENCH] = slots.get(RosterSlot.BENCH, 0) + extra
        return slots

    @property
    def is_complete(self) -> bool:
        """Every board pick is present (keepers included)."""
        return len(self.picks) >= self.total_picks

    @property
    def scoring_bucket(self) -> str:
        return scoring_bucket(self.ppr, self.superflex)


# --------------------------------------------------------------------------- hashing


class UserHasher:
    """Salted, keyed hash for account and league ids (HMAC-SHA256, 16 hex chars)."""

    SALT_ENV = "ONTHECLOCK_CORPUS_SALT"

    def __init__(self, salt: bytes) -> None:
        if len(salt) < 16:
            raise ValueError("salt must be at least 16 bytes")
        self._salt = salt

    @classmethod
    def from_file(cls, path: Path, *, env: str | None = None) -> UserHasher:
        """Use the salt in ``path``, creating a random one (mode 600) if it doesn't exist.

        The environment variable ``env`` (hex; ``ONTHECLOCK_CORPUS_SALT`` unless another
        name is given) overrides the file.
        """
        if value := os.environ.get(env or cls.SALT_ENV):
            return cls(bytes.fromhex(value))
        if path.exists():
            return cls(bytes.fromhex(path.read_text().strip()))
        path.parent.mkdir(parents=True, exist_ok=True)
        salt = secrets.token_bytes(32)
        # Created 0600 atomically: never readable by others, even briefly.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(salt.hex() + "\n")
        return cls(salt)

    SALT_CHECK_TEXT = "ontheclock-salt-check"

    def salt_check(self) -> str:
        """A short fingerprint of the salt (the hash of a fixed text). It is kept beside a
        folder of hashed ids to tell whether a later run uses the same salt; it gives
        nothing away about the salt itself."""
        return hmac.new(self._salt, self.SALT_CHECK_TEXT.encode(), hashlib.sha256).hexdigest()[:16]

    def __call__(self, raw_id: str | None) -> str | None:
        if raw_id is None or not raw_id.strip():
            return None
        digest = hmac.new(self._salt, raw_id.strip().encode(), hashlib.sha256).hexdigest()
        return digest[:16]


# ------------------------------------------------------------------------- storage

SHARD_SUFFIX = ".jsonl.gz"


def shard_files(path: Path) -> list[Path]:
    """The shard files of a corpus: ``path`` itself if it is a file, else every
    ``*.jsonl.gz`` in the directory, in name order."""
    if path.is_file():
        return [path]
    if path.is_dir():
        return sorted(p for p in path.iterdir() if p.name.endswith(SHARD_SUFFIX))
    return []


def new_shard_path(directory: Path, prefix: str = "shard") -> Path:
    """A fresh shard file name in ``directory`` (UTC timestamp + random suffix)."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    return directory / f"{prefix}-{stamp}-{secrets.token_hex(3)}{SHARD_SUFFIX}"


class CorpusWriter:
    """Writes drafts to a new shard file, flushing after each one so a run that is
    interrupted keeps everything it finished. Never appends to an existing file."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._fh: IO[str] = gzip.open(path, "xt", encoding="utf-8")  # noqa: SIM115
        self.written = 0

    @classmethod
    def new_shard(cls, directory: Path, prefix: str = "shard") -> CorpusWriter:
        return cls(new_shard_path(directory, prefix))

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


def write_drafts(directory: Path, drafts: Iterable[CorpusDraft]) -> Path:
    """Write drafts to a new shard in ``directory``; returns the shard's path."""
    with CorpusWriter.new_shard(directory) as writer:
        for draft in drafts:
            writer.write(draft)
        return writer.path


def read_drafts(path: Path, *, skip_invalid: bool = True) -> Iterator[CorpusDraft]:
    """Stream drafts from a corpus (directory or single shard). Bad lines are skipped
    (or raise)."""
    for shard in shard_files(path):
        skipped = 0
        for line_no, line in _lines(shard):
            try:
                draft = CorpusDraft.model_validate_json(line)
            except ValueError as exc:
                if (version := _version_of(line)) is not None and version > CORPUS_VERSION:
                    raise CorpusTooNewError(
                        f"{shard} was written by a newer OnTheClock (corpus version "
                        f"{version}; this code reads up to {CORPUS_VERSION}): update the code"
                    ) from exc
                if not skip_invalid:
                    raise ValueError(f"{shard}:{line_no}: {exc}") from exc
                skipped += 1
                continue
            yield draft
        if skipped:
            log.warning("%s: skipped %d drafts that could not be read", shard, skipped)


def _version_of(line: str) -> int | None:
    try:
        version = json.loads(line).get("version")
    except (ValueError, AttributeError):
        return None
    return version if isinstance(version, int) else None


def read_draft_hashes(path: Path) -> set[str]:
    """Hashed draft ids already in a corpus, for resuming a crawl."""
    hashes: set[str] = set()
    for shard in shard_files(path):
        for _, line in _lines(shard):
            try:
                hashes.add(str(json.loads(line)["draft_hash"]))
            except (ValueError, KeyError, TypeError):
                continue
    return hashes


def _lines(path: Path) -> Iterator[tuple[int, str]]:
    """Non-empty lines of a gzipped shard. A run killed mid-write leaves a damaged tail;
    reading that shard stops there with a warning instead of failing."""
    line_no = 0
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line_no, line in enumerate(fh, start=1):
                if line.strip():
                    yield line_no, line
    except (EOFError, gzip.BadGzipFile, zlib.error, UnicodeDecodeError) as exc:
        log.warning("%s: stopped reading after line %d (%s)", path, line_no, exc)
