"""An ESPN league's kept advice, worked out again once its kicker and defense values are in,
still knows everything else it was worked out from (issue #1101)."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.mapping import nfl_team
from ontheclock.api import waivers as waiver_api
from ontheclock.api.waivers import get_espn_store_of
from ontheclock.waivers.elimination import league_advice
from ontheclock.waivers.espn import SleeperStatus
from ontheclock.waivers.espn_inputs import NOTHING, EspnInputs
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import WeekLines
from tests.unit.test_waiver_guillotine_bids import _full_league, _quiet_app, _Seeds

READ = datetime(2026, 11, 14, 12, tzinfo=UTC)
FREE = 900
"""The best free player: worth picking up unless something says he won't play."""
LEAGUE = _full_league(period=10)
CLUB = nfl_team(next(p for p in LEAGUE.players if p.id == FREE).pro_team_id) or ""


class _Schedule(_Seeds):
    known: frozenset[str] | None = frozenset()

    async def byes(self, season: int) -> Mapping[str, int] | None:
        return {CLUB: 12}

    async def week(self, season: int, week: int) -> WeekLines | None:
        return WeekLines({}, READ)

    def now(self) -> datetime:
        return READ


def _late_look(monkeypatch: pytest.MonkeyPatch, before: EspnInputs) -> Kept:
    """The kept league after the first look that finds the kicker and defense values."""

    async def corrected(*args: object) -> dict[str, float]:
        return {"5": 3.0}

    monkeypatch.setattr(waiver_api, "_corrected", corrected)
    app = _quiet_app()
    with TestClient(app):
        store = get_espn_store_of(app)
        advice = league_advice(LEAGUE, READ)
        store.put("me", "1", 2026, advice, READ, snapshot=LEAGUE, inputs=before)
        kept = asyncio.run(waiver_api._with_late_values(app, "me", "1", _Schedule()))
    assert kept is not None
    assert kept.inputs.corrected == {"5": 3.0}
    return kept


def _picked_up(kept: Kept) -> dict[str, LivePlayer]:
    return {m.add.player_id: m.add for m in kept.advice.moves}


def test_late_kicker_values_keep_the_injury_news(monkeypatch: pytest.MonkeyPatch) -> None:
    assert str(FREE) in _picked_up(_late_look(monkeypatch, NOTHING))
    out = {FREE: SleeperStatus("IR", projected=False)}
    kept = _late_look(monkeypatch, replace(NOTHING, statuses=out))
    assert str(FREE) not in _picked_up(kept)
    assert kept.inputs.statuses == out  # and so does the next look


def test_late_kicker_values_come_with_the_byes(monkeypatch: pytest.MonkeyPatch) -> None:
    kept = _late_look(monkeypatch, NOTHING)
    assert _picked_up(kept)[str(FREE)].bye_week == 12
