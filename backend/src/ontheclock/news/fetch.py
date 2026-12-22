"""A bounded download for the evidence collectors.

A collector runs unattended on a schedule, so a fetch can never hang, run away or wander:

* only ``https``, and only hosts the source names (a redirect to any other host is refused;
  GitHub release files redirect to a second GitHub host, which the source lists);
* at most ``MAX_REDIRECTS`` redirects;
* the body is streamed and the fetch stops as soon as it passes ``max_bytes``;
* one deadline for the body (httpx's timeouts are per socket operation, so a server
  dribbling a chunk a minute would otherwise hold a run for hours). It is checked between
  chunks: a server dripping its response *headers* a byte a minute is held by httpx's own
  per-read timeout only. The hosts are GitHub's, so that risk is accepted;
* ``min_interval`` seconds between two fetches from one host.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx

MAX_REDIRECTS = 5
DEADLINE_S = 300.0
MIN_INTERVAL_S = 1.0
TIMEOUT = httpx.Timeout(connect=15.0, read=60.0, write=30.0, pool=15.0)
USER_AGENT = "ontheclock-evidence/1 (research, polite, one fetch a day per source)"


class FetchError(Exception):
    """A fetch that failed or was refused; the message says why."""


class NotPublishedError(FetchError):
    """The server answered 404 or 410: the file does not exist (yet)."""


@dataclass(frozen=True)
class Fetched:
    url: str
    final_url: str
    status: int
    content_type: str
    body: bytes


class Fetcher:
    """Fetches with the limits above. ``client``, ``clock`` and ``sleep`` are replaceable
    so tests need no network and no waiting."""

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        min_interval: float = MIN_INTERVAL_S,
        deadline: float = DEADLINE_S,
    ) -> None:
        self._client = client
        self._clock = clock
        self._sleep = sleep
        self._min_interval = min_interval
        self._deadline = deadline
        self._last: dict[str, float] = {}

    def fetch(self, url: str, *, hosts: frozenset[str], max_bytes: int) -> Fetched:
        started = self._clock()
        client = self._client or httpx.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
        try:
            current = url
            for _ in range(MAX_REDIRECTS + 1):
                self._check(current, hosts)
                self._wait(urlparse(current).hostname or "")
                with client.stream("GET", current, follow_redirects=False) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        target = response.headers.get("location")
                        if not target:
                            raise FetchError(f"{current} redirected to nowhere")
                        current = urljoin(current, target)
                        continue
                    if response.status_code in (404, 410):
                        raise NotPublishedError(f"{url} answered {response.status_code}")
                    if response.status_code != 200:
                        raise FetchError(f"{url} answered {response.status_code}")
                    body = self._read(response, started, max_bytes, url)
                    return Fetched(
                        url,
                        current,
                        200,
                        response.headers.get("content-type", ""),
                        body,
                    )
            raise FetchError(f"{url} redirected more than {MAX_REDIRECTS} times")
        except httpx.HTTPError as error:
            raise FetchError(f"{url}: {type(error).__name__}: {error}") from error
        finally:
            if self._client is None:
                client.close()

    @staticmethod
    def _check(url: str, hosts: frozenset[str]) -> None:
        parts = urlparse(url)
        if parts.scheme != "https":
            raise FetchError(f"{url} is not https")
        if parts.hostname not in hosts:
            raise FetchError(f"{parts.hostname} is not a host this source may use")

    def _wait(self, host: str) -> None:
        last = self._last.get(host)
        now = self._clock()
        if last is not None and now - last < self._min_interval:
            self._sleep(self._min_interval - (now - last))
        self._last[host] = self._clock()

    def _read(self, response: httpx.Response, started: float, max_bytes: int, url: str) -> bytes:
        declared = response.headers.get("content-length")
        if declared is not None and declared.isdecimal() and int(declared) > max_bytes:
            raise FetchError(f"{url} is {declared} bytes, over the {max_bytes} limit")
        chunks: list[bytes] = []
        total = 0
        for chunk in response.iter_bytes():
            total += len(chunk)
            if total > max_bytes:
                raise FetchError(f"{url} is over the {max_bytes} byte limit")
            if self._clock() - started > self._deadline:
                raise FetchError(f"{url} took longer than {self._deadline:g} s")
            chunks.append(chunk)
        return b"".join(chunks)
