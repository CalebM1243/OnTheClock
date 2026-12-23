"""Reading one field of a NOAA HRRR file with numpy alone (adapters/grib2.py)."""

from __future__ import annotations

import contextlib
import gzip
from pathlib import Path

import pytest

from ontheclock.adapters.grib2 import GribError, values_at
from ontheclock.adapters.hrrr import GRID
from tests.hrrr_helpers import grib

REAL = Path(__file__).parent.parent / "fixtures" / "hrrr" / "apcp-20261223t12z-f03.grib2.gz"
CHICAGO = 668 * GRID[0] + 1172
WET = 339 * GRID[0] + 1300


@pytest.fixture(scope="module")
def real() -> bytes:
    """The run of 23 December 2026, 12 UTC, rain in the hour before forecast hour 3
    (complex packing with spatial differencing, as NOAA writes it)."""
    return gzip.decompress(REAL.read_bytes())


def test_known_values_from_a_real_noaa_field(real: bytes) -> None:
    assert values_at(real, [CHICAGO, WET, 0, 116 * GRID[0] + 1484], grid=GRID) == pytest.approx(
        [0.071, 28.052, 0.0, 0.0], abs=1e-6
    )


def test_the_same_point_twice_and_any_order(real: bytes) -> None:
    a = values_at(real, [WET, CHICAGO, WET], grid=GRID)
    assert a[0] == a[2] == pytest.approx(28.052)
    assert a[1] == pytest.approx(0.071)


def test_a_cut_off_message_is_refused(real: bytes) -> None:
    with pytest.raises(GribError):
        values_at(real[:-100], [CHICAGO], grid=GRID)


def test_a_damaged_message_is_refused(real: bytes) -> None:
    for bad in (b"XXXX" + real[4:], real[:-4] + b"0000", b"", b"GRIB"):
        with pytest.raises(GribError):
            values_at(bad, [CHICAGO], grid=GRID)


def test_a_damaged_group_table_is_refused(real: bytes) -> None:
    broken = bytearray(real)
    for i in range(len(broken) // 2, len(broken) // 2 + 20_000):
        broken[i] = 0xFF
    with contextlib.suppress(GribError):  # refused, or garbage values: never another error
        values_at(bytes(broken), [CHICAGO], grid=GRID)


def test_a_differently_sized_grid_is_refused(real: bytes) -> None:
    with pytest.raises(GribError):
        values_at(real, [0], grid=(1799, 1000))
    with pytest.raises(GribError):
        values_at(grib(((5, 1.0),), grid=(100, 50)), [5], grid=GRID)


def test_a_point_off_the_grid_is_refused(real: bytes) -> None:
    for point in (-1, GRID[0] * GRID[1]):
        with pytest.raises(GribError):
            values_at(real, [point], grid=GRID)


def test_a_message_with_two_fields_is_refused(real: bytes) -> None:
    sections = real[16:-4]
    twice = real[:16] + sections + sections + real[-4:]
    twice = twice[:8] + len(twice).to_bytes(8) + twice[16:]
    with pytest.raises(GribError):
        values_at(twice, [CHICAGO], grid=GRID)


def test_simple_packing_gives_the_values_put_in() -> None:
    message = grib(((CHICAGO, 0.225), (WET, 12.5)), decimal=3)
    assert values_at(message, [CHICAGO, WET, 7], grid=GRID) == pytest.approx([0.225, 12.5, 0.0])


def test_a_short_data_section_is_refused() -> None:
    message = grib(((CHICAGO, 1.0),))
    cut = message[:-4][: -2 * GRID[0]] + b"7777"
    cut = cut[:8] + len(cut).to_bytes(8) + cut[16:]
    with pytest.raises(GribError):
        values_at(cut, [CHICAGO], grid=GRID)
