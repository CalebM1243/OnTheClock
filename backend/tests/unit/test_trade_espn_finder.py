"""Trade ideas on ESPN leagues (docs/TRADES.md, "Trade ideas on ESPN leagues"): half
ESPN's values, half the form estimate. Every league and number here is made up, except
the route test on the real ESPN league fixture, where Sleeper is the made-up part."""

from __future__ import annotations

import json
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.mapping import POSITIONS, PRO_TEAMS, defense_team
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.adapters.sleeper.client import DEFAULT_WEEKLY_PROJECTIONS_URL as WEEKLY_URL
from ontheclock.api import trades as trades_api
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from ontheclock.trades import finder
from ontheclock.trades.analysis import SideResult
from ontheclock.trades.espn import espn_trade_league
from ontheclock.trades.espn_finder import (
    UNMATCHED,
    EspnValue,
    Matches,
    espn_finder_league,
    espn_ideas,
    match_players,
    scoring_of,
)
from ontheclock.trades.finder import Idea, find_trades
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.points import PlayerPoints
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.knowledge import Knowledge, Outlook
from ontheclock.waivers.live import LiveKnowledge, LivePlayer
from ontheclock.waivers.live_form import LiveForm
from tests.conftest import FakeSleeperAPI
from tests.unit.test_trade_finder import _any_model, season_league, season_stats

REAL = json.loads(
    (Path(__file__).parent.parent / "fixtures/espn/league/snapshots/waivers.json").read_text(
        encoding="utf-8"
    )
)
AT = datetime(2026, 11, 1, tzinfo=UTC)
ESPN_LEAGUE = "424242"
ROUTE = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"


def _snapshot(**changes: Any) -> dict[str, Any]:
    """The real league, moved back to a week with games left and no deadline."""
    base = {**REAL, "period": 9}
    base.pop("tradeDeadline", None)
    return base | changes


# ------------------------------------------------------------------- the values


class _Fixed:
    """An outlook that gives every player ``points`` a game."""

    def __init__(self, points: float) -> None:
        self.points = points

    def per_game(self, player_id: str, week: int) -> float:
        return self.points

    def expected(self, player_id: str, week: int) -> float:
        return self.points

    def outlook(self, player_id: str, week: int, now: int) -> float:
        return self.points


def _value(players: dict[str, LivePlayer], projected: set[str]) -> EspnValue:
    stats, _ = season_stats(4)
    form = LiveForm(9, Knowledge(stats), players)
    return EspnValue(form, _Fixed(10.0), frozenset(projected))


def _player(pid: str, position: str, per_game: float, injury: str | None = None) -> LivePlayer:
    return LivePlayer(pid, pid, Position(position), "AAA", injury, per_game, per_game)


def test_a_skill_player_is_half_espn_and_half_form() -> None:
    value = _value({"RB1": _player("RB1", "RB", 20.0)}, {"RB1"})
    assert value.per_game("RB1", 9) == pytest.approx(15.0)


@pytest.mark.parametrize("position", ["K", "DEF"])
def test_kickers_and_defenses_keep_espns_number(position: str) -> None:
    value = _value({"x": _player("x", position, 7.0)}, {"x"})
    assert value.per_game("x", 9) == 7.0


def test_without_an_espn_projection_the_form_estimate_stands() -> None:
    value = _value({"RB1": _player("RB1", "RB", 0.0)}, set())
    assert value.per_game("RB1", 9) == 10.0
    value = _value({"RB1": _player("RB1", "RB", 0.0)}, {"RB1"})
    assert value.per_game("RB1", 9) == 5.0  # ESPN projects 0, which counts


def test_an_unmatched_player_counts_at_espns_number() -> None:
    pid = UNMATCHED + "77"
    value = _value({pid: _player(pid, "RB", 8.0)}, {pid})
    assert value.per_game(pid, 9) == 8.0
    assert value.per_game("nobody", 9) == 0.0
    assert value.expected("nobody", 9) == 0.0


