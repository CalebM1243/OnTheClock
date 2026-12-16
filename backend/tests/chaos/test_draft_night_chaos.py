"""Draft night, with everything that can go wrong going wrong, on a timer.

The real server runs in its own process (as uvicorn runs it in the Dockerfile) against
a fake Sleeper over real HTTP. Between them and the person sits the extension's own
channel client (``clients/src/core/channel.ts``, built for Node), connected through a
proxy that can make the network go dead. A recorded Sleeper mock (``mock_real_10x15``),
once as it was (snake) and once made an auction, is served pick by pick while, one
after another:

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

``OTC_CHAOS_SERVER_CPUS`` pins the server process to those CPUs (as on Railway's free
plan, one), or with ``worker`` to its pytest-xdist worker's own CPU (CI runs the chaos
tests side by side, each server on a CPU of its own); ``OTC_CHAOS_SCALE`` stretches
every budget on a slow machine.

Needs Node and the built client: CI builds it (``clients/scripts/build-chaos-client.mjs``)
and passes its path in ``OTC_CHAOS_CLIENT``. Locally it is built on the fly when
``clients/node_modules`` is there, and the test is skipped otherwise.
"""

from __future__ import annotations

import contextlib
import json
import shutil
import signal
import subprocess
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from tests.chaos.fake_sleeper import FakeSleeper, Mode
from tests.chaos.harness import (
    ADVICE_SECONDS,
    BACK_SECONDS,
    BOARD_SECONDS,
    RECOVER_SECONDS,
    SILENCE_SECONDS,
    Panel,
    Server,
    board_after,
    client_script,
    is_open,
    write_times,
)
from tests.chaos.proxy import ChaosProxy
from tests.conftest import SLEEPER_FIXTURES, load_sleeper
from tests.replay_helpers import write_models

SCENARIO = "mock_real_10x15"


def as_auction(draft: dict[str, Any], picks: list[dict[str, Any]]) -> None:
    """Make the recorded snake mock an auction (in place): $200 budgets, each player
    won (by the team whose turn it was, its ``draft_slot``) for a price that falls as the
    draft goes on."""
    draft["type"] = "auction"
    draft["settings"] |= {"budget": 200, "nomination_timer": 30, "reversal_round": 0}
    for n, pick in enumerate(picks):
        pick["metadata"]["amount"] = str(max(1, 60 - 2 * n))


@dataclass
class Draft:
    """The recorded mock, served pick by pick."""

    fake: FakeSleeper
    draft: dict[str, Any]
    real: list[dict[str, Any]]
    made: int = 0
    kind: str = "snake"

    @property
    def draft_id(self) -> str:
        return str(self.draft["draft_id"])

    @property
    def picks_path(self) -> str:
        return f"/draft/{self.draft_id}/picks"

    def serve(self, n: int, *, extra: list[dict[str, Any]] | None = None) -> None:
        self.made = n
        self.fake.set(self.picks_path, self.real[:n] + (extra or []))
        if self.kind == "auction":
            # Sleeper's draft says when a player last sold; an auction's picks are read
            # when that changes (and at the regular refresh).
            self.draft["last_picked"] = 1_797_000_000_000 + self.fake.calls
            self.fake.set(f"/draft/{self.draft_id}", self.draft)

    def taken(self) -> set[str]:
        return {p["player_id"] for p in self.real[: self.made]}


@pytest.fixture(params=["snake", "auction"])
def world(
    tmp_path: Path, request: pytest.FixtureRequest
) -> Iterator[tuple[Draft, Server, ChaosProxy, Panel]]:
    script = client_script(tmp_path)
    rows = json.loads((SLEEPER_FIXTURES / SCENARIO / "projections_2026.json").read_text())
    models = write_models(tmp_path / "models", rows, adp_key="adp_std", season="2027")
    with FakeSleeper() as fake:
        draft = Draft(fake, load_sleeper(SCENARIO, "draft"), load_sleeper(SCENARIO, "picks"))
        if request.param == "auction":
            as_auction(draft.draft, draft.real)
        draft.kind = request.param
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
    board = panel.first(mark, board_after(n), board_seconds, f"{what}: the board after pick {n}")
    assert len(set(board["players"])) == n, f"{what}: a player shows twice: {board['players']}"

    # A newer board with the same picks (a context or status change) can come before the
    # first one is advised on: advice for any of them will do.
    def for_these_picks(e: dict[str, Any]) -> bool:
        if e["ev"] != "message" or e["type"] != "advice":
            return False
        boards = {b["version"] for b in panel.since(mark) if board_after(n)(b)}
        return bool(e["version"] in boards)

    advice = panel.first(
        mark,
        for_these_picks,
        board_seconds + ADVICE_SECONDS,
        f"{what}: advice for the board after pick {n}",
    )
    taken = {f"sleeper:{p}" for p in draft.taken()}
    assert advice["best"] is not None, (what, advice)
    assert advice["auction"] is (draft.kind == "auction"), (what, advice)
    assert advice["best"] not in taken, (what, advice)
    TIMES.append((what, board["at"] - since, advice["at"] - since))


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
        write_times(f"Draft-night chaos ({draft.kind}): time to the panel", TIMES)


def _draft_night(draft: Draft, server: Server, proxy: ChaosProxy, panel: Panel) -> None:
    # Connected: the empty board and advice for the first pick.
    mark = panel.mark()
    panel.first(mark, is_open, BACK_SECONDS, "the first connection")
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
        panel.first(mark, is_open, BACK_SECONDS, f"back after {how.name}")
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
    panel.first(mark, is_open, RECOVER_SECONDS, "back after the network returned")
    _fresh(panel, draft, mark, draft.made, "after the network returned", RECOVER_SECONDS)

    # The tab is reloaded: a new client has the whole board at once.
    mark = panel.mark()
    panel.send("reload")
    _fresh(panel, draft, mark, draft.made, "after a reload", BOARD_SECONDS)

    # Through all of it the panel never gave up (the reload stopped the old client).
    stops = [e for e in panel.since(0) if e["ev"] == "status" and e["phase"] == "stopped"]
    assert [e["reason"] for e in stops] == ["stopped"], stops
