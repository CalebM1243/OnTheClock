"""One copy a week of ESPN's rest-of-season numbers, so a later season can measure them
(issue #602, docs/CAPTURES.md).

The waiver and trade pages value later weeks from ESPN's own average per game, which
ESPN rewrites every week and keeps no old copy of. The extension already sends it with
every League page read; the server keeps the latest one before each week's first
kickoff::

    <root>/<account>/<season>/w05.json.gz

A file holds the season, the week, when it was read, that week's first kickoff, the
league's ``scoringType`` and per player: ESPN id, position, injury status, this week's
projection, season total left and average per game. **No team, roster, owner, league
name or league id**, and no player names. The account number is the folder, so deleting
the account deletes its copies.

* A later read of the same week replaces the file, unless the week has started.
* When the schedule can't be read, the first copy of the week is kept and not replaced,
  with ``firstKickoff`` null: whoever measures it checks ``takenAt`` against the
  schedule then.
* A read never gets past ``max_bytes`` in all, or writes with less than
  ``min_free_bytes`` left on the disk.

One copy per account and week: someone with two ESPN leagues keeps the one read last.
The hash chain the Sleeper captures use doesn't fit here (files are replaced and
deleted); the list gives each file's SHA-256 instead.
"""

from __future__ import annotations

import hashlib
import logging
import re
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
"""Beside the Sleeper captures' folder, not in it (their size limit is their own)."""
MAX_BYTES = 20_000_000
"""A copy is about 10 KB, so a season of one account is under 0.2 MB."""
_FILE = re.compile(r"\d{1,19}/\d{4}/w\d{2}\.json\.gz")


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
        "players": players,
    }


def _position(position_id: int) -> str | None:
    position = POSITIONS.get(position_id)
    return None if position is None else position.value


class EspnNumbers:
    """The files. Safe to call from any thread."""

    def __init__(self, root: Path, *, max_bytes: int = MAX_BYTES, min_free_bytes: int = 0) -> None:
        self.root = root
        self.max_bytes = max_bytes
        self.min_free_bytes = min_free_bytes
        self._lock = threading.Lock()

    def keep(
        self,
        account: int,
        snapshot: EspnWaiverSnapshot,
        read_at: datetime,
        lines: WeekLines | None,
    ) -> bool:
        """Keep this week's copy if it should be; whether it was written. ``lines``:
        the week's games. Never raises: a copy is never worth failing a request for."""
        try:
            return self._keep(account, snapshot, read_at, lines)
        except Exception as exc:  # a boundary: full disk, unwritable volume, anything
            log.warning("espn weekly numbers: not saved (%s)", type(exc).__name__)
            return False

    def _keep(
        self,
        account: int,
        snapshot: EspnWaiverSnapshot,
        read_at: datetime,
        lines: WeekLines | None,
    ) -> bool:
        if snapshot.period > NFL_WEEKS:
            return False
        kickoffs = [] if lines is None else [game.kickoff for game in lines.games.values()]
        first = min(kickoffs, default=None)
        if first is not None and read_at >= first:
            return False
        payload = copy_of(snapshot, read_at, first)
        if payload is None:
            return False
        with self._lock:
            target = self.root / str(account) / str(snapshot.season)
            target /= f"w{snapshot.period:02d}.json.gz"
            old = target.stat().st_size if target.exists() else None
            if first is None and old is not None:
                return False
            self.root.mkdir(parents=True, exist_ok=True)
            # A replacement frees the old file, so only a new one can pass the limit.
            if old is None and self._stored_bytes() >= self.max_bytes:
                log.warning("espn weekly numbers: not saved (the store is full)")
                return False
            if shutil.disk_usage(self.root).free < self.min_free_bytes:
                log.warning("espn weekly numbers: not saved (the disk is nearly full)")
                return False
            write_gzip_atomic(target, payload)
        return True

    def _stored_bytes(self) -> int:
        return sum(path.stat().st_size for path in self.root.rglob("*.gz"))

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
