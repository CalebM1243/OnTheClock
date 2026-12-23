"""A stand-in for NOAA's HRRR files: real GRIB2 messages (simple packing) at the
stadiums' grid points, an ``.idx`` beside each file, runs that are complete only up to
some forecast hour, and a log of what was asked."""

from __future__ import annotations

import functools
import re
import struct
from collections.abc import Mapping
from datetime import UTC, datetime

import numpy as np

from ontheclock.adapters.hrrr import GRID
from ontheclock.lineups.rain import PLACES

POINT: Mapping[str, int] = dict(PLACES)
TOTAL = GRID[0] * GRID[1]
URL = re.compile(r"/hrrr\.(\d{8})/conus/hrrr\.t(\d\d)z\.wrfsfcf(\d\d)\.grib2(\.idx)?$")


def _sign_magnitude(value: int, size: int) -> bytes:
    top = 1 << (8 * size - 1)
    return (abs(value) | (top if value < 0 else 0)).to_bytes(size)


@functools.cache
def grib(
    values: tuple[tuple[int, float], ...],
    decimal: int = 3,
    grid: tuple[int, int] = GRID,
    reference: float = 0.0,
) -> bytes:
    """One GRIB2 message, 16-bit simple packing, holding ``values`` (grid point, value)
    and 0 elsewhere."""
    total = grid[0] * grid[1]
    data = np.full(total, round(-reference), dtype=">u2")
    for point, value in values:
        data[point] = round(value * 10**decimal - reference)
    body = data.tobytes()
    s3 = bytearray(72)
    s3[:4] = (72).to_bytes(4)
    s3[4] = 3
    s3[30:38] = struct.pack(">II", *grid)
    s5 = bytearray(21)
    s5[:4] = (21).to_bytes(4)
    s5[4] = 5
    s5[5:9] = total.to_bytes(4)
    s5[9:11] = (0).to_bytes(2)
    s5[11:15] = struct.pack(">f", reference)
    s5[15:17] = _sign_magnitude(0, 2)
    s5[17:19] = _sign_magnitude(decimal, 2)
    s5[19] = 16
    s6 = (6).to_bytes(4) + bytes([6, 255])
    s7 = (5 + len(body)).to_bytes(4) + bytes([7]) + body
    s4 = (9).to_bytes(4) + bytes([4, 0, 0, 0, 0])
    sections = bytes(s3) + s4 + bytes(s5) + s6 + s7
    head = b"GRIB\0\0\0\2" + (16 + len(sections) + 4).to_bytes(8)
    return head + sections + b"7777"


def field(per_stadium: Mapping[str, float], decimal: int = 3) -> bytes:
    return grib(tuple(sorted((POINT[s], v) for s, v in per_stadium.items())), decimal)


class Archive:
    """What NOAA holds. ``complete[run]`` is the last forecast hour of that run that has
    been written (a run missing from it isn't there at all)."""

    def __init__(self, rain_mm: Mapping[str, float], fahrenheit: Mapping[str, float]) -> None:
        self.complete: dict[datetime, int] = {}
        self.calls: list[tuple[str, tuple[int, int] | None]] = []
        self.rain = field(rain_mm)
        kelvin = {s: (f - 32.0) * 5.0 / 9.0 + 273.15 for s, f in fahrenheit.items()}
        self.temp = field(kelvin, decimal=2)
        self.fail = False
        self.delay = 0.0
        self.cut_off = False

    def has(self, run: datetime, last: int) -> None:
        self.complete[run] = last

    def _files(self, run: datetime, hour: int) -> tuple[list[tuple[str, bytes]], str]:
        names = [
            ("TMP", "2 m above ground", f"{hour} hour fcst", self.temp),
            ("APCP", "surface", f"{hour - 1}-{hour} hour acc fcst", self.rain),
            ("APCP", "surface", f"0-{hour} hour acc fcst", self.rain),
            ("WEASD", "surface", f"{hour - 1}-{hour} hour acc fcst", self.rain),
        ]
        return [(f"{n}:{lv}:{st}", m) for n, lv, st, m in names], f"d={run:%Y%m%d%H}"

    async def get(self, url: str, span: tuple[int, int] | None) -> bytes | None:
        import asyncio

        self.calls.append((url, span))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise OSError("down")
        found = URL.search(url)
        assert found is not None, url
        run = datetime.strptime(found[1] + found[2], "%Y%m%d%H").replace(tzinfo=UTC)
        hour = int(found[3])
        if run not in self.complete or hour > self.complete[run]:
            return None
        files, stamp = self._files(run, hour)
        start, lines, blob = 0, [], b""
        for number, (name, message) in enumerate(files, 1):
            lines.append(f"{number}:{start}:{stamp}:{name}:")
            blob += message
            start += len(message)
        if found[4]:
            return "\n".join(lines).encode()
        assert span is not None
        got = blob[span[0] : span[1] + 1]
        return got[:-5] if self.cut_off else got
