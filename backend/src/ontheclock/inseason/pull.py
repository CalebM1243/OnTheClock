"""``ontheclock admin captures pull``: copying the server's in-season captures to this
computer (docs/CAPTURES.md, "Getting the files").

The copy is a folder :class:`~ontheclock.inseason.store.CaptureStore` opens directly,
with the server's manifest lines kept byte for byte, so its hash chain and head are the
server's. It only ever grows:

* the manifest is read from the first line not held here, and every new line is checked
  before anything is written: the local lines must be a prefix of the server's (the first
  new line's ``prev`` is the hash of our last one), the chain must hold through the new
  lines, and it must end in the head the server states. A record that was rebuilt or cut
  short on the server is refused and the local copy left as it is;
* each file is checked against its line's hash, written under a temporary name and
  renamed, and only then is its line appended, so a stopped run goes on where it was.

A record the server no longer continues (it started again on an empty disk) is refused
and the copy left alone, but the ESPN numbers and Wednesday files are still copied and the
run still exits 1. ``new_record=True`` (``--new-record``, only ever chosen by hand) closes
the held copy as ``before-<date>/`` in the same folder (still a store :class:`CaptureStore`
opens and verifies) and starts a fresh copy of the server's new record beside it.

Nothing the server sends is trusted: paths must be capture file names inside the folder,
sizes and times are bounded, redirects are not followed.
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import zlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx

from ontheclock.adapters.sleeper.snapshots import SnapshotError, content_hash
from ontheclock.inseason.store import (
    MANIFEST,
    MAX_FILE_BYTES,
    Capture,
    CaptureError,
    CaptureStore,
    line_hash,
)
from ontheclock.waivers.espn_numbers import FILE_NAME as ESPN_FILE_NAME
from ontheclock.waivers.wednesday.files import FILE_NAME as WEDNESDAY_FILE_NAME

RATE_LIMITED = 3
"""Exit code when the server keeps turning calls away for rate (429)."""

CALL_SECONDS = 120.0
RUN_SECONDS = 30 * 60.0
"""Under the store lock's stale age, so two runs never overlap."""
MAX_PAGE_BYTES = 5_000_000
MAX_DOWNLOAD_BYTES = 20_000_000
"""One file as sent (gzipped); real ones are about 0.1 MB."""
MAX_RUN_BYTES = 500_000_000
MIN_FREE_BYTES = 100_000_000
MAX_PAGES = 500
TRIES_WHEN_LIMITED = 5
MAX_WAIT_SECONDS = 120.0

ROUTE = "/api/v1/admin/captures"
ARCHIVE_PREFIX = "before-"
USE_NEW_RECORD = (
    "Only if the server is known to have lost its disk: run again with --new-record, "
    "which keeps the held copy as before-<date>/ and starts a new one. Otherwise do not."
)


class PullError(Exception):
    """Why a pull stopped. The text never holds the token or anything the server sent."""

    exit_code = 1
    status: int | None = None
    """The HTTP status the server answered, when that is why."""


class RateLimitedError(PullError):
    exit_code = RATE_LIMITED


class RecordRefusedError(PullError):
    """The server's record is not the one held here, or the one held is damaged. The
    other files (ESPN numbers, Wednesday files) are still copied; the server is not told
    "copied"."""

    other_record = False
    """The refusal of a record that does not continue the held one (cut, rebuilt, or
    from an empty disk): the only kind ``--new-record`` may answer."""


class OtherRecordError(RecordRefusedError):
    other_record = True


@dataclass
class Pulled:
    lines: int = 0
    files: int = 0
    bytes: int = 0
    head: str = ""
    stores: int = 0
    """Files of the ESPN numbers and the Wednesday files copied (new or changed)."""
    notes: list[str] = field(default_factory=list)
    """One line each for what was skipped or left alone, for the person running it."""


@dataclass(frozen=True)
class Limits:
    call_seconds: float = CALL_SECONDS
    run_seconds: float = RUN_SECONDS
    page_bytes: int = MAX_PAGE_BYTES
    file_bytes: int = MAX_DOWNLOAD_BYTES
    run_bytes: int = MAX_RUN_BYTES
    min_free_bytes: int = MIN_FREE_BYTES


