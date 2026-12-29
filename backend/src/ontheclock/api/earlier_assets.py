"""The script files of earlier versions, kept on the volume for a few days (#1602).

Each build names its scripts after what is in them, so an update removes the files a page
opened before it still asks for when a part of it is first used. With a folder for them
(``ONTHECLOCK_EARLIER_ASSETS_DIR``), every start copies its own ``assets/`` scripts there
(and dates them again daily while it runs),
and ``/app/assets/NAME`` answers from that folder when this build has no such file.

Only scripts and style sheets, never a page: an old HTML page must not be served.
Nothing here may stop or slow the server: a folder that can't be written is logged once
and left alone.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import shutil
import stat
import time
from collections.abc import AsyncIterator
from pathlib import Path

from ontheclock.api.packed import PackedFiles

log = logging.getLogger(__name__)

KEEP_SECONDS = 7 * 24 * 60 * 60
"""A file no running server has used for this long is removed."""
RENEW_SECONDS = 24 * 60 * 60
"""How often a running server dates its own files again, so a version that ran for weeks
still has them after the update."""
MAX_BYTES = 28_000_000
"""Above this, on disk (:func:`on_disk`), the oldest go first. It stays under the 30 MB
``disk_stores.py`` expects. One version is about 3 MB of files and 4 on disk (400 small
files), so file lengths would count a quarter too little. It was 60 MB of lengths, a
seventh of the volume on the server."""
MIN_FREE_BYTES = 100 * 1024 * 1024
"""Nothing is copied with less room than this left: the accounts live on the same volume."""

_NAME = re.compile(r"[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*\.(js|css)")
"""Build names such as ``player-pic.styles-GfCZVpX3.js``: no leading or double dot."""
_PART = ".part"


def is_asset_name(name: str) -> bool:
    return _NAME.fullmatch(name) is not None


def on_disk(found: os.stat_result) -> int:
    """The bytes a file takes on the volume: whole blocks, not its length."""
    return found.st_blocks * 512


def _plain_file(path: Path) -> os.stat_result | None:
    """The file's status, if it is a regular file itself (not a link to one)."""
    try:
        found = path.lstat()
    except OSError:
        return None
    return found if stat.S_ISREG(found.st_mode) else None


def _clean(folder: Path, current: frozenset[str], now: float) -> None:
    """Remove what no server has used for :data:`KEEP_SECONDS`, then the oldest above
    :data:`MAX_BYTES`. This build's files are never removed. A file that is already gone
    (two servers run for a moment during an update) is no error."""
    total = 0
    older: list[tuple[float, int, Path]] = []
    for path in folder.iterdir():
        found = _plain_file(path)
        ours = is_asset_name(path.name) or path.name.endswith(_PART)
        if found is None or not ours:
            continue
        if path.name in current:
            total += on_disk(found)
        elif now - found.st_mtime > KEEP_SECONDS:
            path.unlink(missing_ok=True)
        else:
            total += on_disk(found)
            older.append((found.st_mtime, on_disk(found), path))
    for _, size, path in sorted(older):
        if total <= MAX_BYTES:
            break
        path.unlink(missing_ok=True)
        total -= size


def _copy(source: Path, target: Path) -> None:
    """Under another name first, so a stop in the middle leaves no half file."""
    part = target.with_name(f"{target.name}.{os.getpid()}{_PART}")
    try:
        shutil.copyfile(source, part)
        os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)


def keep(assets: Path, folder: Path) -> None:
    """Put this build's scripts (``assets``) in ``folder``, date them now, and clean."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        current = frozenset(
            p.name for p in assets.iterdir() if is_asset_name(p.name) and _plain_file(p)
        )
        now = time.time()
        _clean(folder, current, now)
        for name in sorted(current):
            source, target = assets / name, folder / name
            kept = _plain_file(target)
            if kept is None or kept.st_size != source.stat().st_size:
                if shutil.disk_usage(folder).free < MIN_FREE_BYTES:
                    log.warning("earlier versions' scripts: not kept, the volume is nearly full")
                    return
                _copy(source, target)
            os.utime(target, (now, now))
        _clean(folder, current, now)  # again: this build's own now count toward the size
    except OSError as exc:
        log.warning("earlier versions' scripts: not kept (%s)", type(exc).__name__)


class AssetFiles(PackedFiles):
    """This build's ``assets/``, then the scripts kept from earlier ones."""

    def __init__(self, assets: Path, folder: Path) -> None:
        super().__init__(directory=assets, check_dir=False)
        self._earlier = folder

    def lookup_path(self, path: str) -> tuple[str, os.stat_result | None]:
        full, found = super().lookup_path(path)
        if found is not None or not is_asset_name(path):
            return full, found
        kept = self._earlier / path
        status = _plain_file(kept)
        return ("", None) if status is None else (str(kept), status)


@contextlib.asynccontextmanager
async def keeping(dashboard: Path | None, folder: Path | None) -> AsyncIterator[None]:
    """:func:`keep` in the background once the server starts and then every
    :data:`RENEW_SECONDS`, when both are set."""
    stop = asyncio.Event()
    task = None
    if dashboard is not None and folder is not None:
        work = _renewing(dashboard / "assets", folder, stop)
        task = asyncio.create_task(work, name="keep-earlier-assets")
    try:
        yield
    finally:
        stop.set()
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)


async def _renewing(assets: Path, folder: Path, stop: asyncio.Event) -> None:
    """Once, then again after each wait, until ``stop``. A copy under way is finished."""
    while True:
        await asyncio.to_thread(keep, assets, folder)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), RENEW_SECONDS)
        if stop.is_set():
            return
