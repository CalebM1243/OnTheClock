"""An ESPN league's kept advice, worked out again for late kicker and defense values or newer
injury news, still knows everything else it was worked out from, and so do the other tabs
(issue #1101)."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.mapping import nfl_team
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.api import waivers as waiver_api
from ontheclock.api.waivers import get_espn_store_of
from ontheclock.waivers.elimination import league_advice
from ontheclock.waivers.espn import SleeperStatus
from ontheclock.waivers.espn_inputs import NOTHING, EspnInputs
from ontheclock.waivers.espn_news import News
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


def test_newer_injury_news_keeps_the_kicker_values(monkeypatch: pytest.MonkeyPatch) -> None:
    given: list[object] = []

    def spy(*args: Any, **kwargs: Any) -> Any:
        given.append(args[5])
        return league_advice(*args, **kwargs)

    monkeypatch.setattr(waiver_api, "league_advice", spy)
    news = News(False, {}, READ, SleeperIndex.from_payload({}))
    app = _quiet_app()
    with TestClient(app):
        store = get_espn_store_of(app)
        store.put(
            "me", "1", 2026, league_advice(LEAGUE, READ), READ, snapshot=LEAGUE,
            upload=LEAGUE.model_dump_json(by_alias=True).encode(),
            inputs=replace(NOTHING, corrected={"5": 3.0}),
        )  # fmt: skip
        kept = asyncio.run(waiver_api._refreshed(app, "me", "1", news, _Schedule()))
    assert kept is not None
    assert kept.checked is not None  # the news was used
    assert kept.inputs.corrected == {"5": 3.0}
    assert given == [{"5": 3.0}]


def test_the_lineup_tab_and_title_odds_are_kept_with_all_the_advice_had(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    given: dict[str, tuple[object, ...]] = {}
    for name in ("keep_espn_week", "keep_espn_lines"):
        monkeypatch.setattr(waiver_api, name, lambda *args, name=name: given.update({name: args}))
    news = {FREE: SleeperStatus("IR", projected=False)}
    byes, points, games = {CLUB: 12}, {FREE: 9.0}, WeekLines({}, READ)
    inputs = replace(NOTHING, statuses=news, byes=byes, sleeper=points, games=games)
    app = _quiet_app()
    with TestClient(app):
        waiver_api._keep_for_other_tabs(app, "me", "1", LEAGUE, READ, 5.0, inputs)
    everything = (app, "me", "1", LEAGUE, READ, 5.0, news, byes, games, points)
    assert given == {"keep_espn_week": everything, "keep_espn_lines": everything}


def test_late_kicker_values_come_with_the_byes(monkeypatch: pytest.MonkeyPatch) -> None:
    kept = _late_look(monkeypatch, NOTHING)
    assert _picked_up(kept)[str(FREE)].bye_week == 12
