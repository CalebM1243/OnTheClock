"""One copy a week of ESPN's rest-of-season numbers, so a later season can measure them
(issue #602, docs/CAPTURES.md).

The waiver and trade pages value later weeks from ESPN's own average per game, which
ESPN rewrites every week and keeps no old copy of. The extension already sends it with
every League page read; the server keeps the latest one before each week's first
kickoff::

    <root>/<account>/<season>/<league tag>/w05.json.gz

A file holds the season, the week, when it was read, that week's first kickoff, the
league's ``scoringType`` and scoring rules, and per player: ESPN id, position, injury
status, this week's projection, season total left and average per game. **No team,
roster, owner, league name or league id**, and no player names. The account number is
the folder, so deleting the account deletes its copies.

The league tag keeps an account's leagues apart: a hash of the league id with a random
secret kept in ``<root>/.salt`` (never listed or served). Whoever holds the whole volume
could confirm a guessed league id with it.

* A later read of the same week replaces the file, unless the week has started.
* When the schedule can't be read, the first copy of the week is kept and not replaced,
  with ``firstKickoff`` null: whoever measures it checks ``takenAt`` against the
  schedule then.
* Nothing once the account's other files hold ``max_account_bytes``, and nothing with
  less than ``min_free_bytes`` left on the disk. When the store's other files hold
  ``max_bytes``, room is made from the account that uses the most (its oldest file that
  isn't the newest of its league or season), never from the oldest row of anyone; an
  account that has nothing to spare is never emptied, and the new file is not written.
* ``protect`` (the operator's accounts, always): their files never give way to others'
  reads. When nothing else can go, the new file is not written; files are deleted only
  once that is enough, after the disk and account checks.
* ``keep_for`` (set while sign-up is open to anyone): only those accounts are kept; for the
  others nothing is written.
* ``keeping=False`` (captures switched off) writes nothing; listing and deleting work.

**Draft day lists** (issue #761) share this store, its limits, its listing and its
deletion with the account::

    <root>/<account>/<season>/draft-lists/2027-08-27.json.gz

ESPN's draft list, average picks, auction values and whole-season projections as of the
day an ESPN draft room opens, which ESPN overwrites afterwards. One file per account,
season and UTC day (the last read of the day), written only before the season's first
kickoff and only when at least ``MIN_RANKED`` players have a rank. A file holds the season,
when it was read, the first kickoff and per player: ESPN id, position, ranks by kind,
auction values, average draft position, average auction price and season projection.
**No league, team, owner or player name.** An average draft position of 170.0 is ESPN's
"no data" and is stored as null; an older extension sends ranks only, and the rest is null.

The hash chain the Sleeper captures use doesn't fit here (files are replaced and
deleted); the list gives each file's SHA-256 instead.
"""

from __future__ import annotations

import gzip
import hashlib
import hmac
import json
import logging
import re
import secrets
import shutil
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ontheclock.adapters.espn.mapping import POSITIONS
from ontheclock.adapters.espn.schemas import EspnPlayer
from ontheclock.adapters.sleeper.snapshots import write_gzip_atomic
from ontheclock.waivers.espn import NFL_WEEKS, EspnWaiverSnapshot
from ontheclock.waivers.matchup import WeekLines

log = logging.getLogger(__name__)

FOLDER = "espn-numbers"
"""Beside the accounts file, so the copies can be deleted with their account whether or
not new ones are being written."""
MAX_ACCOUNT_BYTES = 5_000_000
"""One account's share (several seasons of several leagues), so made-up leagues or
seasons can't fill the store for everyone."""
SALT = ".salt"
TAG_LENGTH = 16
MAX_BYTES = 20_000_000
"""A copy is about 10 KB, so a season of one league is under 0.2 MB."""
_FILE = re.compile(
    r"\d{1,19}/\d{4}/(?:[0-9a-f]{16}/w\d{2}|draft-lists/\d{4}-\d{2}-\d{2})\.json\.gz"
)
DRAFT_LISTS = "draft-lists"
FILE_NAME = _FILE
"""Every name a copy can have, relative to the store's root (the PC's copy checks it)."""
MIN_RANKED = 200
"""Players with a rank a draft day list needs. A short answer is a failed read."""
MAX_LIST_PLAYERS = 700
MAX_LISTS_PER_ACCOUNT = 40
"""Files of one account (a made-up room opened every day for 40 days is plenty)."""
NO_DATA_ADP = 170.0
"""ESPN's average draft position for every player when it has none."""


