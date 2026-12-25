"""What the cheat sheet answers when its numbers can't be had, and its slot bounds."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from ontheclock.api import sheet as sheet_api
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions import findings as findings_module
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceNotSetUpError,
    ProjectionsUnavailableError,
    ServedAdvice,
)
from ontheclock.sessions.predictions import PredictionBusyError, PredictionService
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api import LIVE_ID, live_api, models_dir, serve_projections

__all__ = ["models_dir"]  # the fixture, used by name

LIVE_SHEET = f"/api/v1/sleeper/drafts/{LIVE_ID}/sheet"


@pytest.fixture(autouse=True)
def in_the_fixtures_season(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 8, 20))
    monkeypatch.setattr(findings_module, "_today", lambda: date(2027, 8, 20))


def test_the_draft_season_turns_over_on_the_first_of_october() -> None:
    assert sheet_api.draft_season(date(2027, 9, 30)) == "2027"
    assert sheet_api.draft_season(date(2027, 10, 1)) == "2028"
    assert sheet_api.draft_season(date(2027, 1, 1)) == "2027"


@pytest.mark.parametrize(
    ("error", "status", "retry"),
    [
        (AdviceNotSetUpError("not set up"), 503, None),
        (AdviceUnavailableError("no advice"), 409, None),
        (ProjectionsUnavailableError("no projections"), 503, "60"),
        (AdviceBusyError("busy"), 503, "2"),
        (PredictionBusyError("busy"), 503, "2"),
    ],
)
async def test_each_refusal_has_its_status(
    monkeypatch: pytest.MonkeyPatch, error: Exception, status: int, retry: str | None
) -> None:
    async def make_sheet(*_args: Any, **_kwargs: Any) -> Any:
        raise error

    monkeypatch.setattr(sheet_api, "make_sheet", make_sheet)
    monkeypatch.setattr(sheet_api, "client_address", lambda _request: "c")
    monkeypatch.setattr(sheet_api, "feature_on", lambda _request, _name: False)
    request = Request({"type": "http", "headers": []})
    with pytest.raises(HTTPException) as refused:
        await sheet_api._sheet(request, None, None, None, "m1")  # type: ignore[arg-type]
    assert refused.value.status_code == status
    assert refused.value.detail == str(error)
    assert (refused.value.headers or {}).get("Retry-After") == retry


def test_the_slot_of_a_followed_draft_is_bounded(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    serve_projections(fake_sleeper)
    with live_api(advice_projections="sleeper") as api:
        assert api.get(LIVE_SHEET, params={"slot": 64}).status_code == 404  # read, nobody there
        assert api.get(LIVE_SHEET, params={"slot": 65}).status_code == 422
        assert api.get(LIVE_SHEET, params={"slot": 0}).status_code == 422
        assert api.get(LIVE_SHEET, params={"slot": 1}).status_code == 200


def test_the_sheet_sends_at_most_300_odds_and_200_options(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_availability = PredictionService.availability
    real_top = ServedAdvice.top
    padded: list[tuple[str, ...]] = []
    asked: list[int] = []

    async def availability(self: PredictionService, *args: Any, **kwargs: Any) -> Any:
        report = await real_availability(self, *args, **kwargs)
        players = (report.players * 3)[:301]  # one more than the sheet sends
        padded.append(tuple(p.player_id for p in players))
        return report.model_copy(update={"players": players})

    def top(self: ServedAdvice, options: int) -> ServedAdvice:
        asked.append(options)
        return real_top(self, options)

    monkeypatch.setattr(PredictionService, "availability", availability)
    monkeypatch.setattr(ServedAdvice, "top", top)
    serve_projections(fake_sleeper)
    body = {"platform": "sleeper", "teams": 12, "slot": 5}
    with live_api(advice_projections="sleeper", models_dir=models_dir, prediction_runs=100) as api:
        answer = api.post("/api/v1/sheet", json=body)
        assert answer.status_code == 200, answer.text
        sent = [p["playerId"] for p in answer.json()["availability"]["players"]]
    assert len(padded[-1]) == 301
    assert sent == list(padded[-1][:300])
    assert asked == [200]
