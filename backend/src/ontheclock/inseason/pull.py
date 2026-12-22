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

Nothing the server sends is trusted: paths must be capture file names inside the folder,
sizes and times are bounded, redirects are not followed.
"""

from __future__ import annotations

import asyncio
import gzip
import io
import json
import os
import re
import shutil
import zlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from ontheclock.adapters.sleeper.snapshots import SnapshotError, content_hash
from ontheclock.inseason.store import (
    MAX_FILE_BYTES,
    Capture,
    CaptureError,
    CaptureStore,
    line_hash,
)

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


class PullError(Exception):
    """Why a pull stopped. The text never holds the token or anything the server sent."""

    exit_code = 1


class RateLimitedError(PullError):
    exit_code = RATE_LIMITED


@dataclass
class Pulled:
    lines: int = 0
    files: int = 0
    bytes: int = 0
    head: str = ""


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
                raise PullError(f"{what}: {_refusal(status)}")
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
            raise PullError(
                f"the server says its record is damaged ({len(problems)} problem(s)); "
                "nothing was changed"
            )
        if total < since:
            raise PullError(
                f"the server has {total} lines, fewer than the {since} known here: its record "
                "was cut or rebuilt; nothing was changed"
            )
        if not isinstance(entries, list):
            raise PullError("manifest: not the answer expected")
        for entry in entries:
            capture, line = _checked_line(entry)
            if capture.prev != head or (last_time is not None and capture.taken_at < last_time):
                raise PullError(
                    "the server's record does not continue the one here (rebuilt or edited); "
                    "nothing was changed"
                )
            head, last_time = line_hash(line), capture.taken_at
            found.append((capture, line))
        if len(held) + len(found) >= total and server_head == head:
            return found
        # A capture can be added between the server reading the lines and its head: ask
        # again from the new end. No further line then means the records differ.
        if not entries:
            raise PullError(
                "the server's head is not the end of this record (rebuilt or edited); "
                "nothing was changed"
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


async def _pull(server: _Server, store: CaptureStore, pulled: Pulled) -> None:
    if store.verify():
        raise PullError(f"the copy in {store.root} is damaged; move it aside and pull again")
    held = store.entries()
    hashes = {capture.file: capture.sha256 for capture in held}
    pulled.head = store.head()
    for capture, line in await _new_lines(server, held, pulled.head):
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
) -> Pulled:
    """Brings the copy in ``out`` up to the server's record. Raises :class:`PullError`;
    ``pulled`` (if given) says how far it got."""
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
                        await _pull(_Server(client, limits, sleep), store, pulled)
                except TimeoutError:
                    raise PullError("the run took too long; run it again to go on") from None
    except SnapshotError as exc:  # a CaptureError too: the local copy, or its lock
        raise PullError(str(exc)) from None
    except OSError as exc:
        raise PullError(f"could not write to {out} ({type(exc).__name__})") from None
    return pulled