@dataclass(frozen=True)
class Kept:
    file: str
    """Relative to the store's root."""
    size: int
    sha256: str
    """Of the file as stored (and as downloaded)."""


def copy_of(
    snapshot: EspnWaiverSnapshot, read_at: datetime, first_kickoff: datetime | None
) -> dict[str, Any] | None:
    """What is kept of a snapshot, or ``None`` when no player in it has a number. Built
    field by field, so nothing added to the snapshot later is kept unless added here."""
    players = [
        {
            "id": p.id,
            "position": _position(p.default_position_id),
            "injuryStatus": p.injury_status,
            "projected": p.projected,
            "seasonProjected": p.season_projected,
            "seasonPerGame": p.season_per_game,
        }
        for p in snapshot.players
        if (p.projected, p.season_projected, p.season_per_game) != (None, None, None)
    ]
    if not players:
        return None
    return {
        "season": snapshot.season,
        "week": snapshot.period,
        "takenAt": read_at.isoformat(),
        "firstKickoff": None if first_kickoff is None else first_kickoff.isoformat(),
        "scoringType": snapshot.scoring_type,
        "scoringItems": None
        if snapshot.scoring_items is None
        else [
            {
                "statId": item.stat_id,
                "points": item.points,
                "pointsOverrides": item.points_overrides,
            }
            for item in snapshot.scoring_items
        ],
        "players": players,
    }


def draft_list_of(
    players: Sequence[EspnPlayer],
    season: int,
    read_at: datetime,
    first_kickoff: datetime | None,
) -> dict[str, Any] | None:
    """What is kept of ESPN's rankings read, or ``None`` when fewer than ``MIN_RANKED``
    players have a rank. Built field by field: no name, team or league is kept."""
    ranked = sorted(
        (p for p in players if p.draft_ranks),
        key=lambda p: (min(p.draft_ranks.values()), p.id),
    )[:MAX_LIST_PLAYERS]
    if len(ranked) < MIN_RANKED:
        return None
    return {
        "season": season,
        "takenAt": read_at.isoformat(),
        "firstKickoff": None if first_kickoff is None else first_kickoff.isoformat(),
        "players": [
            {
                "id": p.id,
                "position": _position(p.default_position_id),
                "ranks": dict(sorted(p.draft_ranks.items())),
                "auctionValues": dict(sorted(p.auction_values.items())) or None,
                "averageDraftPosition": None if p.adp == NO_DATA_ADP else p.adp,
                "averageAuctionPrice": p.auction_average,
                "seasonProjection": p.season_projection,
            }
            for p in ranked
        ],
    }


NUMBER_FIELDS = ("auctionValues", "averageDraftPosition", "averageAuctionPrice", "seasonProjection")


def _kinds(payload: dict[str, Any]) -> set[str]:
    """Which kinds of number any player of a draft list has."""
    return {f for f in NUMBER_FIELDS if any(p.get(f) is not None for p in payload["players"])}


def _lacks_numbers(old_file: Path, new: dict[str, Any]) -> bool:
    """Whether the new list lacks a kind of number the file already has. An unreadable
    file counts as having none, so it is replaced."""
    try:
        old = json.loads(gzip.decompress(old_file.read_bytes()))
        return bool(_kinds(old) - _kinds(new))
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _position(position_id: int | None) -> str | None:
    position = None if position_id is None else POSITIONS.get(position_id)
    return None if position is None else position.value


def _bytes_under(folder: Path) -> int:
    return sum(path.stat().st_size for path in folder.rglob("*.gz"))


