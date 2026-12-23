"""One field of a GRIB2 message at a few grid points, with numpy alone.

Reads what NOAA's HRRR surface files use: one message, one field, no missing values, complex
packing with spatial differencing (data template 5.3), plain complex packing (5.2) or
simple packing (5.0). Anything else raises ``GribError``. The full grid is never held as
floats: 1.9 million values are unpacked in chunks of whole groups.
"""

from __future__ import annotations

import struct
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray


class GribError(ValueError):
    """Not a message this can read."""


def _signed(raw: bytes) -> int:
    """GRIB2's sign-and-magnitude integer."""
    value = int.from_bytes(raw)
    top = 1 << (8 * len(raw) - 1)
    return top - value if value & top else value


def _sections(message: bytes) -> dict[int, bytes]:
    if len(message) < 20 or message[:4] != b"GRIB" or message[7] != 2:
        raise GribError("not a GRIB2 message")
    if int.from_bytes(message[8:16]) != len(message) or message[-4:] != b"7777":
        raise GribError("cut-off message")
    found: dict[int, bytes] = {}
    at = 16
    while at < len(message) - 4:
        size = int.from_bytes(message[at : at + 4])
        if size < 5 or at + size > len(message) - 4:
            raise GribError("broken section")
        number = message[at + 4]
        if number in found:
            raise GribError("more than one field")
        found[number] = message[at : at + size]
        at += size
    if not {3, 4, 5, 6, 7} <= found.keys():
        raise GribError("missing section")
    return found


def _bits(
    data: NDArray[np.uint8], start: NDArray[np.int64], width: NDArray[np.int64]
) -> NDArray[np.int64]:
    """The unsigned integers of ``width`` (0 to 32) bits that begin at bits ``start``.
    ``data`` must have 8 spare bytes at its end."""
    byte = start >> 3
    word = np.zeros(len(start), dtype=np.uint64)
    for k in range(5):  # 7 bits of offset + 32 bits of value fit in 5 bytes
        word = (word << np.uint64(8)) | data[byte + k]
    shift = (40 - (start & 7) - width).astype(np.uint64)
    mask = (np.uint64(1) << width.astype(np.uint64)) - np.uint64(1)
    return ((word >> shift) & mask).astype(np.int64)


def _run(data: NDArray[np.uint8], at: int, count: int, width: int) -> NDArray[np.int64]:
    """``count`` integers of ``width`` bits from byte ``at``."""
    start = at * 8 + np.arange(count, dtype=np.int64) * width
    return _bits(data, start, np.full(count, width, dtype=np.int64))


def values_at(message: bytes, points: Sequence[int], *, grid: tuple[int, int]) -> list[float]:
    """The field at ``points`` (positions in the file's order). ``grid``: the (columns,
    rows) it must have, so that a changed grid is an error, not a wrong place."""
    sec = _sections(message)
    shape = struct.unpack(">II", sec[3][30:38])
    if shape != grid or sec[6][5] != 255:
        raise GribError("another grid, or missing values")
    total = grid[0] * grid[1]
    if any(not 0 <= p < total for p in points):
        raise GribError("a point off the grid")
    drs = sec[5]
    count, template = struct.unpack(">IH", drs[5:11])
    if count != total:
        raise GribError("another number of values")
    (reference,) = struct.unpack(">f", drs[11:15])
    binary, decimal = _signed(drs[15:17]), _signed(drs[17:19])

    def scaled(x: int) -> float:
        return float((reference + x * 2.0**binary) / 10.0**decimal)

    data = np.frombuffer(sec[7][5:] + bytes(8), dtype=np.uint8)
    if template == 0:
        return [scaled(x) for x in _simple(sec, data, points, total)]
    if template not in (2, 3):
        raise GribError(f"packing {template} is not read")
    found = _complex(sec, data, points, total, template)
    return [scaled(found[p]) for p in points]


def _simple(
    sec: dict[int, bytes], data: NDArray[np.uint8], points: Sequence[int], total: int
) -> list[int]:
    """Simple packing (template 5.0): every value has the same width."""
    bits = sec[5][19]
    if bits == 0:
        return [0 for _ in points]
    if bits > 32 or len(sec[7]) - 5 < (total * bits + 7) // 8:
        raise GribError("short data")
    where = np.asarray(points, dtype=np.int64) * bits
    return [int(x) for x in _bits(data, where, np.full(len(where), bits))]


