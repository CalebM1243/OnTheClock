"""Which CPU a pytest-xdist worker's chaos server is pinned to."""

from __future__ import annotations

import os

import pytest

from tests import cpus


def test_outside_xdist_no_cpu_is_chosen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(cpus.WORKER_ENV, raising=False)
    assert cpus.worker_cpu() is None
    monkeypatch.setenv(cpus.WORKER_ENV, "master")
    assert cpus.worker_cpu() is None
    monkeypatch.setenv(cpus.WORKER_ENV, "gwx")
    assert cpus.worker_cpu() is None


def test_each_worker_gets_its_own_cpu_wrapping_round(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "sched_getaffinity", lambda _pid: {5, 1, 3})
    got = []
    for n in range(5):
        monkeypatch.setenv(cpus.WORKER_ENV, f"gw{n}")
        got.append(cpus.worker_cpu())
    assert got == [1, 3, 5, 1, 3]