class _Server:
    def __init__(
        self,
        client: httpx.AsyncClient,
        limits: Limits,
        sleep: Callable[[float], Awaitable[None]],
    ) -> None:
        self.client = client
        self.limits = limits
        self.sleep = sleep
        self.received = 0

    async def get(self, path: str, params: dict[str, str | int], cap: int, what: str) -> bytes:
        """The body of a 200 answer, at most ``cap`` bytes, within the time limit."""
        for attempt in range(1, TRIES_WHEN_LIMITED + 1):
            try:
                async with asyncio.timeout(self.limits.call_seconds):
                    async with self.client.stream("GET", path, params=params) as response:
                        if response.status_code == 200:
                            return await self._body(response, cap, what)
                        status = response.status_code
                        retry_after = response.headers.get("retry-after", "")
            except TimeoutError:
                raise PullError(f"{what}: the server took too long") from None
            except httpx.HTTPError as exc:
                # The type only: some of these messages quote the request's headers.
                raise PullError(f"{what}: the connection failed ({type(exc).__name__})") from None
            if status != 429:
                error = PullError(f"{what}: {_refusal(status)}")
                error.status = status
                raise error
            if attempt < TRIES_WHEN_LIMITED:
                wait = float(retry_after) if retry_after.isdecimal() else 5.0
                await self.sleep(min(max(wait, 1.0), MAX_WAIT_SECONDS))
        raise RateLimitedError(
            f"{what}: the server's rate limit still refused after {TRIES_WHEN_LIMITED} tries; "
            "run it again later, it goes on where it stopped"
        )

    async def _body(self, response: httpx.Response, cap: int, what: str) -> bytes:
        if response.headers.get("content-encoding", "identity") != "identity":
            raise PullError(f"{what}: the answer is compressed though that was not asked for")
        body = bytearray()
        async for chunk in response.aiter_raw():
            body += chunk
            if len(body) > cap:
                raise PullError(f"{what}: larger than {cap} bytes")
        self.received += len(body)
        if self.received > self.limits.run_bytes:
            raise PullError(
                f"this run received {self.limits.run_bytes} bytes, its limit; run it again to go on"
            )
        return bytes(body)


def _refusal(status: int) -> str:
    if status in (401, 403):
        return f"the server refused the token ({status})"
    if status == 404:
        return "not found (404): the server keeps no captures, or has lost this file"
    if 300 <= status < 400:
        return f"the server answered with a redirect ({status}), which is not followed"
    return f"the server answered {status}"


# ------------------------------------------------------------------ the manifest


def _checked_line(entry: Any) -> tuple[Capture, str]:
    """A server entry as the manifest line it came from (``Capture.to_json``'s form)."""
    if not isinstance(entry, dict):
        raise PullError("the server sent a manifest line that is not an object")
    try:
        line = json.dumps(entry, sort_keys=True)
        capture = Capture.from_json(line)
    except (CaptureError, ValueError, TypeError, OverflowError, RecursionError):
        raise PullError("the server sent a manifest line that cannot be read") from None
    if capture.to_json() != line:
        raise PullError("the server sent a manifest line in an unknown form")
    name = rf"{re.escape(capture.kind)}/{re.escape(capture.key)}/[0-9]{{8}}T[0-9]{{6}}Z\.json\.gz"
    if not re.fullmatch(name, capture.file):
        raise PullError("the server named a file that is not a capture file of its line")
    return capture, line


