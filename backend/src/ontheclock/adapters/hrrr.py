"""The rain forecast for the NFL's open-air stadiums, from NOAA's HRRR model.

Read straight from NOAA's public files, no key and no daily limit (registry page
https://registry.opendata.aws/noaa-hrrr-pds: free to use; NOAA asks for credit and that
we don't imply its endorsement or show changed data as NOAA's own)::

    https://noaa-hrrr-bdp-pds.s3.amazonaws.com/hrrr.YYYYMMDD/conus/hrrr.tHHz.wrfsfcFF.grib2

for the run at hour ``HH`` UTC and forecast hour ``FF`` (written ``f06``). Beside each
file, ``.idx`` lists its fields with the byte each starts at; only the ranges wanted are
fetched (about 2.5 MB for a kickoff hour). Requests carry nothing about users or leagues.
NOAA plans to replace HRRR with RRFS: if the files stop, the answer is ``None`` and the
projections stay as they are. Checked every August with the stadium table.

For a kickoff at hour K (rounded down, UTC), the four rain hours end at K+1 to K+4: the
fields ``APCP:surface:{F-1}-{F} hour acc fcst`` of the newest run whose last needed hour
is there (:data:`MAX_BACK` runs are tried), and the 2 m temperature at K+2. Runs reach 18
hours, those of 00, 06, 12 and 18 UTC reach 48.

The read is shared by every league: one at a time for each kickoff hour, kept
:data:`KEEP_SECONDS` before a newer run is looked for, decoded off the event loop, with a
timeout for the whole read, a size limit for a field and no new try for
:data:`RETRY_SECONDS` after a failure. A caller waits at most its own limit; a slower read
carries on and serves the next ask. A run started more than :data:`USABLE_HOURS` ago is
not used. It never raises: any trouble is ``None``.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import math
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import MappingProxyType

import httpx

from ontheclock import __version__, outside
from ontheclock.adapters.grib2 import GribError, values_at
from ontheclock.adapters.read_status import ReadStatus
from ontheclock.sessions.tasks import looked_at

BASE_URL = "https://noaa-hrrr-bdp-pds.s3.amazonaws.com"
GRID = (1799, 1059)
"""Columns and rows of the CONUS grid; another grid is an error."""
HOURS = 4
"""Rain hours added up for a kickoff."""
MAX_BACK = 8
"""Runs stepped back from the current hour while looking for a complete one."""
LONG_RUN = 48
SHORT_RUN = 18
"""Forecast hours a run reaches: :data:`LONG_RUN` for 00, 06, 12 and 18 UTC."""
MAX_FIELD_BYTES = 4_000_000
READ_SECONDS = 15.0
WAIT_SECONDS = 2.0
"""The longest the Lineup tab waits for the read (the phone alerts wait longer)."""
KEEP_SECONDS = 20 * 60.0
RETRY_SECONDS = 60.0
USABLE_HOURS = 9
KEPT_HOURS = 8
"""Kickoff hours held at once."""

_log = logging.getLogger(__name__)

Weather = Mapping[str, tuple[float, float]]
"""By stadium id: ``(rain in mm over the four hours, °F two hours in)``."""
Get = Callable[[str, tuple[int, int] | None], Awaitable[bytes | None]]
"""``(url, byte range or None)`` -> the body, or ``None`` when the file isn't there
(404). Raises on any other failure."""
Place = tuple[str, int]
"""``(stadium id, grid point = row * columns + column)``."""


class HrrrError(Exception):
    """A forecast that can't be used."""


