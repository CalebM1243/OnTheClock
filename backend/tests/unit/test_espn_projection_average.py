"""This week's number on ESPN pages: ESPN's and Sleeper's averaged (issue #660,
docs/WAIVERS.md, "This week's number"), on the real league fixture. Sleeper is a
stand-in: its names, positions and teams are real, its numbers are each test's."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.mapping import PRO_TEAMS, nfl_team
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList
from ontheclock.trades.store import get_trade_store_of
from ontheclock.waivers.espn import (
    EspnSnapshotPlayer,
    EspnSnapshotScoringItem,
    live_player,
)
from ontheclock.waivers.espn_news import EspnNews, News, week_points
from ontheclock.waivers.espn_store import EspnWaiverStore
from ontheclock.waivers.live import LiveKnowledge, LivePlayer
from ontheclock.waivers.matchup import Game, WeekLines
from ontheclock.waivers.service import WaiverService

DIR = Path(__file__).parent.parent / "fixtures" / "espn" / "league"
LEAGUE = "/api/v1/espn/leagues/11111111"
NAMES: dict[str, list[Any]] = json.loads((DIR / "sleeper-names.json").read_text(encoding="utf-8"))
SNAPSHOT: dict[str, Any] = json.loads(
    (DIR / "snapshots" / "waivers.json").read_text(encoding="utf-8")
)
WEEK, SEASON = SNAPSHOT["period"], SNAPSHOT["season"]

# ESPN stat ids: 3 passing yards, 4 passing TD, 42 receiving yards, 43 receiving TD,
# 53 receptions.
PPR: list[dict[str, Any]] = [
    {"statId": 3, "points": 0.04},
    {"statId": 4, "points": 4},
    {"statId": 53, "points": 1},
]
HALF: list[dict[str, Any]] = [*PPR[:2], {"statId": 53, "points": 0.5}]
SIX_POINT_PASSING: list[dict[str, Any]] = [PPR[0], {"statId": 4, "points": 6}, PPR[2]]
STATS = {"pts_std": 10.0, "rec": 4.0, "pass_td": 2.0}
"""Every stand-in row: 10 standard points (2 passing TDs and 2 more), 4 catches."""
PPR_POINTS = 14.0


def _payload() -> dict[str, Any]:
    out = {}
    for pid, (name, position, team) in NAMES.items():
        first, _, last = name.partition(" ")
        out[pid] = {"first_name": first, "last_name": last, "position": position, "team": team}
    return out


def _row(pid: str, stats: dict[str, float] = STATS) -> SleeperStatRow:
    name, position, team = NAMES[pid]
    first, _, last = name.partition(" ")
    player = {"first_name": first, "last_name": last, "position": position, "team": team}
    return SleeperStatRow.model_validate(
        {"player_id": pid, "week": WEEK, "category": "proj", "stats": stats, "player": player}
    )


def _espn(position: int = 3, projected: float | None = 8.0, **more: Any) -> EspnSnapshotPlayer:
    fields: dict[str, Any] = {"id": 1, "full_name": "A B", "pro_team_id": 1} | more
    return EspnSnapshotPlayer(default_position_id=position, projected=projected, **fields)


TEAM = nfl_team(1) or ""
KICKOFF = datetime(2026, 12, 20, 18, 0, tzinfo=UTC)
BEFORE = KICKOFF - timedelta(days=1)


GAMES = WeekLines({TEAM: Game(None, None, True, KICKOFF)}, KICKOFF)


def _live(
    player: EspnSnapshotPlayer,
    sleeper: float | None = 12.0,
    read_at: datetime | None = BEFORE,
    games: WeekLines | None = GAMES,
) -> LivePlayer:
    return live_player(player, WEEK, games=games, read_at=read_at, sleeper=sleeper)


@pytest.mark.parametrize("position", [1, 2, 3, 4])
def test_the_four_positions_are_averaged(position: int) -> None:
    player = _live(_espn(position))
    assert (player.this_week, player.averaged) == (10.0, True)


@pytest.mark.parametrize(
    ("espn", "sleeper", "read_at", "games"),
    [
        (_espn(), None, BEFORE, GAMES),  # no sure match
        (_espn(), 0.0, BEFORE, GAMES),  # Sleeper has 0
        (_espn(projected=0.0), 12.0, BEFORE, GAMES),  # ESPN has 0
        (_espn(projected=None), 12.0, BEFORE, GAMES),  # ESPN has none
        (_espn(5), 12.0, BEFORE, GAMES),  # a kicker
        (_espn(16), 12.0, BEFORE, GAMES),  # a defense
        (_espn(), 12.0, KICKOFF, GAMES),  # his game has started
        (_espn(), 12.0, BEFORE, None),  # no schedule
        (_espn(), 12.0, None, GAMES),
    ],
)
def test_espns_number_stands_alone(
    espn: EspnSnapshotPlayer,
    sleeper: float | None,
    read_at: datetime | None,
    games: WeekLines | None,
) -> None:
    player = _live(espn, sleeper, read_at, games)
    assert (player.this_week, player.averaged) == (espn.projected or 0.0, False)


def test_a_questionable_player_is_marked_down_once() -> None:
    player = _live(_espn(projected=14.0, injury_status="QUESTIONABLE"), 10.0)
    assert player.this_week == 12.0
    expected = LiveKnowledge(WEEK, {"1": player}).expected("1", WEEK)
    assert expected == pytest.approx(12.0 * 0.63)


def test_later_weeks_do_not_change() -> None:
    plain = _live(_espn(season_per_game=9.0), None)
    mixed = _live(_espn(season_per_game=9.0))
    assert mixed.per_game == plain.per_game


def _news(*rows: SleeperStatRow) -> News:
    return News(
        False, {r.player_id: r for r in rows}, BEFORE, SleeperIndex.from_payload(_payload())
    )


def _of_position(wanted: Position) -> tuple[str, EspnSnapshotPlayer]:
    index = SleeperIndex.from_payload(_payload())
    for raw in SNAPSHOT["players"]:
        player = EspnSnapshotPlayer.model_validate(raw)
        found = index.by_name(player.full_name, wanted, nfl_team(player.pro_team_id))
        if found is not None:
            return found.player_id, player
    raise AssertionError(wanted)


def _rules(items: list[dict[str, Any]]) -> list[EspnSnapshotScoringItem]:
    return [EspnSnapshotScoringItem.model_validate(i) for i in items]


@pytest.mark.parametrize(
    ("rules", "points"), [(PPR, 14.0), (HALF, 12.0), (SIX_POINT_PASSING, 18.0)]
)
def test_sleepers_number_is_in_the_leagues_scoring(
    rules: list[dict[str, Any]], points: float
) -> None:
    pid, player = _of_position(Position.QB)
    # Standard scoring pays 4 a passing TD, 0 a catch; the rows list no yards.
    found = week_points([player], _rules(rules), _news(_row(pid)))
    assert found == {player.id: pytest.approx(points)}


def test_who_gets_no_sleeper_number() -> None:
    pid, player = _of_position(Position.WR)
    news = _news(_row(pid))
    assert week_points([player], None, news) == {}
    assert week_points([player], [], news) == {}
    assert week_points([player], _rules(PPR), _news()) == {}  # not projected this week
    assert week_points([player], _rules(PPR), _news(_row(pid, {"rec": 4.0}))) == {}
    assert week_points([_espn(full_name="Nobody Atall")], _rules(PPR), news) == {}
    kicker_id, kicker = _of_position(Position.K)
    assert week_points([kicker], _rules(PPR), _news(_row(kicker_id))) == {}


class Sleeper:
    def __init__(self) -> None:
        self.down = False

    async def get_raw_nfl_state(self) -> dict[str, Any]:
        if self.down:
            raise OSError("down")
        return {"season": str(SEASON), "season_type": "regular", "week": WEEK}

    async def get_week_projections(self, season: str, week: int) -> list[SleeperStatRow]:
        return [_row(pid) for pid in NAMES]


class Lines:
    def __init__(self) -> None:
        self.kicked_off = False

    def now(self) -> datetime:
        return datetime.now(UTC) + (timedelta(days=2) if self.kicked_off else timedelta())

    async def week(self, season: int, week: int) -> WeekLines | None:
        at = KICK
        teams = filter(None, map(nfl_team, PRO_TEAMS))
        return WeekLines({team: Game(None, None, True, at) for team in teams}, datetime.now(UTC))

    async def byes(self, season: int) -> dict[str, int]:
        return {}


KICK = datetime.now(UTC) + timedelta(days=1)
SCORED = SNAPSHOT | {"scoringItems": PPR}


def _client(**settings: Any) -> Any:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000, **settings))
    client = TestClient(app)
    sleeper = Sleeper()

    async def players() -> Any:
        return _payload()

    app.state.espn_news = EspnNews(
        WaiverService(sleeper, in_season_form=False),  # type: ignore[arg-type]
        SleeperPlayerList(players, PlayerListLimits(min_players=0)),
    )
    app.state.espn_waivers = EspnWaiverStore()
    app.state.game_lines = Lines()
    return client, sleeper


def _post(client: TestClient, snapshot: dict[str, Any] = SCORED) -> dict[str, Any]:
    answer = client.post(f"{LEAGUE}/waivers", json=snapshot)
    assert answer.status_code == 200, answer.text
    body: dict[str, Any] = answer.json()
    return body


def _espn_number(player_id: str) -> float:
    found = next(p for p in SNAPSHOT["players"] if str(p["id"]) == player_id)
    return float(found.get("projected") or 0.0)


def _check_averaged(roster: list[dict[str, Any]]) -> dict[str, float]:
    mixed = {p["playerId"]: p["projected"] for p in roster if p["averaged"]}
    assert len(mixed) >= 8
    for player_id, number in mixed.items():
        assert number == pytest.approx((_espn_number(player_id) + PPR_POINTS) / 2, abs=0.06)
    assert not any(p["averaged"] for p in roster if p["position"] in ("K", "DEF"))
    return mixed


def test_the_three_tabs_show_the_same_number() -> None:
    client, _ = _client(espn_projection_average=True)
    with client:
        body = _post(client)
        mixed = _check_averaged(body["roster"])
        assert body["injuriesAt"] is None, "injury news is off: only the numbers"
        lineup = client.get(f"{LEAGUE}/lineup").json()
        seats = {
            s["player"]["playerId"]: s["player"]["projected"]
            for s in lineup["best"]
            if s["player"] is not None
        }
        shared = [p for p in mixed if p in seats]
        assert shared
        for player_id in shared:
            assert seats[player_id] == pytest.approx(mixed[player_id], abs=0.06)
        store = get_trade_store_of(client.app)
        (league,) = store._by_caller.values()
        traded = next(iter(league.values()))[0].players
        for player_id in mixed:
            assert traded[player_id].this_week == pytest.approx(mixed[player_id], abs=0.06)


def test_a_kickoff_keeps_the_numbers_already_shown() -> None:
    client, _ = _client(espn_projection_average=True)
    with client:
        early = _check_averaged(_post(client)["roster"])
        client.app.state.game_lines.kicked_off = True
        late = client.get(f"{LEAGUE}/waivers").json()
        assert _check_averaged(late["roster"]) == early


@pytest.mark.parametrize("why", ["switched off", "Sleeper down", "older extension"])
def test_espn_alone(why: str) -> None:
    client, sleeper = _client(espn_projection_average=why != "switched off")
    sleeper.down = why == "Sleeper down"
    with client:
        older = {k: v for k, v in SNAPSHOT.items() if k != "scoringItems"}
        body = _post(client, older if why == "older extension" else SCORED)
        assert not any(p["averaged"] for p in body["roster"])
        for player in body["roster"]:
            if player["projected"]:
                assert player["projected"] == pytest.approx(
                    _espn_number(player["playerId"]), abs=0.06
                )
