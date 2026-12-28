"""Measure every test file and print ``HEAVY_FILES`` anew (tests/heavy_first.py).

From backend/, about 20 minutes on four cores; run nothing else beside it:

    for n in 1 2 3 4; do OTC_TEST_SHARD=$n/4 uv run pytest -n 4 --dist loadfile \
        -m "not replay and not chaos" --cov --cov-report= -o junit_family=xunit1 \
        --junitxml=/tmp/part$n.xml; done
    uv run python -m tests.measure_heavy /tmp/part?.xml
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

LISTED_FROM = 4


def seconds_per_file(reports: Iterable[Path]) -> dict[str, float]:
    """Each test file's seconds (under tests/), summed over its tests in ``reports``."""
    total: defaultdict[str, float] = defaultdict(float)
    for report in reports:
        for case in ET.parse(report).iter("testcase"):  # noqa: S314 (our own reports)
            name = case.get("file", "").removeprefix("tests/")
            total[name] += float(case.get("time", "0"))
    return total


def listing(total: dict[str, float]) -> str:
    """The lines of ``HEAVY_FILES``, slowest first."""
    return "\n".join(
        f'    "{name}": {round(seconds)},'
        for name, seconds in sorted(total.items(), key=lambda item: (-item[1], item[0]))
        if name and seconds >= LISTED_FROM
    )


def main(paths: list[str]) -> None:
    total = seconds_per_file(map(Path, paths))
    print("HEAVY_FILES = {")
    print(listing(total))
    print("}")
    print(f"# {sum(total.values()):.0f} s of tests in {len(total)} files", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1:])