def kickoff_hour(kickoff: datetime) -> datetime:
    """``kickoff`` rounded down to the hour, in UTC (the clock changes cannot shift it)."""
    return datetime.fromtimestamp(int(kickoff.timestamp()) // 3600 * 3600, UTC)


def file_url(run: datetime, hour: int, base: str = BASE_URL) -> str:
    return f"{base}/hrrr.{run:%Y%m%d}/conus/hrrr.t{run:%H}z.wrfsfcf{hour:02d}.grib2"


def reach(run: datetime) -> int:
    return LONG_RUN if run.hour % 6 == 0 else SHORT_RUN


def candidate_runs(now: datetime, kickoff: datetime) -> list[tuple[datetime, int]]:
    """``(run, first forecast hour)`` newest first, for the runs that can still give the
    kickoff's rain: not after its hour, no more than :data:`MAX_BACK` back, not older than
    :data:`USABLE_HOURS`, and long enough for its last hour."""
    k = kickoff_hour(kickoff)
    top = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    out: list[tuple[datetime, int]] = []
    for back in range(MAX_BACK + 1):
        run = top - timedelta(hours=back)
        first = int((k - run).total_seconds() // 3600) + 1
        if run > k or (now - run) > timedelta(hours=USABLE_HOURS):
            continue
        if first + HOURS - 1 > reach(run):
            continue
        out.append((run, first))
    return out


def parse_idx(text: str, run: datetime) -> list[tuple[int, str, str, str]]:
    """``(start byte, field, level, step)`` of each line of an ``.idx`` file. Raises
    :class:`HrrrError` if the file isn't for ``run`` or a line can't be read."""
    rows: list[tuple[int, str, str, str]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split(":")
        if len(parts) < 6 or not parts[0].isdecimal() or not parts[1].isdecimal():
            raise HrrrError("the .idx file isn't in the shape this reads")
        if parts[2] != f"d={run:%Y%m%d%H}":
            raise HrrrError("the .idx file is for another run")
        rows.append((int(parts[1]), parts[3], parts[4], parts[5]))
    if not rows or any(b[0] <= a[0] for a, b in itertools.pairwise(rows)):
        raise HrrrError("the .idx file is empty or out of order")
    return rows


def field_range(
    rows: Sequence[tuple[int, str, str, str]], field: str, level: str, step: str
) -> tuple[int, int]:
    """The byte range of one field: from its start to one byte before the next line's."""
    for i, (start, name, where, how) in enumerate(rows):
        if (name, where, how) == (field, level, step):
            if i + 1 == len(rows):
                raise HrrrError("the field is the last line, so its end isn't known")
            end = rows[i + 1][0] - 1
            if not 0 < end - start < MAX_FIELD_BYTES:
                raise HrrrError("the field has a size this does not read")
            return start, end
    raise HrrrError(f"the .idx file has no {field}")


def http_get(*, transport: httpx.AsyncBaseTransport | None = None) -> Get:
    """The real read: one GET (a byte range if asked), stopped at the size limit. One
    client for every request, so a read of several files shares its connections."""
    clients: list[httpx.AsyncClient] = []

    def client() -> httpx.AsyncClient:
        if not clients:
            clients.append(
                httpx.AsyncClient(
                    transport=transport,
                    timeout=httpx.Timeout(READ_SECONDS, connect=5.0),
                    follow_redirects=False,
                )
            )
        return clients[0]

    async def get(url: str, span: tuple[int, int] | None) -> bytes | None:
        headers = {"User-Agent": f"ontheclock/{__version__}"}
        if span is not None:
            headers["Range"] = f"bytes={span[0]}-{span[1]}"
        async with client().stream("GET", url, headers=headers) as response:
            if response.status_code == 404:
                return None
            response.raise_for_status()
            if span is not None and response.status_code != 206:
                raise HrrrError("the range wasn't honoured")  # not the whole 150 MB file
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > MAX_FIELD_BYTES:
                    raise HrrrError("the answer is too large")
            return bytes(body)

    return get


def _decode(
    rain: Sequence[bytes], temp: bytes, places: Sequence[Place]
) -> dict[str, tuple[float, float]]:
    """Each stadium's rain over the hours and the temperature; a stadium with a value
    that isn't a finite number (rain 0 or more) is left out."""
    points = [p for _, p in places]
    hours = [values_at(m, points, grid=GRID) for m in rain]
    kelvin = values_at(temp, points, grid=GRID)
    out: dict[str, tuple[float, float]] = {}
    for i, (stadium, _) in enumerate(places):
        mm = [h[i] for h in hours]
        if not all(math.isfinite(x) and x >= 0.0 for x in mm) or not math.isfinite(kelvin[i]):
            continue
        out[stadium] = (math.fsum(mm), (kelvin[i] - 273.15) * 9.0 / 5.0 + 32.0)
    return out


@dataclass(frozen=True)
class _Kept:
    weather: Weather
    run: datetime
    at: float


class Hrrr:
    """The rain forecast for ``places``, shared by every league. Never raises."""

    def __init__(
        self,
        places: Sequence[Place],
        get: Get | None = None,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        monotonic: Callable[[], float] = time.monotonic,
        wait_seconds: float = WAIT_SECONDS,
        read_seconds: float = READ_SECONDS,
    ) -> None:
        self._places = tuple(places)
        self._get = get or http_get()
        self._clock = clock
        self._monotonic = monotonic
        self._wait = wait_seconds
        self._read_seconds = read_seconds
        self._kept: dict[datetime, _Kept] = {}
        self._reading: dict[datetime, asyncio.Task[Weather | None]] = {}
        self._failed: float | None = None
        self.status = ReadStatus(clock, source=outside.RAIN)
        """Whether the last read worked (``/healthz``)."""
        self._decoding = asyncio.Semaphore(1)
        """One set of fields is decoded at a time: each needs about 21 MB while it is."""
        self.reads = 0
        """How many reads were started (for tests and logs)."""

    def held(self, kickoff: datetime) -> Weather | None:
        """The copy held, if its run is young enough."""
        kept = self._kept.get(kickoff_hour(kickoff))
        if kept is None or self._clock() - kept.run > timedelta(hours=USABLE_HOURS):
            return None
        return kept.weather

    def pending(self, kickoff: datetime) -> bool:
        """Whether a read for ``kickoff``'s hour is still going (so a later ask will have
        an answer). A failed read is not pending."""
        task = self._reading.get(kickoff_hour(kickoff))
        return task is not None and not task.done()

    async def weather(self, kickoff: datetime, wait: float | None = None) -> Weather | None:
        """The rain forecast for ``kickoff``'s hour, or ``None`` (not read, slow, failed,
        too old or changed in shape). Waits at most ``wait`` seconds (default the
        tab's)."""
        key = kickoff_hour(kickoff)
        now = self._monotonic()
        kept = self._kept.get(key)
        if kept is not None and now - kept.at < KEEP_SECONDS:
            return self.held(kickoff)
        usable = self.held(kickoff)
        if self._failed is not None and now - self._failed < RETRY_SECONDS:
            return usable
        task = self._reading.get(key)
        if task is None or task.done():
            self.reads += 1
            task = asyncio.create_task(self._read(kickoff, key), name="hrrr")
            task.add_done_callback(looked_at)
            self._reading[key] = task
        try:
            fresh = await asyncio.wait_for(
                asyncio.shield(task), self._wait if wait is None else wait
            )
        except TimeoutError:
            _log.warning("NOAA's forecast is taking long; the rain rule waits for the next ask")
            return usable
        except Exception:  # _read never raises; a cancelled caller is not ours to hide
            return usable
        return fresh if fresh is not None else usable

    async def _read(self, kickoff: datetime, key: datetime) -> Weather | None:
        try:
            run, found = await asyncio.wait_for(self._newest(kickoff), self._read_seconds)
        except Exception as exc:  # an extra: it must never fail a page
            _log.warning("NOAA's forecast could not be read (%s)", type(exc).__name__)
            self._failed = self._monotonic()
            self.status.bad()
            return None
        finally:
            if self._reading.get(key) is asyncio.current_task():
                del self._reading[key]
        self.status.good()
        self._kept[key] = _Kept(found, run, self._monotonic())
        for old in sorted(self._kept, reverse=True)[KEPT_HOURS:]:
            del self._kept[old]
        return found

    async def probe(self) -> None:
        """One small read to see that NOAA's files can be reached: the newest complete
        run's first rain field at one stadium. Sets :attr:`status`; never raises."""
        try:
            await asyncio.wait_for(self._probe(), self._read_seconds)
        except Exception as exc:  # an extra
            _log.warning("NOAA's forecast could not be reached (%s)", type(exc).__name__)
            self.status.bad()
        else:
            self.status.good()

    async def _probe(self) -> None:
        top = self._clock().astimezone(UTC).replace(minute=0, second=0, microsecond=0)
        for back in range(MAX_BACK + 1):
            run = top - timedelta(hours=back)
            url = file_url(run, 1)
            idx = await self._get(url + ".idx", None)
            if idx is None:
                continue
            span = field_range(
                parse_idx(idx.decode("ascii"), run), "APCP", "surface", "0-1 hour acc fcst"
            )
            body = await self._get(url, span)
            if body is None or len(body) != span[1] - span[0] + 1:
                raise HrrrError("a field is cut off")
            try:
                async with self._decoding:
                    await asyncio.to_thread(values_at, body, [self._places[0][1]], grid=GRID)
            except GribError as exc:
                raise HrrrError(str(exc)) from exc
            return
        raise HrrrError("no complete run")

    async def _newest(self, kickoff: datetime) -> tuple[datetime, Weather]:
        for run, first in candidate_runs(self._clock(), kickoff):
            last = first + HOURS - 1
            text = await self._get(file_url(run, last) + ".idx", None)
            if text is None:
                continue  # that run isn't complete yet
            return run, MappingProxyType(await self._weather(run, first, last, text))
        raise HrrrError("no complete run")

    async def _weather(
        self, run: datetime, first: int, last: int, last_idx: bytes
    ) -> dict[str, tuple[float, float]]:
        """The four rain fields and the temperature, fetched together; ``last_idx`` is
        the ``.idx`` of the last hour, already read."""

        async def field(hour: int, name: str, level: str, step: str) -> bytes:
            url = file_url(run, hour)
            idx = last_idx if hour == last else await self._get(url + ".idx", None)
            if idx is None:
                raise HrrrError("a file is missing")
            span = field_range(parse_idx(idx.decode("ascii"), run), name, level, step)
            body = await self._get(url, span)
            if body is None or len(body) != span[1] - span[0] + 1:
                raise HrrrError("a field is cut off")
            return body

        *rain, temp = await asyncio.gather(
            *(
                field(h, "APCP", "surface", f"{h - 1}-{h} hour acc fcst")
                for h in range(first, last + 1)
            ),
            field(first + 1, "TMP", "2 m above ground", f"{first + 1} hour fcst"),
        )
        try:
            async with self._decoding:
                return await asyncio.to_thread(_decode, rain, temp, self._places)
        except GribError as exc:
            raise HrrrError(str(exc)) from exc