def test_the_chance_to_play_follows_espns_status() -> None:
    players = {
        "new1": _player("new1", "RB", 20.0),
        "new2": _player("new2", "RB", 20.0, "Out"),
        "new3": _player("new3", "RB", 20.0, "Questionable"),
    }
    value = _value(players, set(players))
    assert value.expected("new2", 9) == 0.0
    assert 0 < value.expected("new3", 9) < value.expected("new1", 9)
    later = value.outlook("new2", 10, 9)  # the return table, not zero for the season
    assert 0 < later < value.outlook("new1", 10, 9)


def test_a_bye_is_worth_nothing() -> None:
    value = _value({"RB1": replace(_player("RB1", "RB", 20.0), bye_week=11)}, {"RB1"})
    assert value.outlook("RB1", 11, 9) == 0.0
    assert value.outlook("RB1", 12, 9) > 0


# ------------------------------------------------------------------- the league


def _made_up() -> tuple[TradeLeague, Matches, Outlook]:
    """:func:`season_league` as if it were ESPN's: same ids, ESPN valuing everyone at
    twice the made-up form level."""
    league, stats = season_league()
    players = {
        p: replace(x, per_game=2 * stats.preseason[p], this_week=2 * stats.preseason[p])
        for p, x in league.players.items()
    }
    espn = replace(league, players=players, outlook=None)
    matches = Matches({p: p for p in players}, frozenset(players))
    board = LiveForm(espn.week, Knowledge(stats), league.players)
    return espn, matches, board


def test_the_look_alike_board_reads_form_and_the_value_reads_half_and_half() -> None:
    espn, matches, board = _made_up()
    found = espn_finder_league(espn, matches, board, {})
    made = found.league
    points = PlayerPoints(made)
    table = finder._table(made, points, Lineups(points), found.board)
    some = "RB1"
    assert table.board.per_game[table.ids.index(some)] == pytest.approx(board.per_game(some, made.week))
    assert made.outlook is not None
    wanted = 0.5 * espn.players[some].per_game + 0.5 * board.per_game(some, made.week)
    assert made.outlook.per_game(some, made.week) == pytest.approx(wanted)


def test_an_unmatched_player_is_in_no_idea() -> None:
    league, _ = season_league()
    before = find_trades(league, "1", model=_any_model())
    assert before
    named = frozenset(p for i in before for p in (*i.gives, *i.gets))
    after = find_trades(league, "1", model=_any_model(), untradeable=named)
    assert after
    for idea in after:
        assert named.isdisjoint((*idea.gives, *idea.gets, *idea.sides[0].dropped))


def test_without_the_season_stats_there_are_no_ideas() -> None:
    espn, matches, _ = _made_up()
    found = espn_finder_league(espn, matches, LiveKnowledge(espn.week, espn.players), {})
    assert found.league.outlook is None
    why = finder.unavailable(found.league, found.board)
    assert why is not None
    assert "stats" in why


def test_a_passed_deadline_and_an_early_week_say_so() -> None:
    espn, _, _ = _made_up()
    assert finder.blocked(espn) is None
    gone = replace(espn, deadline_at=datetime.now(UTC) - timedelta(minutes=1))
    assert finder.blocked(gone) == "The trade deadline has passed."
    assert finder.hidden(gone)
    open_still = replace(espn, deadline_at=datetime.now(UTC) + timedelta(days=1))
    assert finder.blocked(open_still) is None
    early = finder.blocked(replace(espn, week=3))
    assert early is not None
    assert "week 4" in early


def test_ids_go_to_the_finder_and_come_back() -> None:
    snapshot = EspnWaiverSnapshot.model_validate(_snapshot())
    index = SleeperIndex.from_payload(_player_list(snapshot, unmatched=1))
    matches = match_players(snapshot, index)
    assert len(matches.ids) == len(snapshot.players)
    assert sum(p.startswith(UNMATCHED) for p in matches.ids.values()) == 1
    defense = next(p for p in snapshot.players if defense_team(p.id))
    assert matches.finder(str(defense.id)) == defense_team(defense.id)
    assert matches.finder("999999999") == UNMATCHED + "999999999"

    league = espn_trade_league(snapshot, AT)
    me = league.teams[0]
    mine, theirs = matches.finder(me.players[0]), matches.finder(league.teams[1].players[0])
    ideas = [
        Idea(
            "2",
            "Them",
            (
                _side("1", (mine,), (theirs,)),
                _side("2", (theirs,), (mine,)),
            ),
            6,
        )
    ]
    [back] = espn_ideas(ideas, matches)
    assert back.gives == (me.players[0],)
    assert back.gets == (league.teams[1].players[0],)


