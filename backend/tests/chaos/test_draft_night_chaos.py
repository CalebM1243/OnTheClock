"""Draft night, with everything that can go wrong going wrong, on a timer.

The real server runs in its own process (as uvicorn runs it in the Dockerfile) against
a fake Sleeper over real HTTP. Between them and the person sits the extension's own
channel client (``clients/src/core/channel.ts``, built for Node), connected through a
proxy that can make the network go dead. A recorded Sleeper mock (``mock_real_10x15``)
is served pick by pick while, one after another:

* Sleeper's picks list shows a pick twice, then the commissioner undoes two picks;
* Sleeper answers every request with a 500, then holds every request unanswered;
* the server is restarted (SIGTERM, as a Railway deploy does), then killed outright
  (SIGKILL, a crash), each with picks made while it is down;
* the network goes dead without a word (no close, nothing arrives), and comes back
  just as quietly;
* the tab is reloaded.

After each, the person's panel must show the true board and fresh advice for it within
a time budget, and never advice for a player already taken. Every wait has a deadline
and the whole test a timeout, so nothing here can hang CI.

``OTC_CHAOS_SERVER_CPUS`` pins the server process to those CPUs (CI: one, as on
Railway's free plan); ``OTC_CHAOS_SCALE`` stretches every budget on a slow machine.

Needs Node and the built client: CI builds it (``clients/scripts/build-chaos-client.mjs``)
and passes its path in ``OTC_CHAOS_CLIENT``. Locally it is built on the fly when
``clients/node_modules`` is there, and the test is skipped otherwise.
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
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.chaos.fake_sleeper import FakeSleeper, Mode, wait_until
from tests.chaos.proxy import ChaosProxy
from tests.conftest import SLEEPER_FIXTURES, load_sleeper
from tests.replay_helpers import write_models

BACKEND = Path(__file__).resolve().parents[2]
CLIENTS = BACKEND.parent / "clients"
SCENARIO = "mock_real_10x15"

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


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class Server:
    """The server process; started again on the same port after a stop."""

    def __init__(self, sleeper: str, models: Path, log: Path) -> None:
        self.port = _free_port()
        self.sleeper, self.models, self.log = sleeper, models, log
        self.process: subprocess.Popen[bytes] | None = None

    def start(self) -> float:
        """Start and wait for /healthz. Returns when it answered (monotonic)."""
        # In CI the server gets one CPU of its own, as on Railway's free plan.
        cpus = os.environ.get("OTC_CHAOS_SERVER_CPUS")
        pinned = ["taskset", "-c", cpus] if cpus else []
        with self.log.open("ab") as out:
            self.process = subprocess.Popen(  # noqa: S603 (our own launcher)
                [
                    *pinned,
                    sys.executable,
                    *("-m", "tests.chaos.serve", str(self.port), self.sleeper),
                    str(self.models),
                ],
                cwd=BACKEND,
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


def _client_script(tmp: Path) -> Path:
    given = os.environ.get("OTC_CHAOS_CLIENT")
    if given:
        return Path(given)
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
    return tmp / "client" / "client.mjs"


@dataclass
class Draft:
    """The recorded mock, served pick by pick."""

    fake: FakeSleeper
    draft: dict[str, Any]
    real: list[dict[str, Any]]
    made: int = 0

    @property
    def draft_id(self) -> str:
        return str(self.draft["draft_id"])

    @property
    def picks_path(self) -> str:
        return f"/draft/{self.draft_id}/picks"

    def serve(self, n: int, *, extra: list[dict[str, Any]] | None = None) -> None:
        self.made = n
        self.fake.set(self.picks_path, self.real[:n] + (extra or []))

    def taken(self) -> set[str]:
        return {p["player_id"] for p in self.real[: self.made]}


def _board(n: int) -> Callable[[dict[str, Any]], bool]:
    return lambda e: e["ev"] == "message" and e["type"] == "live" and e["picks"] == n


def _is_open(e: dict[str, Any]) -> bool:
    return bool(e["ev"] == "status" and e["phase"] == "open")


@pytest.fixture
def world(tmp_path: Path) -> Iterator[tuple[Draft, Server, ChaosProxy, Panel]]:
    script = _client_script(tmp_path)
    rows = json.loads((SLEEPER_FIXTURES / SCENARIO / "projections_2026.json").read_text())
    models = write_models(tmp_path / "models", rows, adp_key="adp_std", season="2027")
    with FakeSleeper() as fake:
        draft = Draft(fake, load_sleeper(SCENARIO, "draft"), load_sleeper(SCENARIO, "picks"))
        fake.set(f"/draft/{draft.draft_id}", draft.draft)
        fake.set(f"/draft/{draft.draft_id}/traded_picks", [])
        draft.serve(0)
        fake.projections["2026"] = rows
        server = Server(f"http://127.0.0.1:{fake.port}", models, tmp_path / "server.log")
        server.start()
        try:
            with ChaosProxy(server.port) as proxy:
                slot = next(iter(draft.draft["draft_order"].values()))
                node = shutil.which("node")
                assert node is not None, "Node is needed for the client"
                process = subprocess.Popen(  # noqa: S603
                    [
                        node,
                        str(script),
                        f"http://127.0.0.1:{proxy.port}",
                        draft.draft_id,
                        str(slot),
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    text=True,
                )
                panel = Panel(process)
                threading.Thread(target=panel.read, daemon=True).start()
                try:
                    yield draft, server, proxy, panel
                finally:
                    with contextlib.suppress(OSError):
                        panel.send("quit")
                    try:
                        process.wait(5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(5)
                    for pipe in (process.stdin, process.stdout):
                        with contextlib.suppress(OSError):
                            pipe.close()  # type: ignore[union-attr]
        finally:
            server.stop(signal.SIGKILL)
            print(server.tail())


TIMES: list[tuple[str, float, float]] = []
"""(step, seconds to the board, seconds to its advice), from when the trouble ended."""


def _fresh(panel: Panel, draft: Draft, mark: int, n: int, what: str, board_seconds: float) -> None:
    """The panel shows the board after pick ``n``, then advice for that very board that
    takes no player already gone. Times both from ``mark``'s moment."""
    since = panel.marked.get(mark, time.monotonic())
    board = panel.first(mark, _board(n), board_seconds, f"{what}: the board after pick {n}")
    version = board["version"]
    assert len(set(board["players"])) == n, f"{what}: a player shows twice: {board['players']}"
    advice = panel.first(
        mark,
        lambda e: e["ev"] == "message" and e["type"] == "advice" and e["version"] == version,
        board_seconds + ADVICE_SECONDS,
        f"{what}: advice for the board after pick {n}",
    )
    taken = {f"sleeper:{p}" for p in draft.taken()}
    assert advice["best"] is not None, (what, advice)
    assert advice["best"] not in taken, (what, advice)
    TIMES.append((what, board["at"] - since, advice["at"] - since))


