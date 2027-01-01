"""Everything the server keeps on its volume, how much of it there is, and what may be
cleared when room runs short (docs/CAPACITY.md, "What is on the volume").

:data:`STORES` is the one list: a new file under the data folder needs an entry, or
``tests/unit/test_disk_stores.py`` fails. ``/healthz`` shows what each holds
(``diskUse``), counted in the background, never in a request.

Nothing that is the only copy of something is ever removed here.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import shutil
import stat
import time
from collections.abc import AsyncIterator, Iterator, Mapping
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Literal

from ontheclock.api.earlier_assets import is_asset_name, on_disk
from ontheclock.sessions.kept import KeptCopies

log = logging.getLogger(__name__)

EVERY_SECONDS = 600.0
"""How often the folder is counted."""
LOW_FREE_BYTES = 200_000_000
"""Under this much free, what can be made again is cleared (and the owner is told,
``deploy/server_alert.py``). Saving stops at 100 MB."""
EARLIER_KEPT_SECONDS = 2 * 24 * 60 * 60
"""Earlier versions' scripts this young stay even then: open pages ask for them."""
OTHER = "other"

Kind = Literal["only copy", "a person's", "public, fetched again", "made again"]

TOLD = "the owner is told"
"""At the limit, for a store that must not lose anything on its own."""


@dataclass(frozen=True)
class Store:
    name: str
    files: tuple[str, ...]
    """Patterns of paths under the data folder; ``*`` matches ``/`` too."""
    limit_mb: int
    at_limit: str
    kind: Kind


def _db(name: str, file: str, limit_mb: int, kind: Kind = "a person's") -> Store:
    # With its -wal, -shm, -journal and the reserve some keep beside them.
    return Store(name, (f"{file}*",), limit_mb, TOLD, kind)


STORES: tuple[Store, ...] = (
    Store("damaged", ("*.damaged-*",), 10, TOLD, "only copy"),
    _db("accounts", "accounts.sqlite3", 20),
    _db("phoneAlerts", "phone_alerts.sqlite3", 20),
    _db("leagueCopies", "espn_leagues.sqlite3", 20),
    _db("sharedDrafts", "imports.sqlite3", 20),
    _db("notes", "notes.sqlite3", 10),
    _db("followed", "followed.sqlite3", 5),
    _db("sharedRecaps", "shared_recaps.sqlite3", 10),
    _db("champions", "champions.sqlite3", 5),
    _db("adviceRecord", "advice_record.sqlite3", 20),
    _db("chanceLines", "chance_lines.sqlite3", 20),
    _db("calledPicks", "called.sqlite3", 10),
    _db("pickupRecord", "pickup_record.sqlite3", 20),
    _db("prizes", "prizes.sqlite3", 5),
    _db("lineupOrders", "lineup_orders.sqlite3", 10),
    _db("seasonPreviews", "season_previews.sqlite3", 5),
    _db("mondayMocks", "monday_mocks.sqlite3", 20),
    _db("pastDrafts", "past_years.sqlite3", 5),
    Store("pastYears", ("past_year/*",), 5, TOLD, "public, fetched again"),
    _db("tradeOffers", "trade_offers.sqlite3", 5),
    _db("picks", "picks.sqlite3", 10),
    _db("connector", "connector.sqlite3", 5),
    _db("yahoo", "yahoo.sqlite3", 5),
    _db("problems", "problems.sqlite3", 10),
    _db("usage", "usage.sqlite3", 10),
    _db("routeTimes", "route_times.json", 10, "only copy"),
    Store("espnNumbers", ("espn-numbers/*",), 20, "its oldest copies go", "only copy"),
    Store("captures", ("captures/*", "captures*"), 300, "saving stops", "only copy"),
    Store(
        "datedFiles",
        ("own_week/wednesday-*", "own_week/preseason-ranks-*"),
        20,
        TOLD,
        "only copy",
    ),
    Store("weeklyFiles", ("own_week/*",), 170, TOLD, "public, fetched again"),
    Store("keptSleeper", ("kept/*",), 40, TOLD, "public, fetched again"),
    Store("earlierScripts", ("earlier_assets/*",), 30, "the oldest go", "made again"),
    Store("models", ("bundle/*", "bundle.new/*", "bundle.old/*"), 120, TOLD, "made again"),
    Store("rewind", ("rewind/*",), 60, TOLD, "only copy"),
    _db("adpHistory", "adp_history.json", 10, "only copy"),
    _db("dynastyValues", "dynasty_values.json", 10, "only copy"),
    _db("clubChanges", "club_changes.json", 10, "only copy"),
    _db("depthChanges", "depth_changes.json", 10, "only copy"),
    _db("injuryChanges", "injury_changes.json", 10, "only copy"),
    _db("earlyPicks", "early_picks.json", 10, "only copy"),
    _db("headlines", "headlines.json", 10, "public, fetched again"),
    Store(
        "secrets",
        ("profile_exclusions*", "profile_salt*", "import_salt*"),
        1,
        TOLD,
        "only copy",
    ),
    Store("serverNotes", ("outside.json*", "watched.json*"), 1, TOLD, "made again"),
    Store("filesystem", ("lost+found/*",), 1, TOLD, "made again"),
)


