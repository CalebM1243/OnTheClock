"""Whole past league seasons, for the waiver helper's backtest (docs/WAIVERS.md).

One :class:`LeagueSeason` per league and season: its settings, the draft, every week's
lineups and points, and every add, drop, claim and FAAB bid, in a platform-free shape.
The backtest replays the season week by week, lets the helper run one team's waivers in
place of its real manager, and settles a contested player the way the league would have
(a rival's real bid of $18 beats any bid of $18 or less).

Stored like the draft corpus (:mod:`ontheclock.prediction.corpus`): gzipped JSON Lines,
one season per line, one shard per crawl run, so a killed run damages only the tail of
its own shard.

**Privacy.** No platform id that leads back to a person or a league is stored: the
league and every manager appear only as salted hashes (:class:`UserHasher`, the same
salt as the draft corpus, so a manager can be linked across both). Teams are their
league-internal roster numbers (1 to N). League and team names, avatars, chat-like
notes on transactions and who clicked a trade are never read into this format. Player
ids are NFL players' public ids. Transaction times are kept to the minute: the backtest
needs to know whether a claim came before or after the news, not the second it was made.
"""

from __future__ import annotations

import gzip
import json
import logging
import math
import zlib
from collections.abc import Iterable, Iterator
from enum import StrEnum
from pathlib import Path
from typing import IO, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ontheclock.prediction.corpus import new_shard_path, shard_files
from ontheclock.sealed import is_shut

log = logging.getLogger(__name__)

SEASON_VERSION = 2
"""Written into every season. Reading one of a newer version fails loudly (as the draft
corpus does): a file written by newer code needs newer code to read it."""

MINUTE_MS = 60_000
MAX_WEEK = 18


class SeasonTooNewError(ValueError):
    """A season line was written by a newer version of this code."""


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class TransactionType(StrEnum):
    WAIVER = "waiver"
    """A claim processed in the waiver run (FAAB or priority)."""
    FREE_AGENT = "free_agent"
    """First come, first served, after waivers cleared."""
    TRADE = "trade"
    COMMISSIONER = "commissioner"
    """The commissioner moved a player by hand."""


class TransactionStatus(StrEnum):
    COMPLETE = "complete"
    FAILED = "failed"
    """A claim that lost (to a higher bid or better priority) or was cancelled."""


class BudgetMove(_Model):
    """FAAB dollars sent in a trade."""

    sender: int = Field(ge=1)
    receiver: int = Field(ge=1)
    amount: int = Field(ge=0)


class Transaction(_Model):
    type: TransactionType
    status: TransactionStatus
    week: int = Field(ge=0, le=MAX_WEEK + 4)
    """The week the platform filed it under (Sleeper's ``leg``)."""
    roster_ids: tuple[int, ...] = ()
    adds: dict[str, int] = Field(default_factory=dict)
    """Player id -> the team that got him."""
    drops: dict[str, int] = Field(default_factory=dict)
    """Player id -> the team that let him go."""
    bid: int | None = Field(default=None, ge=0)
    """FAAB bid, for waiver claims in FAAB leagues (also on failed claims)."""
    priority: int | None = None
    """Where the claim stood in the team's own list of claims that run (Sleeper's
    ``seq``), when given."""
    created_min: int | None = Field(default=None, ge=0)
    """When it was made, in whole minutes since the Unix epoch (UTC)."""
    processed_min: int | None = Field(default=None, ge=0)
    """When it took effect or failed (for a claim: the waiver run)."""
    budget_moves: tuple[BudgetMove, ...] = ()
    traded_draft_picks: int = Field(default=0, ge=0)
    """How many future draft picks changed hands in it (only counted)."""


class TeamWeek(_Model):
    """One team's week, as it stood when the week was scored."""

    roster_id: int = Field(ge=1)
    matchup_id: int | None = None
    """Teams with the same id played each other; ``None``: no game (a bye in the
    playoffs, or a league that only scores points)."""
    points: float | None = None
    starters: tuple[str, ...] = ()
    """Player ids in lineup order; ``"0"`` is an empty slot."""
    players: tuple[str, ...] = ()
    """Everyone on the roster that week (starters, bench, IR)."""
    player_points: dict[str, float] = Field(default_factory=dict)
    """Each rostered player's points that week in the league's own scoring."""


class Week(_Model):
    week: int = Field(ge=1, le=MAX_WEEK + 4)
    teams: tuple[TeamWeek, ...] = ()
    transactions: tuple[Transaction, ...] = ()