async def _new_lines(server: _Server, held: list[Capture], head: str) -> list[tuple[Capture, str]]:
    """Every server line after the ones held, checked to continue them."""
    found: list[tuple[Capture, str]] = []
    last_time = held[-1].taken_at if held else None
    for _ in range(MAX_PAGES):
        since = len(held) + len(found)
        body = await server.get(ROUTE, {"since": since}, server.limits.page_bytes, "manifest")
        try:
            page = json.loads(body)
            entries, total = page["entries"], int(page["total"])
            problems, server_head = list(page["chainProblems"]), str(page["head"])
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
            raise PullError("manifest: not the answer expected (is --server right?)") from None
        if problems:
            raise RecordRefusedError(
                f"the server says its record is damaged ({len(problems)} problem(s)); "
                "nothing was changed"
            )
        if total < since:
            raise OtherRecordError(
                f"the server has {total} lines, fewer than the {since} known here: its record "
                f"was cut or rebuilt; nothing was changed. {USE_NEW_RECORD}"
            )
        if not isinstance(entries, list):
            raise PullError("manifest: not the answer expected")
        for entry in entries:
            capture, line = _checked_line(entry)
            if capture.prev != head or (last_time is not None and capture.taken_at < last_time):
                raise OtherRecordError(
                    "the server's record does not continue the one here (rebuilt or edited); "
                    f"nothing was changed. {USE_NEW_RECORD}"
                )
            head, last_time = line_hash(line), capture.taken_at
            found.append((capture, line))
        if len(held) + len(found) >= total and server_head == head:
            return found
        # A capture can be added between the server reading the lines and its head: ask
        # again from the new end. No further line then means the records differ.
        if not entries:
            raise OtherRecordError(
                "the server's head is not the end of this record (rebuilt or edited); "
                f"nothing was changed. {USE_NEW_RECORD}"
            )
    raise PullError("the manifest has more pages than expected")


# ------------------------------------------------------------------ the files


def _matches(data: bytes, sha256: str) -> bool:
    """Whether the gzipped ``data`` holds the payload with this hash, as
    :meth:`CaptureStore.load` checks it."""
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb") as handle:
            raw = handle.read(MAX_FILE_BYTES + 1)
        return len(raw) <= MAX_FILE_BYTES and content_hash(json.loads(raw)) == sha256
    except (OSError, EOFError, zlib.error, ValueError, RecursionError):
        return False


def _held_file(target: Path, sha256: str) -> bool:
    if not target.is_file() or target.stat().st_size > MAX_DOWNLOAD_BYTES:
        return False
    return _matches(target.read_bytes(), sha256)


def _write(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".part")
    try:
        with temporary.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())  # on disk before its name is
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _archive_name(root: Path, manifest: bytes, today: date) -> Path:
    """The folder to close the held copy in: ``before-<date>``, or the one an earlier,
    stopped run started for this same record, else the next free ``-2``, ``-3``..."""
    for number in range(1, 1000):
        suffix = "" if number == 1 else f"-{number}"
        folder = root / f"{ARCHIVE_PREFIX}{today.isoformat()}{suffix}"
        marker = folder / MANIFEST
        if not folder.exists():
            return folder
        if not marker.exists() or marker.read_bytes() == manifest:
            return folder  # started by a run that stopped, or finished for this record
    raise PullError("too many before-<date> folders; remove old ones")


def _archive_record(store: CaptureStore, today: date, pulled: Pulled) -> None:
    """Closes the held record as ``before-<date>/``: its files and manifest are copied
    there (the manifest last, which makes the folder complete), checked with the same
    chain check, and only then removed from here. A stop at any point leaves either the
    old copy whole in place or a complete one in the new folder; running it again
    finishes."""
    root = store.root
    manifest = store.manifest.read_bytes()
    held = store.entries()
    target = _archive_name(root, manifest, today)
    # The old copy is whole until its manifest is removed, the last step but the cleanup.
    for capture in held:
        source = store.path_of(capture.file)
        destination = target / capture.file
        if not source.is_file():
            if not destination.is_file():
                pulled.notes.append(f"{capture.file} was already missing here; not archived")
            continue
        if not destination.is_file() or destination.read_bytes() != source.read_bytes():
            _write(destination, source.read_bytes())
    _write(target / MANIFEST, manifest)
    closed = CaptureStore(target)
    if closed.verify() or closed.head() != store.head():
        raise PullError(f"the archived copy in {target.name} did not check out; nothing was moved")
    store.manifest.unlink()
    _remove_archived(root, closed)
    pulled.notes.append(
        f"the held record ({len(held)} lines) is closed as {target.name}/; a new copy starts here"
    )