def _side(team: str, gives: tuple[str, ...], gets: tuple[str, ...]) -> SideResult:
    return SideResult(
        team_id=team,
        label=team,
        gives=gives,
        gets=gets,
        dropped=(),
        points_given=0,
        points_got=0,
        lineup_before=0,
        lineup_after=0,
    )


def test_the_scoring_is_read_from_the_rules() -> None:
    snapshot = EspnWaiverSnapshot.model_validate(_snapshot())
    scoring = scoring_of(snapshot)
    assert scoring is not None
    assert scoring["pass_td"] > 0
    assert scoring_of(EspnWaiverSnapshot.model_validate(_snapshot(scoringItems=None))) is None


# ------------------------------------------------------------------- the route


def _sid(n: int) -> str:
    return str(100_000 + n)


def _player_list(snapshot: EspnWaiverSnapshot, *, unmatched: int = 0) -> dict[str, Any]:
    """A Sleeper player list naming the snapshot's players but the last ``unmatched``."""
    named = [p for p in snapshot.players if not defense_team(p.id)]
    found = named[: len(named) - unmatched]
    out = {
        _sid(n): {
            "player_id": _sid(n),
            "full_name": p.full_name,
            "position": POSITIONS[p.default_position_id].value,
            "team": PRO_TEAMS.get(p.pro_team_id or 0),
            "espn_id": p.id,
        }
        for n, p in enumerate(found)
    }
    filler = {
        f"f{i}": {"player_id": f"f{i}", "full_name": f"Filler {i}", "position": "WR"}
        for i in range(2100)
    }
    return out | filler


def _rows(snapshot: EspnWaiverSnapshot, week: int | None) -> list[dict[str, Any]]:
    """Made-up Sleeper rows: each player scores about what ESPN projects for him."""
    rows: list[dict[str, Any]] = []
    named = [p for p in snapshot.players if not defense_team(p.id)]
    ids = [(_sid(n), p) for n, p in enumerate(named)]
    ids += [(str(defense_team(p.id)), p) for p in snapshot.players if defense_team(p.id)]
    for sid, p in ids:
        position = POSITIONS[p.default_position_id].value
        points = max(1.0, (p.season_per_game or 4.0) + (week or 0) % 3 - 1)
        rows.append(
            {
                "player_id": sid,
                "week": week,
                "stats": {
                    "gp": 1,
                    "pts_std": points,
                    "rush_yd": points * 5,
                    "rec_yd": points * 3,
                    "rec": points / 4,
                    "adp_ppr": 1 + len(rows),
                },
                "player": {
                    "first_name": "P",
                    "last_name": sid,
                    "position": position,
                    "team": PRO_TEAMS.get(p.pro_team_id or 0) or "KC",
                },
            }
        )
    return rows


@pytest.fixture
def sleeper(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    snapshot = EspnWaiverSnapshot.model_validate(_snapshot())
    fake_sleeper.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 9}
    fake_sleeper.responses["/players/nfl"] = _player_list(snapshot, unmatched=2)

    def projections(request: httpx.Request) -> httpx.Response:
        tail = request.url.path.rsplit("/", 1)[-1]
        week = int(tail) if len(tail) <= 2 else None
        return httpx.Response(200, json=_rows(snapshot, week))

    def stats(request: httpx.Request) -> httpx.Response:
        if "/stats/nfl/2026/" in request.url.path and "/stats/nfl" in fake_sleeper.broken:
            return httpx.Response(500)
        return httpx.Response(200, json=_rows(snapshot, int(request.url.path.rsplit("/", 1)[-1])))

    for base in (DEFAULT_PROJECTIONS_URL, WEEKLY_URL):
        fake_sleeper.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=projections
        )
    fake_sleeper.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/stats/").mock(
        side_effect=stats
    )
    return fake_sleeper


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def _ask(api: TestClient, snapshot: dict[str, Any], team: str = "4") -> Any:
    posted = api.post(f"{ROUTE}/waivers", json=snapshot)
    assert posted.status_code == 200, posted.text
    return api.post(f"{ROUTE}/trade-ideas", json={"team": team})


