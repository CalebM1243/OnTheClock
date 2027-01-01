"""What the server keeps to be watched (#1665): its starts, full memory, and whether
anybody has checked it for a day. On a fake clock with a stand-in push service."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from ontheclock import main
from ontheclock.alerts_push.store import PushStore
from ontheclock.alerts_push.webpush import Delivery
from ontheclock.api import watching
from ontheclock.config import Settings
from ontheclock.sealing import DataKey
from ontheclock.watched import AGENT, FILE, TOLD, Watched
from tests.unit.test_usage_telling import OWNER, Sender, central, phone

FULL = {"memoryUsedMb": 900, "memoryLimitMb": 1000}
FINE = {"memoryUsedMb": 850, "memoryLimitMb": 1000}


class Clock:
    def __init__(self) -> None:
        self.now = central(2027, 9, 1, 12, 0)

    def __call__(self) -> datetime:
        return self.now


def test_three_restarts_of_one_commit_count_and_deploys_do_not(tmp_path: Path) -> None:
    clock = Clock()
    for commit in ("a", "b", "c"):
        assert Watched(tmp_path, commit, clock).starts_today() == 1
    assert Watched(tmp_path, "c", clock).starts_today() == 2
    assert Watched(tmp_path, "c", clock).starts_today() == 3
    clock.now += timedelta(hours=25)
    assert Watched(tmp_path, "c", clock).starts_today() == 1


def test_the_file_stays_small_and_a_bad_one_starts_over(tmp_path: Path) -> None:
    for _ in range(80):
        Watched(tmp_path, "c", Clock())
    assert (tmp_path / FILE).stat().st_size < 5_000
    for text in ("not json", "[]", '{"starts": [["x", "c"], 3], "seen": "x"}'):
        (tmp_path / FILE).write_text(text)
        assert Watched(tmp_path, "c", Clock()).starts_today() == 1


def test_no_folder_or_one_that_cannot_be_written_costs_nothing(tmp_path: Path) -> None:
    for folder in (None, tmp_path / "gone"):
        keeper = Watched(folder, "c", Clock())
        keeper.checked(FINE)
        assert keeper.starts_today() == 1


def test_memory_must_be_nearly_full_at_four_checks_in_a_row() -> None:
    keeper = Watched(None, "c", Clock())
    for memory in (FULL, FULL, FULL, FINE, FULL, FULL, FULL):
        keeper.checked(memory)
        assert not keeper.memory_high
    keeper.checked(FULL)
    assert keeper.memory_high
    keeper.checked({})  # not known
    assert not keeper.memory_high


def test_a_day_without_a_check_is_told_once_then_weekly(tmp_path: Path) -> None:
    clock = Clock()
    push = PushStore(tmp_path / "push.sqlite3", key=DataKey("k" * 43))
    push.add(OWNER, phone(1))
    sender = Sender()
    keeper = Watched(tmp_path, "c", clock)
    app = SimpleNamespace(
        state=SimpleNamespace(
            watched=keeper,
            alerts=SimpleNamespace(store=push, sender=sender),
            accounts=SimpleNamespace(
                accounts=lambda: [SimpleNamespace(id=OWNER, email="o@x", disabled=False)]
            ),
            settings=SimpleNamespace(admin_email_set=frozenset({"o@x"})),
        )
    )

    def tick() -> bool:
        return asyncio.run(watching.tick(app, clock.now))  # type: ignore[arg-type]

    clock.now += timedelta(hours=23)
    assert not tick()
    clock.now += timedelta(hours=2)
    sender.answer = Delivery.FAILED
    assert not tick()  # it did not arrive: asked again at the next look
    sender.answer = Delivery.SENT
    assert tick()
    assert sender.sent[-1][1] == TOLD
    clock.now += timedelta(days=6)
    assert not tick()
    # A restart does not tell again; a week does.
    app.state.watched = keeper = Watched(tmp_path, "c", clock)
    assert not tick()
    clock.now += timedelta(days=1, hours=1)
    assert tick()
    keeper.checked(FINE)
    clock.now += timedelta(hours=23)
    assert not tick()
    clock.now = central(2027, 9, 12, 23, 30)
    assert not tick()  # not at night
    clock.now = central(2027, 9, 13, 9, 0)
    assert tick()
    push.close()


@pytest.mark.parametrize("token", [None, "s" * 32])
def test_only_the_health_check_counts_as_somebody_watching(
    token: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(main, "memory_mb", lambda: dict(FULL))
    app = main.create_app(Settings(environment="test", status_token=token))  # type: ignore[arg-type]
    with TestClient(app) as api:
        headers = {} if token is None else {"Authorization": f"Bearer {token}"}
        keeper: Watched = app.state.watched
        first = keeper.due()
        for _ in range(4):
            body = api.get("/healthz", headers=headers).json()
        assert keeper.due() == first
        assert "memory" not in body
        assert body["startsToday"] == 1
        assert body["startedAt"].endswith("Z")
        for _ in range(4):
            body = api.get("/healthz", headers={**headers, "User-Agent": AGENT}).json()
        assert keeper.due() > first
        assert body["memory"] == "high"
        if token is not None:  # without the token the agent's name counts for nothing
            keeper.checked({})
            api.get("/healthz", headers={"User-Agent": AGENT})
            assert not keeper.memory_high