def _remove_archived(root: Path, closed: CaptureStore) -> None:
    """Removes from ``root`` the capture files an archive holds in the same form."""
    for capture in closed.entries():
        source = root / capture.file
        kept = closed.path_of(capture.file)
        try:
            if source.is_file() and kept.is_file() and source.read_bytes() == kept.read_bytes():
                source.unlink()
                for parent in source.parents:
                    if parent == root:
                        break
                    try:
                        parent.rmdir()
                    except OSError:
                        break
        except OSError:
            continue  # tried again by the next run


def _finish_archives(store: CaptureStore) -> None:
    """A run stopped after the manifest moved but before the old files were removed: the
    leftovers are removed now (only files an archive holds byte for byte)."""
    root = store.root
    if not root.is_dir():
        return
    held = store.manifest.read_bytes() if store.manifest.exists() else None
    for folder in sorted(root.glob(f"{ARCHIVE_PREFIX}*")):
        marker = folder / MANIFEST
        if not folder.is_dir() or not marker.is_file() or marker.read_bytes() == held:
            continue  # not an archive, or one still being made from this very record
        closed = CaptureStore(folder)
        try:
            if closed.verify():
                continue
            _remove_archived(root, closed)
        except SnapshotError:
            continue


async def _pull(
    server: _Server,
    store: CaptureStore,
    pulled: Pulled,
    *,
    new_record: bool = False,
    today: date | None = None,
) -> None:
    _finish_archives(store)
    if store.verify():
        raise RecordRefusedError(
            f"the copy in {store.root} is damaged; move it aside and pull again"
        )
    held = store.entries()
    try:
        found = await _new_lines(server, held, store.head())
    except OtherRecordError:
        if not (new_record and held):
            raise
        # Asked for by hand: the server's record is another one. Close the old copy.
        _archive_record(store, today or datetime.now(UTC).date(), pulled)
        held = store.entries()
        found = await _new_lines(server, held, store.head())
    hashes = {capture.file: capture.sha256 for capture in held}
    pulled.head = store.head()
    for capture, line in found:
        target = store.path_of(capture.file)
        if hashes.get(capture.file, capture.sha256) != capture.sha256:
            raise PullError(f"{capture.file} is named again with other contents")
        if not _held_file(target, capture.sha256):
            if shutil.disk_usage(store.root).free < server.limits.min_free_bytes:
                raise PullError("the disk is nearly full; not saving")
            data = await server.get(
                f"{ROUTE}/file", {"path": capture.file}, server.limits.file_bytes, capture.file
            )
            if not _matches(data, capture.sha256):
                raise PullError(f"{capture.file} does not match its manifest hash; not kept")
            _write(target, data)
            pulled.files += 1
            pulled.bytes += len(data)
        store.append_copied(capture)
        hashes[capture.file] = capture.sha256
        pulled.lines += 1
        pulled.head = line_hash(line)


async def pull(
    base: str,
    token: str,
    out: Path,
    *,
    pulled: Pulled | None = None,
    limits: Limits | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    trust_env: bool = True,
    new_record: bool = False,
    today: date | None = None,
) -> Pulled:
    """Brings the copy in ``out`` up to the server's record. Raises :class:`PullError`;
    ``pulled`` (if given) says how far it got. A record that is refused does not stop the
    other stores being copied; the refusal is raised after them."""
    pulled = pulled if pulled is not None else Pulled()
    limits = limits or Limits()
    store = CaptureStore(out)
    # Printable ASCII only: anything else would be quoted by the header's error.
    if not token.isascii() or not token.isprintable():
        raise PullError("the token holds characters a token can't have; set it again")
    headers = {"Authorization": f"Bearer {token}", "Accept-Encoding": "identity"}
    try:
        with store.locked():
            async with httpx.AsyncClient(
                base_url=base,
                headers=headers,
                follow_redirects=False,
                timeout=limits.call_seconds,
                transport=transport,
                trust_env=trust_env,
            ) as client:
                try:
                    async with asyncio.timeout(limits.run_seconds):
                        server = _Server(client, limits, sleep)
                        refused: RecordRefusedError | None = None
                        try:
                            await _pull(server, store, pulled, new_record=new_record, today=today)
                        except RecordRefusedError as exc:
                            refused = exc
                        if refused is None:
                            await _pull_stores(server, out, pulled)
                        else:
                            # The refusal is what is raised; a failing store only adds a note.
                            try:
                                await _pull_stores(server, out, pulled)
                            except PullError as exc:
                                pulled.notes.append(f"the other files were not all copied: {exc}")
                            raise refused
                        await _tell_server(server, pulled)
                except TimeoutError:
                    raise PullError("the run took too long; run it again to go on") from None
    except SnapshotError as exc:  # a CaptureError too: the local copy, or its lock
        raise PullError(str(exc)) from None
    except OSError as exc:
        raise PullError(f"could not write to {out} ({type(exc).__name__})") from None
    return pulled