class _Groups:
    """The group table of complex packing: each group's reference, width and length."""

    def __init__(self, references: NDArray[np.int64], widths: NDArray[np.int64],
                 lengths: NDArray[np.int64], start: int) -> None:  # fmt: skip
        self.references, self.widths, self.lengths = references, widths, lengths
        self.ends = np.cumsum(lengths)
        self.bit_ends = start * 8 + np.cumsum(lengths * widths)
        self.count = len(lengths)


def _groups(
    sec: dict[int, bytes], data: NDArray[np.uint8], total: int, at: int
) -> tuple[_Groups, int]:
    """The group table that starts ``at`` bytes into the data, and where the values begin."""
    drs = sec[5]
    bits = drs[19]
    groups, width0, width_bits, length0 = struct.unpack(">IBBI", drs[31:41])
    step, last, length_bits = struct.unpack(">BIB", drs[41:47])
    if not 0 < groups <= total or max(bits, width_bits, length_bits) > 32:
        raise GribError("bad packing header")
    need = [(groups * b + 7) // 8 for b in (bits, width_bits, length_bits)]
    if at + sum(need) > len(sec[7]) - 5:
        raise GribError("short data")
    references = _run(data, at, groups, bits)
    widths = _run(data, at + need[0], groups, width_bits) + width0
    lengths = _run(data, at + need[0] + need[1], groups, length_bits) * step + length0
    lengths[-1] = last
    start = at + sum(need)
    table = _Groups(references, widths, lengths, start)
    if (
        int(table.ends[-1]) != total
        or widths.max() > 32
        or table.bit_ends[-1] > (len(sec[7]) - 5) * 8
    ):
        raise GribError("groups don't add up")
    return table, start


def _complex(
    sec: dict[int, bytes],
    data: NDArray[np.uint8],
    points: Sequence[int],
    total: int,
    template: int,
) -> dict[int, int]:
    """Complex packing (5.2) and with spatial differencing (5.3): the packed integer at
    each wanted point."""
    drs = sec[5]
    if drs[21] != 1 or drs[22] != 0:
        raise GribError("group splitting or missing values not read")
    order, size = (drs[47], drs[48]) if template == 3 else (0, 0)
    if order > 2:
        raise GribError("bad packing header")
    at, first, low = 0, [], 0
    if order:
        raw = sec[7][5 : 5 + size * (order + 1)]
        parts = [raw[i * size : (i + 1) * size] for i in range(order + 1)]
        first, low = [int.from_bytes(p) for p in parts[:order]], _signed(parts[order])
        at = size * (order + 1)
    table, start = _groups(sec, data, total, at)
    del start
    wanted = sorted(set(points))
    found: dict[int, int] = {}
    done, before, slope = 0, 0, 0  # values unpacked; the last value; the last difference
    group = 0
    while group < table.count and len(found) < len(wanted):
        stop = max(group + 1, int(np.searchsorted(table.ends, done + 200_000, side="right")))
        stop = min(stop, table.count)
        x = _chunk(data, table, group, stop)
        if order:
            x, before, slope = _undo_differences(x, order, low, first, done, before, slope)
        for p in wanted:
            if done <= p < done + len(x):
                found[p] = int(x[p - done])
        done += len(x)
        group = stop
    return found


def _chunk(data: NDArray[np.uint8], table: _Groups, group: int, stop: int) -> NDArray[np.int64]:
    """The packed integers of groups ``group`` to ``stop``, references added back."""
    n = table.lengths[group:stop]
    width = np.repeat(table.widths[group:stop], n)
    inside = np.arange(int(n.sum()), dtype=np.int64) - np.repeat(np.cumsum(n) - n, n)
    begin = np.repeat(table.bit_ends[group:stop] - n * table.widths[group:stop], n)
    return _bits(data, begin + inside * width, width) + np.repeat(table.references[group:stop], n)


def _undo_differences(
    x: NDArray[np.int64],
    order: int,
    low: int,
    first: list[int],
    done: int,
    before: int,
    slope: int,
) -> tuple[NDArray[np.int64], int, int]:
    """Spatial differencing undone for one chunk; returns the values, and the last value
    and last difference to carry into the next chunk."""
    x += low
    if done == 0:
        x[0] = first[0]
        if order == 2:
            x[1] = first[1] - first[0]
            slope_part = np.cumsum(x[1:])
            x[1:] = first[0] + np.cumsum(slope_part)
            slope = int(slope_part[-1])
        else:
            x = np.cumsum(x)
    elif order == 2:
        x = slope + np.cumsum(x)
        slope = int(x[-1])
        x = before + np.cumsum(x)
    else:
        x = before + np.cumsum(x)
    return x, int(x[-1]), slope