class EspnNumbers:
    """The files. Safe to call from any thread."""

    def __init__(
        self,
        root: Path,
        *,
        max_bytes: int = MAX_BYTES,
        max_account_bytes: int = MAX_ACCOUNT_BYTES,
        min_free_bytes: int = 0,
        keeping: bool = True,
        keep_for: Callable[[int], bool] | None = None,
        protect: Callable[[int], bool] | None = None,
    ) -> None:
        self.root = root
        self.keep_for = keep_for
        self.protect = protect
        self.max_account_bytes = max_account_bytes
        self.keeping = keeping
        self.max_bytes = max_bytes
        self.min_free_bytes = min_free_bytes
        self._lock = threading.Lock()

    def keep(
        self,
        account: int,
        league_id: str,
        snapshot: EspnWaiverSnapshot,
        read_at: datetime,
        lines: WeekLines | None,
    ) -> bool:
        """Keep this week's copy if it should be; whether it was written. ``lines``:
        the week's games. Never raises: a copy is never worth failing a request for."""
        try:
            return self._keep(account, league_id, snapshot, read_at, lines)
        except Exception as exc:  # a boundary: full disk, unwritable volume, anything
            log.warning("espn weekly numbers: not saved (%s)", type(exc).__name__)
            return False

    def _keep(
        self,
        account: int,
        league_id: str,
        snapshot: EspnWaiverSnapshot,
        read_at: datetime,
        lines: WeekLines | None,
    ) -> bool:
        if not self.keeping or snapshot.period > NFL_WEEKS or not self._wanted(account):
            return False
        kickoffs = [] if lines is None else [game.kickoff for game in lines.games.values()]
        first = min(kickoffs, default=None)
        if first is not None and read_at >= first:
            return False
        payload = copy_of(snapshot, read_at, first)
        if payload is None:
            return False
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            target = self.root / str(account) / str(snapshot.season) / self._tag(league_id)
            target /= f"w{snapshot.period:02d}.json.gz"
            old = target.stat().st_size if target.exists() else None
            if first is None and old is not None:
                return False
            freed = old or 0  # a replacement frees the old file
            if not self._admit(account, target, freed, "espn weekly numbers"):
                return False
            write_gzip_atomic(target, payload)
        return True

    def keep_draft_list(
        self,
        account: int,
        season: int,
        players: Sequence[EspnPlayer],
        read_at: datetime,
        first_kickoff: datetime | None,
    ) -> bool:
        """Keep the day's draft list if it should be; whether it was written. The last
        read of a UTC day replaces the first. Never raises: it is never worth failing
        or slowing a draft for."""
        try:
            return self._keep_draft_list(account, season, players, read_at, first_kickoff)
        except Exception as exc:  # a boundary: full disk, unwritable volume, anything
            log.warning("espn draft list: not saved (%s)", type(exc).__name__)
            return False

    def _keep_draft_list(
        self,
        account: int,
        season: int,
        players: Sequence[EspnPlayer],
        read_at: datetime,
        first_kickoff: datetime | None,
    ) -> bool:
        if not self.keeping or not 2020 <= season <= read_at.year + 1 or not self._wanted(account):
            return False
        if first_kickoff is not None and read_at >= first_kickoff:
            return False
        payload = draft_list_of(players, season, read_at, first_kickoff)
        if payload is None:
            return False
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            folder = self.root / str(account) / str(season) / DRAFT_LISTS
            target = folder / f"{read_at.astimezone(UTC).date().isoformat()}.json.gz"
            old = target.stat().st_size if target.exists() else None
            if old is not None and _lacks_numbers(target, payload):
                return False  # draft day can't be read again: a poorer read never replaces
            if old is None and self._lists_of(account) >= MAX_LISTS_PER_ACCOUNT:
                log.warning("espn draft list: not saved (the account has the most it may keep)")
                return False
            freed = old or 0
            if not self._admit(account, target, freed, "espn draft list"):
                return False
            write_gzip_atomic(target, payload)
        return True

    def _wanted(self, account: int) -> bool:
        return self.keep_for is None or self.keep_for(account)

    def _admit(self, account: int, target: Path, freed: int, what: str) -> bool:
        """Whether a file of ``account`` may be written to ``target`` (replacing ``freed``
        bytes): its own limit, then the disk, then the store's total, for which others'
        files are deleted only once that is enough. Called under the lock."""
        if _bytes_under(self.root / str(account)) - freed >= self.max_account_bytes:
            log.warning("%s: not saved (the account is full)", what)
            return False
        if shutil.disk_usage(self.root).free < self.min_free_bytes:
            log.warning("%s: not saved (the disk is nearly full)", what)
            return False
        if not self._make_room(target, freed):
            log.warning("%s: not saved (the store is full)", what)
            return False
        return True

    def _make_room(self, target: Path, freed: int) -> bool:
        """Delete what the plan says, only once it is enough; whether there is room."""
        plan = self._plan_room(target, freed)
        if plan is None:
            return False
        for path in plan:
            path.unlink(missing_ok=True)
        return True

    def _plan_room(self, target: Path, freed: int) -> list[Path] | None:
        """The files to delete so the store, minus the ``freed`` bytes of a file about to
        be replaced, is under ``max_bytes``: ``[]`` when it already is, ``None`` when
        nothing may give enough way. Nothing is deleted here. Called under the lock.

        Room comes from the account that uses the most, oldest file first, and only from
        a file that has a newer one of its league (or season, for draft lists), so no
        one's only league goes. The operator's files (``protect``) never give way."""
        over = _bytes_under(self.root) - freed - self.max_bytes + 1
        if over <= 0:
            return []
        spare: dict[int, list[tuple[float, str, Path, int]]] = {}
        used: dict[int, int] = {}
        for folder in self.root.iterdir():
            if not (folder.is_dir() and folder.name.isdecimal()):
                continue
            account = int(folder.name)
            if self.protect is not None and self.protect(account):
                continue
            groups: dict[Path, list[tuple[float, str, Path, int]]] = {}
            total = 0
            for path in folder.rglob("*.gz"):
                info = path.stat()
                total += info.st_size
                if path != target:
                    groups.setdefault(path.parent, []).append(
                        (info.st_mtime, path.name, path, info.st_size)
                    )
            used[account] = total
            spare[account] = sorted(
                item for group in groups.values() for item in sorted(group)[:-1]
            )
            spare[account].sort()
        chosen: list[Path] = []
        while over > 0:
            candidates = [a for a in used if spare[a]]
            if not candidates:
                return None
            heaviest = max(candidates, key=lambda a: (used[a], -a))
            _, _, path, size = spare[heaviest].pop(0)
            used[heaviest] -= size
            over -= size
            chosen.append(path)
        return chosen

    def _lists_of(self, account: int) -> int:
        return sum(1 for _ in (self.root / str(account)).glob(f"*/{DRAFT_LISTS}/*.gz"))

    def _tag(self, league_id: str) -> str:
        """Names a league's folder without its id. Called under the lock."""
        path = self.root / SALT
        salt = path.read_bytes() if path.exists() else b""
        if len(salt) != 32:
            salt = secrets.token_bytes(32)
            temporary = path.with_name(SALT + ".part")
            temporary.write_bytes(salt)
            temporary.replace(path)
        return hmac.new(salt, league_id.encode(), hashlib.sha256).hexdigest()[:TAG_LENGTH]

    def used_bytes(self) -> int:
        """What the copies hold now, in all."""
        with self._lock:
            return _bytes_under(self.root) if self.root.exists() else 0

    def files(self) -> list[Kept]:
        with self._lock:
            found = sorted(self.root.rglob("*.gz")) if self.root.exists() else []
            return [
                Kept(
                    path.relative_to(self.root).as_posix(),
                    path.stat().st_size,
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                )
                for path in found
            ]

    def path_of(self, relative: str) -> Path | None:
        """The kept file at ``relative``, or ``None``. Only this layout's names."""
        if not _FILE.fullmatch(relative):
            return None
        path = self.root / relative
        return path if path.is_file() else None

    def count(self, account: int) -> int:
        return sum(1 for _ in (self.root / str(account)).rglob("*.gz"))

    def forget(self, account: int) -> int:
        """Delete the account's copies; how many. Raises if they can't be deleted, so
        an account is never deleted with them left behind."""
        with self._lock:
            folder = self.root / str(account)
            if not folder.exists():
                return 0
            gone = self.count(account)
            shutil.rmtree(folder)
            return gone