class DraftPickRecord(_Model):
    pick_no: int = Field(ge=1)
    round: int = Field(ge=1)
    roster_id: int | None = None
    """The team that made the pick (``None`` when the platform did not say)."""
    player_id: str
    amount: int | None = None
    is_keeper: bool = False


class DraftRecord(_Model):
    type: str
    """``snake``, ``linear`` or ``auction``."""
    rounds: int = Field(ge=1)
    picks: tuple[DraftPickRecord, ...] = ()
    start_min: int | None = None
    """The minute the draft started (epoch minutes): Sleeper's ``start_time``, else its
    ``created``. ``None`` when neither was readable, and in files written before
    version 2. Lets a test leave out drafts held before the ranks were published or
    after the season began."""


class TeamRecord(_Model):
    roster_id: int = Field(ge=1)
    owner_hash: str | None = None
    """Salted hash of the manager's account (``None``: no manager, an orphan team)."""
    co_owner_hashes: tuple[str, ...] = ()
    final_players: tuple[str, ...] = ()
    """The roster when the season was read (after the last week)."""
    wins: int | None = None
    losses: int | None = None
    ties: int | None = None
    points_for: float | None = None
    points_against: float | None = None
    waiver_budget_used: int | None = None
    waiver_position: int | None = None
    eliminated_week: int | None = None
    """Guillotine leagues only: the week the team was chopped (``None``: never, or
    Sleeper did not say)."""


class LeagueKindCode(StrEnum):
    REDRAFT = "redraft"
    KEEPER = "keeper"
    DYNASTY = "dynasty"
    GUILLOTINE = "guillotine"


class LeagueSeason(_Model):
    version: int = SEASON_VERSION
    platform: str = "sleeper"
    league_hash: str
    previous_league_hash: str | None = None
    """The same league's season before (links a league's seasons)."""
    season: str = Field(pattern=r"^\d{4}$")
    kind: LeagueKindCode
    teams: int = Field(ge=2, le=32)
    best_ball: bool = False
    roster_positions: tuple[str, ...]
    """The platform's slot names in order (``QB``, ``FLEX``, ``SUPER_FLEX``, ``BN``,
    ``IR`` ...)."""
    scoring: dict[str, float]
    settings: dict[str, float]
    """Every numeric league setting as the platform sent it: waiver type and budget,
    waiver days, playoff weeks, trade deadline. Kept whole because the backtest needs
    rules whose names are not all documented."""
    draft: DraftRecord | None = None
    rosters: tuple[TeamRecord, ...]
    weeks: tuple[Week, ...]

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.version > SEASON_VERSION:
            raise SeasonTooNewError(
                f"season written by a newer version ({self.version} > {SEASON_VERSION})"
            )
        ids = [r.roster_id for r in self.rosters]
        if len(set(ids)) != len(ids):
            raise ValueError("roster ids repeat")
        weeks = [w.week for w in self.weeks]
        if weeks != sorted(set(weeks)):
            raise ValueError("weeks must be in order, each once")
        return self

    # ------------------------------------------------------------- derived views

    @property
    def waiver_type(self) -> int | None:
        """Sleeper's code: 0 rolling priority, 1 reverse standings, 2 FAAB."""
        value = self.settings.get("waiver_type")
        return None if value is None else int(value)

    @property
    def is_faab(self) -> bool:
        return self.waiver_type == 2

    @property
    def faab_budget(self) -> int | None:
        value = self.settings.get("waiver_budget")
        return None if value is None or not self.is_faab else int(value)

    def week(self, number: int) -> Week | None:
        for week in self.weeks:
            if week.week == number:
                return week
        return None

    def living(self, week: int) -> tuple[int, ...]:
        """Guillotine leagues: the teams that played ``week``."""
        return tuple(
            r.roster_id
            for r in self.rosters
            if r.eliminated_week is None or r.eliminated_week >= week
        )

    @property
    def transaction_count(self) -> int:
        return sum(len(w.transactions) for w in self.weeks)


def finite_numbers(raw: object) -> dict[str, float]:
    """The finite numeric entries of a platform dict (``true``/``false`` left out: a
    setting that is a flag is sent as 0 or 1)."""
    if not isinstance(raw, dict):
        return {}
    numbers: dict[str, float] = {}
    for key, value in raw.items():
        if isinstance(key, str) and isinstance(value, int | float) and not isinstance(value, bool):
            try:
                number = float(value)
            except OverflowError:  # an integer too big for a float
                continue
            if math.isfinite(number):
                numbers[key] = number
    return numbers


