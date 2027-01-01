"""The Questionable factor reaches every ESPN page, and is dropped once the inactive list
is out (issue #595). One made-up league: my only receiver at 14.0 is Questionable and a
healthy 12.0 one sits on the bench."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.mapping import PRO_TEAMS, nfl_team
from ontheclock.api import waivers as api_waivers
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.league_copies import Copy, Kind
from ontheclock.lineups.advice import _Roster, advise
from ontheclock.lineups.espn import espn_week
from ontheclock.lineups.league import Live
from ontheclock.lineups.odds import player_spread
from ontheclock.main import create_app
from ontheclock.trades.store import get_trade_store_of
from ontheclock.waivers.alerts import _cleared
from ontheclock.waivers.elimination import elimination_state, league_advice
from ontheclock.waivers.espn import EspnSnapshotPlayer, EspnWaiverSnapshot, live_player
from ontheclock.waivers.guillotine_bids import guillotine_bids
from ontheclock.waivers.matchup import Game, WeekLines

ROUTE = "/api/v1/espn/leagues/11111111"
READ = datetime(2026, 12, 16, 12, tzinfo=UTC)
TEAMS = [t for t in map(nfl_team, PRO_TEAMS) if t]


def _player(pid: int, projected: float, status: str = "ACTIVE", team: int = 1) -> dict[str, Any]:
    return {
        "id": pid,
        "fullName": f"Player {pid}",
        "defaultPositionId": 3,
        "proTeamId": team,
        "injuryStatus": status,
        "projected": projected,
        "seasonProjected": 48.0,
        "seasonPerGame": 12.0,
    }


def _snapshot(**change: Any) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "season": 2026,
        "period": 15,
        "teamId": 1,
        "lineupSlotCounts": {"4": 1, "20": 2},
        "regularWeeks": 14,
        "playoffTeams": 2,
        "finalScoringPeriod": 17,
        "opponentTeamId": 2,
        "teams": [
            {"id": 1, "players": [1, 2], "starters": [1]},
            {"id": 2, "players": [3], "starters": [3]},
        ],
        "players": [_player(1, 14.0, "QUESTIONABLE"), _player(2, 8.0), _player(3, 10.0)],
    }
    return raw | change


def _games(kickoff: datetime) -> WeekLines:
    return WeekLines({t: Game(None, None, True, kickoff) for t in TEAMS}, kickoff)


class Lines:
    def __init__(self, minutes: int) -> None:
        self.kickoff = datetime.now(UTC) + timedelta(minutes=minutes)

    def now(self) -> datetime:
        return datetime.now(UTC)

    async def week(self, season: int, week: int) -> WeekLines | None:
        return _games(self.kickoff)

    async def byes(self, season: int) -> dict[str, int]:
        return {}


def _app() -> Any:
    return create_app(Settings(environment="test", api_requests_per_minute=100_000))


@pytest.mark.parametrize(("minutes", "counted"), [(95, 8.8), (85, None)])
def test_one_upload_reaches_waivers_lineup_and_trades(minutes: int, counted: float | None) -> None:
    app = _app()
    app.state.game_lines = Lines(minutes)
    with TestClient(app) as api:
        sent = api.post(f"{ROUTE}/waivers", content=json.dumps(_snapshot()))
        assert sent.status_code == 200, sent.text
        lineup = api.get(f"{ROUTE}/lineup").json()
        store = get_trade_store_of(app)
        [league] = [store.get(key, "11111111") for key in store._by_caller]
    shown = next(p for p in sent.json()["roster"] if p["playerId"] == "1")
    assert (shown["projected"], shown["counted"]) == (14.0, counted)
    best = lineup["best"][0]["player"]
    assert (best["playerId"], best["projected"], best["counted"]) == ("1", 14.0, counted)
    assert (best["low"] == 0.0) is (counted is not None)
    assert league is not None
    assert league.players["1"].counted == pytest.approx(8.82 if counted else 14.0)


@pytest.mark.parametrize(("minutes", "best"), [(91, "2"), (90, "1")])
def test_the_lineup_starts_the_better_counted_number(minutes: int, best: str) -> None:
    raw = _snapshot()
    raw["players"][1]["projected"] = 12.0
    snapshot = EspnWaiverSnapshot.model_validate(raw)
    week = espn_week(snapshot, READ, games=_games(READ + timedelta(minutes=minutes)))
    assert advise(week).best[0][1] == best


def test_the_win_odds_count_the_chance_he_plays() -> None:
    week = espn_week(EspnWaiverSnapshot.model_validate(_snapshot()), READ)
    assert week.players["1"].plays == 0.72
    always = {**week.players, "1": replace(week.players["1"], plays=1.0)}
    assert advise(week).odds_best != advise(replace(week, players=always)).odds_best


@pytest.mark.parametrize(("minutes", "kept"), [(91, 8.82), (90, 14.0)])
def test_a_restored_read_uses_the_schedule(minutes: int, kept: float) -> None:
    app = _app()
    lines = Lines(0)
    lines.kickoff = READ + timedelta(minutes=minutes)
    app.state.game_lines = lines
    copy = Copy(Kind.WAIVERS, "11111111", READ, json.dumps(_snapshot()).encode())

    async def restore() -> None:
        (await api_waivers.restore_waivers(app, "me", copy, 0.0))()

    asyncio.run(restore())
    league = get_trade_store_of(app).get("me", "11111111")
    assert league is not None
    assert league.players["1"].counted == pytest.approx(kept)


@pytest.mark.parametrize("knockout", [False, True])
def test_the_advice_knows_when_espn_was_read(knockout: bool) -> None:
    raw = _snapshot(leagueType=6) if knockout else _snapshot()
    snapshot = EspnWaiverSnapshot.model_validate(raw)
    early = league_advice(snapshot, READ, _games(READ + timedelta(minutes=91)), READ)
    late = league_advice(snapshot, READ, _games(READ + timedelta(minutes=90)), READ)
    counted = [next(p for p in a.roster if p.player_id == "1").counted for a in (early, late)]
    assert counted == [pytest.approx(8.82), 14.0]


def test_guillotine_bids_drop_the_doubt_once_the_inactives_are_out() -> None:
    raw = _snapshot(
        leagueType=6,
        faabBudget=100,
        faabSpent=0,
        finalScoringPeriod=16,
        teams=[{"id": i, "players": [i], "faabSpent": 0} for i in (1, 2)],
        players=[_player(1, 8.0), _player(2, 8.0), _player(3, 14.0, "QUESTIONABLE")],
    )
    snapshot = EspnWaiverSnapshot.model_validate(raw)
    state = elimination_state(snapshot)
    assert state is not None
    gains = []
    for minutes in (91, 90):
        games = _games(READ + timedelta(minutes=minutes))
        moves = guillotine_bids(snapshot, state, games=games, read_at=READ)
        assert moves is not None
        gains.append(next(m.gain for m in moves if m.add.player_id == "3"))
    assert gains[0] < gains[1]


def _read(status: str, projected: float = 14.0, **more: Any) -> EspnSnapshotPlayer:
    return EspnSnapshotPlayer.model_validate(_player(1, projected, status) | more)


def test_later_weeks_for_a_doubtful_player_and_a_bye_this_week() -> None:
    # Week 15 of 18 with 48 points left: 12 a game, 16 with a bye still to come.
    team = live_player(_read("DOUBTFUL"), 15).team
    assert team is not None
    assert live_player(_read("DOUBTFUL", seasonPerGame=30.0), 15).per_game == 12.0
    for bye in (15, 16):
        assert live_player(_read("DOUBTFUL"), 15, byes={team: bye}).per_game == 16.0


@pytest.mark.parametrize(("platform", "worth"), [(14.0, 14.0), (3.0, 12.0)])
def test_a_cleared_doubtful_player_is_worth_the_larger_number(
    platform: float, worth: float
) -> None:
    player = live_player(_read("DOUBTFUL", platform), 15)
    healthy = _cleared({"1": player}, "1", 12.0)["1"]
    assert (healthy.counted, healthy.plays) == (worth, 1.0)


def test_a_cleared_questionable_player_always_plays() -> None:
    player = live_player(_read("QUESTIONABLE"), 15)
    assert player.plays == 0.72
    assert _cleared({"1": player}, "1", 12.0)["1"].plays == 1.0


def test_the_knockout_advice_hands_the_schedule_to_the_guillotine_bids() -> None:
    raw = _snapshot(
        leagueType=6,
        faabBudget=100,
        faabSpent=0,
        finalScoringPeriod=16,
        teams=[{"id": i, "players": [i], "faabSpent": 0} for i in (1, 2)],
        players=[_player(1, 8.0), _player(2, 8.0), _player(3, 14.0, "QUESTIONABLE")],
    )
    snapshot = EspnWaiverSnapshot.model_validate(raw)
    gains = []
    for minutes in (91, 90):
        advice = league_advice(snapshot, READ, _games(READ + timedelta(minutes=minutes)), READ)
        gains.append(next(m.gain for m in advice.moves if m.add.player_id == "3"))
    assert gains[0] < gains[1]


def test_a_started_questionable_player_has_his_full_number_left() -> None:
    week = espn_week(EspnWaiverSnapshot.model_validate(_snapshot()), READ)
    half = replace(week, live=Live(started=frozenset({"1"}), share={"1": 0.5}))
    left = _Roster(half).left("1")
    full = player_spread(Position.WR, 14.0)
    assert left.mean == 7.0
    assert left.variance == pytest.approx(full.variance / 2)

    ruled_out = {**half.players, "1": replace(half.players["1"], injury="Out")}
    assert _Roster(replace(half, players=ruled_out)).left("1").mean == 0.0