def _write_times() -> None:
    lines = ["| after | board (s) | advice (s) |", "|---|---:|---:|"]
    lines += [f"| {what} | {board:.1f} | {advice:.1f} |" for what, board, advice in TIMES]
    table = "\n".join(lines)
    print("\n" + table)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write("### Draft-night chaos: time to the panel\n\n" + table + "\n\n")


@pytest.mark.chaos
@pytest.mark.timeout(600)
def test_draft_night_survives_what_can_go_wrong(
    world: tuple[Draft, Server, ChaosProxy, Panel],
) -> None:
    draft, server, proxy, panel = world
    TIMES.clear()
    try:
        _draft_night(draft, server, proxy, panel)
    finally:
        _write_times()


def _draft_night(draft: Draft, server: Server, proxy: ChaosProxy, panel: Panel) -> None:
    # Connected: the empty board and advice for the first pick.
    mark = panel.mark()
    panel.first(mark, _is_open, BACK_SECONDS, "the first connection")
    _fresh(panel, draft, mark, 0, "start", BACK_SECONDS)

    # A normal stretch of picks.
    mark = panel.mark()
    for n in range(1, 21):
        draft.serve(n)
        time.sleep(0.3)
    _fresh(panel, draft, mark, 20, "picks", BOARD_SECONDS)

    # Sleeper lists a pick twice: the board counts it once.
    mark = panel.mark()
    draft.serve(21, extra=[draft.real[20]])
    _fresh(panel, draft, mark, 21, "a pick listed twice", BOARD_SECONDS)

    # The commissioner undoes two picks: the board goes back, and the advice with it.
    mark = panel.mark()
    draft.serve(19)
    _fresh(panel, draft, mark, 19, "two picks undone", BOARD_SECONDS)
    mark = panel.mark()
    draft.serve(22)
    _fresh(panel, draft, mark, 22, "picks made again", BOARD_SECONDS)

    # Sleeper fails, then hangs; picks made meanwhile show once it is back.
    troubles: tuple[Mode, ...] = ("fail", "hang")
    for trouble in troubles:
        draft.fake.misbehave(trouble)
        draft.serve(draft.made + 1)
        time.sleep(12)
        mark = panel.mark()
        draft.fake.misbehave("ok")
        _fresh(panel, draft, mark, draft.made, f"Sleeper {trouble}ing", BOARD_SECONDS * 2)

    # A deploy (SIGTERM) and a crash (SIGKILL), each with a pick made while down.
    for how in (signal.SIGTERM, signal.SIGKILL):
        server.stop(how)
        draft.serve(draft.made + 1)
        time.sleep(3)
        mark = panel.mark()
        server.start()
        panel.first(mark, _is_open, BACK_SECONDS, f"back after {how.name}")
        _fresh(panel, draft, mark, draft.made, f"after {how.name}", BACK_SECONDS)

    # The network goes dead without a word: the panel must notice by itself...
    mark = panel.mark()
    proxy.stall()
    noticed = panel.first(
        mark,
        lambda e: e["ev"] == "status" and e["phase"] != "open",
        SILENCE_SECONDS,
        "noticing a dead network",
    )
    TIMES.append(("noticing a dead network", noticed["at"] - panel.marked[mark], 0.0))
    # ... and be back soon after it returns, with what happened meanwhile. (No word
    # from the browser that it is back: a NAT that forgot the connection says nothing.)
    draft.serve(draft.made + 1)
    mark = panel.mark()
    proxy.resume()
    panel.first(mark, _is_open, RECOVER_SECONDS, "back after the network returned")
    _fresh(panel, draft, mark, draft.made, "after the network returned", RECOVER_SECONDS)

    # The tab is reloaded: a new client has the whole board at once.
    mark = panel.mark()
    panel.send("reload")
    _fresh(panel, draft, mark, draft.made, "after a reload", BOARD_SECONDS)

    # Through all of it the panel never gave up (the reload stopped the old client).
    stops = [e for e in panel.since(0) if e["ev"] == "status" and e["phase"] == "stopped"]
    assert [e["reason"] for e in stops] == ["stopped"], stops
