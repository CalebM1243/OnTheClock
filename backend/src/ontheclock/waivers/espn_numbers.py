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
* Nothing once the account's other files hold ``max_account_bytes`` or the store's other
  files ``max_bytes``, and nothing with less than ``min_free_bytes`` left on the disk.
* ``keeping=False`` (captures switched off) writes nothing; listing and deleting work.

The hash chain the Sleeper captures use doesn't fit here (files are replaced and
deleted); the list gives each file's SHA-256 instead.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import shutil
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from ontheclock.adapters.espn.mapping import POSITIONS
from ontheclock.adapters.sleeper.snapshots import write_gzip_atomic
from ontheclock.waivers.espn import NFL_WEEKS, EspnWaiverSnapshot
from ontheclock.waivers.matchup import WeekLines

log = logging.getLogger(__name__)

FOLDER = "espn-numbers"
"""Beside the accounts file, so the copies can be deleted with their account whether or
not new ones are being written."""
MAX_ACCOUNT_BYTES = 3_000_000
"""One account's share (several seasons of several leagues), so made-up leagues or
seasons can't fill the store for everyone."""
SALT = ".salt"
TAG_LENGTH = 16
MAX_BYTES = 20_000_000
"""A copy is about 10 KB, so a season of one league is under 0.2 MB."""
_FILE = re.compile(r"\d{1,19}/\d{4}/[0-9a-f]{16}/w\d{2}\.json\.gz")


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


def _position(position_id: int) -> str | None:
    position = POSITIONS.get(position_id)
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
    ) -> None:
        self.root = root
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
        if not self.keeping or snapshot.period > NFL_WEEKS:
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
            if (
                _bytes_under(self.root) - freed >= self.max_bytes
                or _bytes_under(self.root / str(account)) - freed >= self.max_account_bytes
            ):
                log.warning("espn weekly numbers: not saved (the store or the account is full)")
                return False
            if shutil.disk_usage(self.root).free < self.min_free_bytes:
                log.warning("espn weekly numbers: not saved (the disk is nearly full)")
                return False
            write_gzip_atomic(target, payload)
        return True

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
