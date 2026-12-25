"""The per-account limits and the answers about them, where no test noticed a break."""

from __future__ import annotations

import asyncio
import threading

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.turns import TooManyWaiting, Turns
from ontheclock.config import Settings
from ontheclock.main import create_app

WAIT = 10.0


async def test_a_finished_calculation_frees_only_its_own_place() -> None:
    turns = Turns(at_once=1, per_account=2)
    gates = [threading.Event() for _ in range(3)]
    tasks = [asyncio.create_task(turns.run("me", g.wait, WAIT)) for g in gates[:2]]
    await asyncio.sleep(0)
    gates[0].set()
    assert await tasks[0]
    # The second still runs, so there is room for one more and not for two.
    tasks.append(asyncio.create_task(turns.run("me", gates[2].wait, WAIT)))
    await asyncio.sleep(0)
    with pytest.raises(TooManyWaiting):
        await turns.run("me", int)
    for gate in gates:
        gate.set()
    assert await asyncio.gather(*tasks[1:]) == [True, True]
    assert await turns.run("me", int) == 0


def test_too_many_wrong_keys_are_told_when_to_try_again() -> None:
    app = create_app(Settings(environment="test", api_token="right"))  # type: ignore[arg-type]
    wrong = {"Authorization": "Bearer wrong"}
    with TestClient(app) as client:
        answers = [client.get("/api/v1/espn/leagues", headers=wrong) for _ in range(200)]
    assert answers[0].status_code == 401
    assert "Retry-After" not in answers[0].headers
    assert answers[-1].status_code == 429
    assert answers[-1].headers["Retry-After"] == "60"
    assert "WWW-Authenticate" not in answers[-1].headers