def claims(path: str) -> Store | None:
    """The store a file belongs to; ``path`` is relative to the data folder."""
    return next((s for s in STORES if any(fnmatchcase(path, p) for p in s.files)), None)


def _walk(folder: Path, under: str = "") -> Iterator[tuple[str, int, bool]]:
    """``(relative path, bytes on disk, is a folder)`` of everything below ``folder``.
    What goes away during the count, or can't be read, is skipped. Links aren't
    followed."""
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return
    for entry in entries:
        try:
            found = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        path = f"{under}{entry.name}"
        is_folder = stat.S_ISDIR(found.st_mode)
        yield path, on_disk(found), is_folder
        if is_folder:
            yield from _walk(Path(entry.path), f"{path}/")


def measure(data: Path) -> dict[str, int]:
    """Bytes on disk by store name, with :data:`OTHER` for what no store claims. Disk
    blocks, not file lengths, so many small files count as what they take."""
    used: dict[str, int] = {}
    for path, size, is_folder in _walk(data):
        store = claims(f"{path}/" if is_folder else path)
        name = OTHER if store is None else store.name
        used[name] = used.get(name, 0) + size
    return used


def disk_use(data: Path, limits: Mapping[str, int]) -> dict[str, object]:
    """``diskUse`` on ``/healthz``: MB held by each store that holds anything, its limit,
    and the volume's own count to compare the sum with."""
    used = measure(data)
    limit_of = {s.name: limits.get(s.name, s.limit_mb) for s in STORES}
    stores = {
        name: {"usedMb": round(size / 1e6, 2), "limitMb": limit_of.get(name, 0)}
        for name, size in sorted(used.items(), key=lambda x: -x[1])
    }
    out: dict[str, object] = {"totalMb": round(sum(used.values()) / 1e6, 1), "stores": stores}
    with contextlib.suppress(OSError):
        volume = shutil.disk_usage(data)
        out["volumeMb"] = volume.total // 1_000_000
        out["volumeUsedMb"] = volume.used // 1_000_000
    return out


def _old_scripts(folder: Path, now: float) -> list[Path]:
    """Earlier versions' scripts old enough to go, oldest first."""
    old: list[tuple[float, Path]] = []
    with contextlib.suppress(OSError):
        for path in folder.iterdir():
            with contextlib.suppress(OSError):
                found = path.lstat()
                if (
                    stat.S_ISREG(found.st_mode)
                    and is_asset_name(path.name)
                    and now - found.st_mtime > EARLIER_KEPT_SECONDS
                ):
                    old.append((found.st_mtime, path))
    return [path for _, path in sorted(old)]


def _old_copies(folder: Path) -> list[Path]:
    """Kept Sleeper projections of seasons before the newest."""
    return [folder / f"projections-{s}.json.gz" for s in KeptCopies(folder).seasons()[:-1]]


def make_room(data: Path, earlier: Path | None, kept: Path | None) -> int:
    """With under :data:`LOW_FREE_BYTES` free, remove what can be made again, until there
    is that much: earlier scripts older than two days, then older kept Sleeper copies.
    Returns how many files went."""
    removed = 0
    try:
        if shutil.disk_usage(data).free >= LOW_FREE_BYTES:
            return 0
        going = [] if earlier is None else _old_scripts(earlier, time.time())
        going += [] if kept is None else _old_copies(kept)
        for path in going:
            if shutil.disk_usage(data).free >= LOW_FREE_BYTES:
                break
            path.unlink(missing_ok=True)
            removed += 1
    except OSError as exc:
        log.warning("disk room: not cleared (%s)", type(exc).__name__)
    if removed:
        log.warning("disk nearly full: removed %d files that can be made again", removed)
    return removed


class DiskKeeper:
    """Counts the data folder now and then, clearing room first when it runs short."""

    def __init__(
        self,
        data: Path,
        *,
        earlier: Path | None,
        kept: Path | None,
        limits: Mapping[str, int],
    ) -> None:
        self._data = data
        self._earlier = earlier
        self._kept = kept
        self._limits = dict(limits)
        self.shown: dict[str, object] | None = None
        """The last count; ``None`` until the first is done."""

    def count(self) -> None:
        make_room(self._data, self._earlier, self._kept)
        self.shown = disk_use(self._data, self._limits)

    async def run(self) -> None:
        while True:
            try:
                await asyncio.to_thread(self.count)
            except Exception:
                log.exception("disk use: not counted")
            await asyncio.sleep(EVERY_SECONDS)


@contextlib.asynccontextmanager
async def keeping(keeper: DiskKeeper | None) -> AsyncIterator[None]:
    task = None if keeper is None else asyncio.create_task(keeper.run(), name="disk-use")
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