# ------------------------------------------------------- the other two stores (#862)


@dataclass(frozen=True)
class _Store:
    label: str
    route: str
    folder: str
    """Beside the captures, in the folder the copy goes to."""
    name: re.Pattern[str]
    """The only names taken from the server, relative to the folder."""


LIVE_DAY_NAME = re.compile(r"\d{4}-\d{2}-\d{2}\.jsonl\.gz")
STORES = (
    _Store("ESPN numbers", "/api/v1/admin/espn-numbers", "espn-numbers", ESPN_FILE_NAME),
    _Store("Wednesday files", "/api/v1/admin/wednesday", "wednesday", WEDNESDAY_FILE_NAME),
    _Store("Live days", "/api/v1/admin/live-day", "live-day", LIVE_DAY_NAME),
)
PREV = ".prev"
COPIED_ROUTE = f"{ROUTE}/copied"
_NO_ROUTE = (404, 503)
"""An older server has no such route (404); or the store isn't kept there (503)."""


def _held_here(out: Path, store: _Store) -> bool:
    folder = out / store.folder
    return folder.is_dir() and any(folder.iterdir())


async def _listing(server: _Server, store: _Store, out: Path) -> dict[str, Any] | None:
    """The server's list of the store, or ``None`` when it has none to give: an older
    server (404), or one that keeps none (503), unless copies are held here already. Then
    503 is the store failing to open, and the copy is not finished."""
    try:
        body = await server.get(
            store.route, {}, server.limits.page_bytes, f"{store.label}, the list"
        )
    except PullError as exc:
        if exc.status == 404 or (exc.status == 503 and not _held_here(out, store)):
            return None
        if exc.status == 503:
            raise PullError(
                f"{store.label}: the server says it keeps none, but copies are held here; "
                "this copy is not finished"
            ) from None
        raise
    try:
        listing = json.loads(body)
        if not isinstance(listing, dict) or not isinstance(listing["files"], list):
            raise ValueError
    except (ValueError, KeyError, RecursionError):
        raise PullError(f"{store.label}: not the answer expected (is --server right?)") from None
    return listing


def _wanted(store: _Store, entry: Any) -> tuple[str, int, str]:
    """One listed file: its name inside the folder, size and SHA-256, all checked."""
    if not isinstance(entry, dict):
        raise PullError(f"{store.label}: the server listed something that is not a file")
    name, size, digest = entry.get("file"), entry.get("size"), entry.get("sha256")
    if (
        not isinstance(name, str)
        or not store.name.fullmatch(name)
        or ".." in name
        or not isinstance(size, int)
        or isinstance(size, bool)
        or not 0 <= size <= MAX_DOWNLOAD_BYTES
        or not isinstance(digest, str)
        or not re.fullmatch(r"[0-9a-f]{64}", digest)
    ):
        raise PullError(f"{store.label}: the server listed a file that is not one of its kind")
    return name, size, digest


