"""``/healthz`` reads the record of captures in a worker thread (#1298)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.inseason.health import Health
from ontheclock.inseason.service import CaptureLoop
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI


def test_the_captures_record_is_not_read_on_the_event_loop(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    on_loop: list[bool] = []
    real = CaptureLoop.health

    def health(self: CaptureLoop) -> Health:
        try:
            asyncio.get_running_loop()
            on_loop.append(True)
        except RuntimeError:  # a worker thread has none
            on_loop.append(False)
        return real(self)

    monkeypatch.setattr(CaptureLoop, "health", health)
    with TestClient(create_app(Settings(environment="test", captures_dir=tmp_path / "c"))) as api:
        answer = api.get("/healthz").json()
    assert answer["captures"] != "disabled"
    assert answer["capturesHead"] == ""  # nothing captured yet, as before
    assert on_loop
    assert not any(on_loop)
