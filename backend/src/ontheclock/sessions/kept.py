"""Copies of Sleeper's season projections and player list on the server's volume.

Both are held in memory, so without a copy a restart while Sleeper is down leaves an
ESPN draft without advice. After each good read they are written here; at start they are
loaded as *old*: used at once, while a fresh read is made in the background.

It is public Sleeper data only: no accounts, leagues or keys. Nothing here can fail the
server or a request: a file that can't be written or read is logged and left alone.
Every method blocks, so call it off the event loop (or before serving).
"""

from __future__ import annotations

import gzip
import json
import logging
import os
import re
import tempfile
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from ontheclock.adapters.espn.players import DepthPlayer, SleeperIndex, SleeperPlayer
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.domain.enums import Position

log = logging.getLogger(__name__)

SEASONS_KEPT = 2
_PROJECTIONS = re.compile(r"projections-(\d{4})\.json\.gz")
_PLAYERS = "players.json.gz"
_SCHEDULE = "schedule.json.gz"
MIN_SCHEDULE_ROWS = 200
"""A season's file has about 270 games; fewer is a cut-off copy and isn't used."""
_ROWS = TypeAdapter(list[SleeperStatRow])


def _listed(
    player_id: object, name: object, position: Any, team: Any, espn_id: Any, born: Any, more: Any
) -> SleeperPlayer:
    """One saved player. A copy saved before Yahoo was followed has no seventh value, and
    one saved before the depth chart was kept has no eighth and ninth."""
    known: dict[str, Any] = {
        "player_id": str(player_id),
        "name": str(name),
        "position": Position(position) if position is not None else None,
        "team": team,
        "espn_id": espn_id,
        "birth_date": date.fromisoformat(born) if born is not None else None,
        "yahoo_id": more[0] if more else None,
    }
    if len(more) > 2 and more[1] is not None and more[2] is not None:
        return DepthPlayer(**known, depth_spot=str(more[1]), depth_order=int(more[2]))
    return SleeperPlayer(**known)


class KeptCopies:
    def __init__(self, folder: Path | None) -> None:
        """``folder=None``: nothing is saved and there is nothing to load."""
        self.folder = folder

    def save_projections(
        self, season: str, rows: Iterable[SleeperStatRow], fetched_at: datetime
    ) -> None:
        """Save one season's rows, and drop all but the newest seasons."""
        if self.folder is None:
            return
        dumped = _ROWS.dump_python(list(rows), mode="json", exclude_defaults=True)
        self._write(f"projections-{season}.json.gz", fetched_at, dumped)
        for old in self.seasons()[:-SEASONS_KEPT]:
            try:
                (self.folder / f"projections-{old}.json.gz").unlink(missing_ok=True)
            except OSError as exc:
                log.warning("an old projections copy stays (%s)", type(exc).__name__)

    def seasons(self) -> list[str]:
        """The seasons there is a projections file of, oldest first."""
        if self.folder is None:
            return []
        try:
            names = os.listdir(self.folder)
        except OSError:
            return []
        return sorted(m.group(1) for name in names if (m := _PROJECTIONS.fullmatch(name)))

    def load_projections(self, season: str) -> tuple[tuple[SleeperStatRow, ...], datetime] | None:
        """The season's saved rows and when they were read from Sleeper."""
        name = f"projections-{season}.json.gz"
        read = self._read(name)
        if read is None:
            return None
        try:
            return tuple(_ROWS.validate_python(read[1])), read[0]
        except Exception as exc:
            _ignored(name, exc)
            return None

    def save_players(self, index: SleeperIndex, fetched_at: datetime) -> None:
        if self.folder is None:
            return
        players = [
            [
                p.player_id,
                p.name,
                p.position.value if p.position is not None else None,
                p.team,
                p.espn_id,
                p.birth_date.isoformat() if p.birth_date is not None else None,
                p.yahoo_id,
                getattr(p, "depth_spot", None),
                getattr(p, "depth_order", None),
            ]
            for p in index.players.values()
        ]
        self._write(_PLAYERS, fetched_at, players)

    def load_players(self) -> SleeperIndex | None:
        read = self._read(_PLAYERS)
        if read is None:
            return None
        try:
            return SleeperIndex(
                _listed(player_id, name, position, team, espn_id, born, more)
                for player_id, name, position, team, espn_id, born, *more in read[1]
            )
        except Exception as exc:
            _ignored(_PLAYERS, exc)
            return None

    def save_schedule(self, rows: list[dict[str, str]], fetched_at: datetime) -> None:
        """The last good NFL schedule file (rows as :mod:`ontheclock.waivers.matchup`
        reads them), for a start while the source is down."""
        if self.folder is None or len(rows) < MIN_SCHEDULE_ROWS:
            return
        self._write(_SCHEDULE, fetched_at, rows)

    def load_schedule(self) -> tuple[list[dict[str, str]], datetime] | None:
        read = self._read(_SCHEDULE)
        if read is None:
            return None
        rows = read[1]
        ok = (
            isinstance(rows, list)
            and len(rows) >= MIN_SCHEDULE_ROWS
            and all(
                isinstance(r, dict)
                and all(isinstance(k, str) and isinstance(v, str) for k, v in r.items())
                for r in rows
            )
        )
        if not ok:
            _ignored(_SCHEDULE, ValueError("not a schedule"))
            return None
        return rows, read[0]

    def clear_unfinished(self) -> None:
        """Remove what a write that never finished (a crash) left behind."""
        if self.folder is None:
            return
        try:
            for part in self.folder.glob("*.part"):
                part.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("unfinished copies stay (%s)", type(exc).__name__)

    def _write(self, name: str, fetched_at: datetime, data: object) -> None:
        """Written to a temporary name and then renamed, so a reader never sees half."""
        if self.folder is None:
            return
        part: str | None = None
        try:
            body = json.dumps(
                {"fetchedAt": fetched_at.isoformat(), "data": data}, separators=(",", ":")
            ).encode()
            self.folder.mkdir(parents=True, exist_ok=True)
            handle, part = tempfile.mkstemp(dir=self.folder, suffix=".part")
            with os.fdopen(handle, "wb") as out:
                out.write(gzip.compress(body, compresslevel=6))
                out.flush()
                os.fsync(out.fileno())
            os.replace(part, self.folder / name)
            part = None
        except Exception as exc:  # a full disk, say: the server goes on without the copy
            log.warning("could not keep %s (%s)", name, type(exc).__name__)
        finally:
            if part is not None:
                Path(part).unlink(missing_ok=True)

    def _read(self, name: str) -> tuple[datetime, Any] | None:
        if self.folder is None:
            return None
        try:
            saved = json.loads(gzip.decompress((self.folder / name).read_bytes()))
            fetched_at = datetime.fromisoformat(saved["fetchedAt"])
            if fetched_at.tzinfo is None:
                raise ValueError("no time zone")
            return fetched_at, saved["data"]
        except FileNotFoundError:
            return None
        except Exception as exc:
            _ignored(name, exc)
            return None


def _ignored(name: str, exc: Exception) -> None:
    log.warning("the kept copy %s is damaged and ignored (%s)", name, type(exc).__name__)