def _sha256_of(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_DOWNLOAD_BYTES:
            return None
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _lost_entries(old: bytes, new: bytes) -> bool:
    """Whether ``new`` looks like a file that started again: it lacks a top-level key the
    held one has (a week of lines, a kind of ranks), or is under half its size."""
    if len(new) * 2 < len(old):
        return True
    try:
        before, after = json.loads(old), json.loads(new)
    except (ValueError, RecursionError):
        return False
    return isinstance(before, dict) and (
        not isinstance(after, dict) or not before.keys() <= after.keys()
    )


def _keep_previous(target: Path, new: bytes, pulled: Pulled) -> None:
    """The copy about to be replaced is kept once, as ``.prev`` (the one before goes). If
    the new file lost entries (the server's file started again after damage), the held
    one is also kept under a name made from its hash, which no later run replaces."""
    if not target.exists():
        return
    old = target.read_bytes()
    if _lost_entries(old, new):
        kept = target.with_name(f"{target.name}.kept-{hashlib.sha256(old).hexdigest()[:12]}")
        if not kept.exists():
            _write(kept, old)
        pulled.notes.append(
            f"{target.name}: the server's file has less than the one held here; the "
            f"fuller one is kept as {kept.name}"
        )
    os.replace(target, target.with_name(target.name + PREV))


async def _copy_store(server: _Server, store: _Store, out: Path, pulled: Pulled) -> None:
    listing = await _listing(server, store, out)
    if listing is None:
        pulled.notes.append(f"{store.label}: this server has none to copy (an older server)")
        return
    root = out / store.folder
    # The whole list is checked before anything is fetched.
    wanted = [_wanted(store, entry) for entry in listing["files"]]
    for name, size, digest in wanted:
        target = root / name
        if _sha256_of(target) == digest:
            continue
        root.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(root).free < server.limits.min_free_bytes:
            raise PullError("the disk is nearly full; not saving")
        data = await server.get(
            f"{store.route}/file", {"path": name}, server.limits.file_bytes, name
        )
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise PullError(f"{name} does not match what the server listed; not kept")
        _keep_previous(target, data, pulled)
        _write(target, data)
        pulled.stores += 1
        pulled.bytes += len(data)
    accounts = listing.get("accounts")
    if store.folder == "espn-numbers" and isinstance(accounts, list):
        _drop_deleted_accounts(root, accounts, pulled)


def _drop_deleted_accounts(root: Path, accounts: list[Any], pulled: Pulled) -> None:
    """Remove the folder of an account that no longer exists on the server (its copies
    are deleted there with it). Nothing is removed when the server names no account, or
    none of the ones held here: that is a server that lost or rebuilt its accounts, and
    these copies are then what is left."""
    live = {n for n in accounts if isinstance(n, int) and not isinstance(n, bool)}
    held = [d for d in root.iterdir() if d.is_dir() and d.name.isdecimal()] if root.is_dir() else []
    gone = [d for d in held if int(d.name) not in live]
    if not gone:
        return
    if len(gone) == len(held):
        pulled.notes.append(
            "ESPN numbers: the server names no account held here, so no folder was removed "
            "(a rebuilt accounts file?)"
        )
        return
    for folder in gone:
        shutil.rmtree(folder)


async def _pull_stores(server: _Server, out: Path, pulled: Pulled) -> None:
    """Copy the files that exist nowhere else: the weekly copies of ESPN's numbers and
    the Wednesday forecast's dated files."""
    for store in STORES:
        await _copy_store(server, store, out, pulled)


async def _tell_server(server: _Server, pulled: Pulled) -> None:
    """A complete pull is over: the server keeps the time and shows it on /healthz."""
    try:
        async with asyncio.timeout(server.limits.call_seconds):
            response = await server.client.post(COPIED_ROUTE)
    except TimeoutError:
        raise PullError("telling the server the copy is done: it took too long") from None
    except httpx.HTTPError as exc:
        raise PullError(
            f"telling the server the copy is done: the connection failed ({type(exc).__name__})"
        ) from None
    if response.status_code in _NO_ROUTE:
        pulled.notes.append("the server has no place to note the copy (an older server)")
    elif response.status_code != 200:
        raise PullError(f"telling the server the copy is done: {_refusal(response.status_code)}")
