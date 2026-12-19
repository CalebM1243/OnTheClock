"""A CPU per pytest-xdist worker, for timed tests that run side by side in CI.

The chaos runs are timed against a server on one CPU, as on Railway's free plan. CI
runs them side by side (they mostly wait on the clock), and each worker's server gets
a CPU of its own, so no two servers share one.
"""

from __future__ import annotations

import os

WORKER_ENV = "PYTEST_XDIST_WORKER"
"""Set by pytest-xdist in each worker: ``gw0``, ``gw1``, ..."""


def worker_cpu() -> int | None:
    """The CPU this xdist worker owns (worker N gets the Nth CPU this process may use,
    wrapping round), or None outside xdist."""
    worker = os.environ.get(WORKER_ENV, "")
    if not worker.startswith("gw") or not worker[2:].isdecimal():
        return None
    cpus = sorted(os.sched_getaffinity(0))
    return cpus[int(worker[2:]) % len(cpus)]