def to_minute(epoch_ms: object) -> int | None:
    """Epoch milliseconds to whole minutes; ``None`` for anything else (a time in
    seconds, which reads as 1970, is believed as given: it only makes a claim look
    old, and the backtest orders by the waiver run, not by this)."""
    if isinstance(epoch_ms, bool) or not isinstance(epoch_ms, int | float):
        return None
    if not math.isfinite(epoch_ms) or epoch_ms < 0:
        return None
    return int(epoch_ms) // MINUTE_MS


# ------------------------------------------------------------------------- storage


SEASON_SHARD_PREFIX = "seasons-"
"""Season shards are named ``seasons-<time>-<random>.jsonl.gz``, which tells them
apart from draft corpus shards (``sleeper-...``)."""


def season_hashes(season: LeagueSeason) -> set[str]:
    """Every hashed id in a season: its league, the season before, every manager."""
    found = {season.league_hash}
    if season.previous_league_hash:
        found.add(season.previous_league_hash)
    for team in season.rosters:
        if team.owner_hash:
            found.add(team.owner_hash)
        found.update(team.co_owner_hashes)
    return found


class SeasonWriter:
    """Appends seasons to one new shard (gzip, flushed per line, so a killed run keeps
    what it wrote)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._fh: IO[str] | None = gzip.open(path, "xt", encoding="utf-8")  # noqa: SIM115
        self.count = 0

    @classmethod
    def new_shard(cls, directory: Path) -> SeasonWriter:
        return cls(new_shard_path(directory, SEASON_SHARD_PREFIX.rstrip("-")))

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def write(self, season: LeagueSeason) -> None:
        if self._fh is None:
            raise ValueError("writer is closed")
        self._fh.write(season.model_dump_json(exclude_defaults=True) + "\n")
        self._fh.flush()
        self.count += 1

    def close(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None


def read_seasons(
    path: Path, *, skip_invalid: bool = True, open_seal: bool = False
) -> Iterator[LeagueSeason]:
    """Every season in a file or directory of shards. A damaged line (a run killed
    mid-write) is skipped with a warning; a line from newer code always fails.

    Leagues shut for a one-look test (:func:`~ontheclock.sealed.is_shut`) are left out,
    with one warning that says how many. ``open_seal`` reads them too: only for that test's
    one run, and for copying a collection whole."""
    shut = 0
    for shard in shard_files(path):
        for number, line in _lines(shard):
            try:
                season = LeagueSeason.model_validate_json(line)
            except ValidationError as exc:
                if _newer(line):
                    raise SeasonTooNewError(
                        f"{shard.name} line {number} was written by newer code"
                    ) from exc
                if not skip_invalid:
                    raise
                log.warning("%s line %d skipped: %s", shard.name, number, exc.errors()[0]["msg"])
                continue
            if not open_seal and is_shut(season.season, season.league_hash):
                shut += 1
                continue
            yield season
    if shut:
        log.warning("%d sealed league seasons left out (docs/IN_SEASON_TEST_2026.md)", shut)


def read_league_hashes(path: Path) -> set[tuple[str, str]]:
    """``(league_hash, season)`` of every season already stored, for resuming."""
    done: set[tuple[str, str]] = set()
    for shard in shard_files(path):
        for _, line in _lines(shard):
            try:
                data = json.loads(line)
            except ValueError:
                continue
            if isinstance(data, dict):
                league, season = data.get("league_hash"), data.get("season")
                if isinstance(league, str) and isinstance(season, str):
                    done.add((league, season))
    return done


def write_seasons(directory: Path, seasons: Iterable[LeagueSeason]) -> Path:
    with SeasonWriter.new_shard(directory) as writer:
        for season in seasons:
            writer.write(season)
        return writer.path


def _newer(line: str) -> bool:
    try:
        data = json.loads(line)
    except ValueError:
        return False
    version = data.get("version") if isinstance(data, dict) else None
    return isinstance(version, int) and version > SEASON_VERSION


def _lines(path: Path) -> Iterator[tuple[int, str]]:
    """Non-blank lines; a shard cut off mid-write ends quietly at the cut."""
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for number, line in enumerate(fh, start=1):
                if line.strip():
                    yield number, line
    except (EOFError, zlib.error, gzip.BadGzipFile) as exc:
        log.warning("%s ends early (%s); later lines skipped", path.name, type(exc).__name__)
