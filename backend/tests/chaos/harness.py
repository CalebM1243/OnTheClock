"""What the draft-night chaos tests share: the server process (started again on the
same port after a stop), the panel (a client process and everything it said), budgets,
and the times table for the run's summary.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.chaos.fake_sleeper import wait_until
from tests.cpus import worker_cpu

BACKEND = Path(__file__).resolve().parents[2]
CLIENTS = BACKEND.parent / "clients"

SCALE = float(os.environ.get("OTC_CHAOS_SCALE", "1"))
"""Stretches every budget (a slow machine); CI runs at 1 on one CPU."""
START_SECONDS = 60 * SCALE
"""From starting the server process to it answering /healthz (models read)."""
BOARD_SECONDS = 8 * SCALE
"""From a pick being on Sleeper to the panel showing it (the server reads every 2 s)."""
ADVICE_SECONDS = 15 * SCALE
"""From a board reaching the panel to advice for that board."""
BACK_SECONDS = 20 * SCALE
"""From a restarted server answering to the panel showing the board again."""
SILENCE_SECONDS = 40 * SCALE
"""From the network going dead to the panel no longer claiming to be connected."""
RECOVER_SECONDS = 45 * SCALE
"""From the network coming back to the panel showing the board again (a client that
noticed the silence is waiting out a back-off of up to 30 s)."""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class Server:
    """The server process; started again on the same port after a stop."""

    def __init__(
        self,
        sleeper: str,
        models: Path,
        log: Path,
        env: dict[str, str] | None = None,
        *,
        module: str = "tests.chaos.serve",
    ) -> None:
        """``module``: the launcher run as ``python -m MODULE PORT SLEEPER MODELS``."""
        self.module = module
        self.port = free_port()
        self.sleeper, self.models, self.log = sleeper, models, log
        self.process: subprocess.Popen[bytes] | None = None
        self.env = env
        """Settings for the server process (``ONTHECLOCK_...``), on top of this one's."""

    def start(self) -> float:
        """Start and wait for /healthz. Returns when it answered (monotonic)."""
        # In CI the server gets one CPU of its own, as on Railway's free plan.
        cpus = (self.env or {}).get("OTC_CHAOS_SERVER_CPUS") or os.environ.get(
            "OTC_CHAOS_SERVER_CPUS"
        )
        if cpus == "worker":
            # Chaos runs side by side (pytest-xdist): each worker's server gets a CPU
            # of its own, so no two servers share one.
            cpu = worker_cpu()
            cpus = None if cpu is None else str(cpu)
        pinned = ["taskset", "-c", cpus] if cpus else []
        with self.log.open("ab") as out:
            self.process = subprocess.Popen(  # noqa: S603 (our own launcher)
                [
                    *pinned,
                    sys.executable,
                    *("-m", self.module, str(self.port), self.sleeper),
                    str(self.models),
                ],
                cwd=BACKEND,
                env=None if self.env is None else {**os.environ, **self.env},
                stdout=out,
                stderr=subprocess.STDOUT,
            )

        def healthy() -> bool:
            assert self.process is not None, "never started"
            assert self.process.poll() is None, self.tail()
            with contextlib.suppress(httpx.HTTPError):
                answer = httpx.get(f"http://127.0.0.1:{self.port}/healthz", timeout=1)
                return bool(answer.is_success)
            return False

        wait_until(healthy, START_SECONDS, "the server answering /healthz", every=0.2)
        return time.monotonic()

    def stop(self, how: signal.Signals) -> None:
        process = self.process
        if process is None or process.poll() is not None:
            return
        process.send_signal(how)
        try:
            process.wait(30)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(10)

    def tail(self) -> str:
        return self.log.read_text(errors="replace")[-3000:] if self.log.exists() else ""


@dataclass
class Panel:
    """The client process, and what it has said so far."""

    process: subprocess.Popen[str]
    events: list[dict[str, Any]] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)
    marked: dict[int, float] = field(default_factory=dict)
    """When each mark was taken (monotonic)."""

    def read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            with contextlib.suppress(ValueError):
                event = json.loads(line)
                event["at"] = time.monotonic()
                with self.lock:
                    self.events.append(event)

    def send(self, command: str) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(command + "\n")
        self.process.stdin.flush()

    def mark(self) -> int:
        """A point in what the panel has said: waits look only at what came after it,
        and times are counted from it."""
        with self.lock:
            index = len(self.events)
            self.marked[index] = time.monotonic()
            return index

    def since(self, mark: int) -> list[dict[str, Any]]:
        with self.lock:
            return list(self.events[mark:])

    def first(
        self, mark: int, wanted: Callable[[dict[str, Any]], bool], seconds: float, what: str
    ) -> dict[str, Any]:
        def found() -> dict[str, Any] | None:
            return next((e for e in self.since(mark) if wanted(e)), None)

        try:
            event: dict[str, Any] = wait_until(found, seconds, what)
        except AssertionError:
            raise AssertionError(
                f"{what}; the panel's last words: {self.since(mark)[-8:]}"
            ) from None
        return event

    def status(self) -> dict[str, Any] | None:
        with self.lock:
            return next((e for e in reversed(self.events) if e["ev"] == "status"), None)


def client_script(tmp: Path, name: str = "client.mjs") -> Path:
    """The built Node driver ``name`` (``client.mjs``: the channel client;
    ``espn-client.mjs``: the ESPN relay and its channels)."""
    given = os.environ.get("OTC_CHAOS_CLIENT")
    if given:
        return Path(given).with_name(name)
    node = shutil.which("node")
    if node is None or not (CLIENTS / "node_modules").is_dir():
        pytest.skip("needs Node and clients/node_modules (CI sets OTC_CHAOS_CLIENT)")
    subprocess.run(  # noqa: S603
        [node, "scripts/build-chaos-client.mjs", str(tmp / "client")],
        cwd=CLIENTS,
        check=True,
        timeout=120,
        capture_output=True,
    )
    return tmp / "client" / name


def board_after(n: int) -> Callable[[dict[str, Any]], bool]:
    return lambda e: e["ev"] == "message" and e["type"] == "live" and e["picks"] == n


def is_open(e: dict[str, Any]) -> bool:
    return bool(e["ev"] == "status" and e["phase"] == "open")


def write_times(title: str, times: list[tuple[str, float, float]]) -> None:
    """The table of ``times`` (step, seconds to the board, to its advice), printed and
    added to the run's summary page under ``title``."""
    lines = ["| after | board (s) | advice (s) |", "|---|---:|---:|"]
    lines += [f"| {what} | {board:.1f} | {advice:.1f} |" for what, board, advice in times]
    table = "\n".join(lines)
    print("\n" + table)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write(f"### {title}\n\n" + table + "\n\n")