def test_ideas_for_the_real_league_come_quickly(sleeper: FakeSleeperAPI) -> None:
    snapshot = _snapshot()
    with _api() as api:
        started = time.monotonic()
        answer = _ask(api, snapshot)
        took = time.monotonic() - started
        assert answer.status_code == 200, answer.text
        body = answer.json()
        assert took < 10, f"{took:.1f} s"
        assert body["unavailable"] is None
        assert body["hidden"] is False
        ids = {str(p["id"]) for p in snapshot["players"]}
        assert body["ideas"]
        for idea in body["ideas"]:
            assert {p["playerId"] for p in idea["gives"] + idea["gets"]} <= ids
        again = api.post(f"{ROUTE}/trade-ideas", json={"team": "4"})
        assert again.json() == body


def test_the_leagues_scoring_reaches_the_form_estimate(
    sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[np.ndarray] = []

    def found(
        league: TradeLeague,
        team: str,
        *,
        until: float,
        board: Outlook,
        untradeable: frozenset[str],
    ) -> list[Idea]:
        points = PlayerPoints(league)
        seen.append(finder._table(league, points, Lineups(points), board).board.per_game)
        return []

    monkeypatch.setattr(trades_api, "find_trades", found)
    richer = [
        item | {"points": item["points"] * 3} if item["statId"] == 24 else item
        for item in REAL["scoringItems"]  # 24: rushing yards
    ]
    assert richer != REAL["scoringItems"]
    with _api() as api:
        assert _ask(api, _snapshot()).json()["unavailable"] is None
        assert _ask(api, _snapshot(scoringItems=richer)).json()["unavailable"] is None
    first, second = seen
    assert second.sum() > first.sum()


@pytest.mark.parametrize(
    ("changes", "says"),
    [
        ({"scoringItems": None}, "newest extension"),
        ({"period": 3}, "start in week 4"),
        ({"tradeDeadline": 1_000_000_000_000}, "deadline has passed"),
    ],
)
def test_why_there_are_no_ideas(
    sleeper: FakeSleeperAPI, changes: dict[str, Any], says: str
) -> None:
    with _api() as api:
        body = _ask(api, _snapshot(**changes)).json()
    assert body["ideas"] == []
    assert says in body["unavailable"]


def test_stats_that_cannot_be_read_are_never_replaced_by_espns_numbers(
    sleeper: FakeSleeperAPI,
) -> None:
    sleeper.broken["/stats/nfl"] = 500
    with _api() as api:
        body = _ask(api, _snapshot()).json()
    assert body["ideas"] == []
    assert "game stats" in body["unavailable"]


def test_without_the_player_list_it_says_so(sleeper: FakeSleeperAPI) -> None:
    sleeper.broken["/players/nfl"] = 500
    with _api() as api:
        body = _ask(api, _snapshot()).json()
    assert "player list" in body["unavailable"]


def test_a_league_of_another_week_or_season_is_refused(sleeper: FakeSleeperAPI) -> None:
    sleeper.responses["/state/nfl"] = {"season": "2027", "season_type": "regular", "week": 9}
    with _api() as api:
        assert _ask(api, _snapshot()).status_code == 409


def test_bad_requests(sleeper: FakeSleeperAPI) -> None:
    with _api() as api:
        assert api.post(f"{ROUTE}/trade-ideas", json={"team": "4"}).status_code == 404
        assert _ask(api, _snapshot(), team="99").status_code == 422
        assert api.post(f"{ROUTE}/trade-ideas", json={"team": "x"}).status_code == 422
