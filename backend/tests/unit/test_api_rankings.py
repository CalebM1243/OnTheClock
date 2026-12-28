"""Rankings (issue #2196): the order, on made-up players and a made-up Sleeper week."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import DEFAULT_WEEKLY_PROJECTIONS_URL
from ontheclock.api import rankings as rankings_api
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from ontheclock.waivers.live import LiveKnowledge, LivePlayer
from ontheclock.waivers.matchup import Game, WeekLines
from ontheclock.waivers.rankings import ranking, weeks_left
from ontheclock.waivers.rankings_kept import Places
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import MINE, PROJECTED, ROUTE, install, row

NOW = datetime(2026, 11, 22, 19, 0, tzinfo=UTC)
QB, RB, WR = Position.QB, Position.RB, Position.WR


def _player(pid: str, position: Position, points: float, **more: Any) -> LivePlayer:
    team = more.pop("team", "KC")
    return LivePlayer(pid, pid.upper(), position, team, more.pop("injury", None), points, points)


def _game(kickoff: datetime, *, home: bool = True) -> Game:
    return Game(-3 if home else 3, 44, home, kickoff)


def _ranked(players: list[LivePlayer], games: Mapping[str, Game], span: str = "week") -> list[str]:
    by_id = {p.player_id: p for p in players}
    found = ranking(
        by_id,
        games,
        LiveKnowledge(11, by_id),
        week=11,
        span=span,  # type: ignore[arg-type]
        now=NOW,
    )
    return [r.player.player_id for r in found]


def test_most_points_first_and_nobody_who_cannot_play() -> None:
    games = {"KC": _game(NOW + timedelta(hours=2))}
    players = [
        _player("b", RB, 10),
        _player("a", RB, 14),
        _player("hurt", RB, 20, injury="Out"),
        _player("bye", WR, 18, team="DEN"),
        _player("idp", Position.LB, 30),
        _player("none", WR, 0),
    ]
    assert _ranked(players, games) == ["a", "b"]


def test_a_game_under_way_or_over_keeps_its_players() -> None:
    games = {"KC": _game(NOW - timedelta(hours=5)), "DEN": _game(NOW - timedelta(hours=1))}
    players = [_player("done", RB, 10), _player("on", WR, 8, team="DEN")]
    by_id = {p.player_id: p for p in players}
    found = ranking(by_id, games, LiveKnowledge(11, by_id), week=11, span="week", now=NOW)
    assert [(r.player.player_id, r.state) for r in found] == [("done", "over"), ("on", "playing")]


def test_without_a_schedule_nobody_is_left_off_for_a_bye() -> None:
    assert _ranked([_player("a", QB, 20)], {}) == ["a"]


def test_the_rest_of_the_season_is_what_trades_adds_up() -> None:
    players = {p.player_id: p for p in [_player("a", RB, 14), _player("b", WR, 9)]}
    knowledge = LiveKnowledge(11, players)
    found = ranking(players, {}, knowledge, week=11, span="rest", now=NOW)
    for ranked in found:
        pid = ranked.player.player_id
        added = sum(knowledge.outlook(pid, w, 11) for w in weeks_left(11))
        assert ranked.points == round(added, 1)
    assert list(weeks_left(11)) == list(range(11, 18))
    assert list(weeks_left(18)) == [18]


def test_places_say_who_moved_since_yesterday(tmp_path: Path) -> None:
    places = Places(tmp_path)
    assert places.moves("k", date(2026, 11, 21), ["a", "b", "c"]) == {}
    again = Places(tmp_path)
    assert again.moves("k", date(2026, 11, 22), ["c", "a", "new"]) == {"c": 2, "a": -1}
    assert again.moves("k", date(2026, 11, 24), ["a"]) == {}


def test_a_file_that_cannot_be_read_costs_only_the_arrows(tmp_path: Path) -> None:
    (tmp_path / "rankings-places.json").write_text("not json", "utf-8")
    assert Places(tmp_path).moves("k", date(2026, 11, 22), ["a"]) == {}
    assert Places(None).moves("k", date(2026, 11, 22), ["a"]) == {}


class _Lines:
    def now(self) -> datetime:
        return NOW

    async def byes(self, season: int) -> dict[str, int]:
        return {}

    async def week(self, season: int, week: int) -> WeekLines:
        return WeekLines({"KC": _game(NOW + timedelta(hours=3))}, NOW)


def _api() -> TestClient:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    app.state.game_lines = _Lines()
    return TestClient(app)


def _catches(fake: FakeSleeperAPI) -> None:
    """The made-up week, with catches, so that the scorings differ."""
    rows = [
        {**r, "stats": {**r["stats"], "rec": 6.0 if r["player"]["position"] == "WR" else 1.0}}
        for r in PROJECTED
    ]
    fake.router.get(url__startswith=f"{DEFAULT_WEEKLY_PROJECTIONS_URL}/projections/").mock(
        side_effect=lambda request: httpx.Response(200, json=rows)
    )


@pytest.mark.parametrize(("scoring", "rec"), [("ppr", 1.0), ("half", 0.5), ("std", 0.0)])
def test_the_numbers_are_the_lineup_tabs(
    fake_sleeper: FakeSleeperAPI, scoring: str, rec: float
) -> None:
    install(fake_sleeper, scoring_settings={"rec": rec} if rec else {"pass_td": 4})
    _catches(fake_sleeper)
    fake_sleeper.responses["/league/1180000000000000777/matchups/11"] = [
        {"roster_id": 1, "matchup_id": 1, "starters": ["q1", "r1", "r3", "w1", "w2"]},
        {"roster_id": 2, "matchup_id": 1, "starters": ["theirs", "0", "0", "0", "0"]},
    ]
    with _api() as api:
        ranked = api.get("/api/v1/rankings", params={"scoring": scoring}).json()
        lineup = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert lineup.status_code == 200, lineup.text
    points = {p["playerId"]: p["points"] for p in ranked["players"]}
    seated = [s["player"] for s in lineup.json()["best"] if s["player"]]
    assert {p["playerId"] for p in seated} <= set(MINE)
    for player in seated:
        counted = player.get("counted")
        assert points[player["playerId"]] == (player["projected"] if counted is None else counted)
    order = [p["points"] for p in ranked["players"]]
    assert order == sorted(order, reverse=True)
    assert [p["rank"] for p in ranked["players"]] == list(range(1, len(order) + 1))


def _settled(fake_sleeper: FakeSleeperAPI) -> int:
    """The requests made, once the weeks still being read have all been asked for: a week
    with no stats fails the season read while its neighbours are still on their way."""
    count = -1
    while count != len(fake_sleeper.router.calls):
        count = len(fake_sleeper.router.calls)
        time.sleep(0.2)
    return count


def test_one_read_for_many_visitors_and_one_position_at_a_time(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    install(fake_sleeper)
    with _api() as api:
        first = api.get("/api/v1/rankings", params={"position": "FLEX"}).json()
        asked = _settled(fake_sleeper)
        again = api.get("/api/v1/rankings", params={"position": "QB"}).json()
        assert len(fake_sleeper.router.calls) == asked
    assert (first["week"], first["weeks"], first["closed"]) == (11, 1, None)
    assert {p["position"] for p in first["players"]} == {"RB", "WR"}
    assert [p["name"] for p in again["players"]] == ["Quinn Alpha", "Quinn Bench"]


async def test_a_kept_scoring_does_not_wait_while_others_are_worked_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made: list[str] = []
    slow = asyncio.Event()

    async def make(request: Any, service: Any, scoring: str, premium: float, span: str) -> Any:
        made.append(f"{scoring} {span}")
        if scoring != "ppr":
            await slow.wait()
        return SimpleNamespace(at=time.monotonic(), scoring=scoring)

    monkeypatch.setattr(rankings_api, "_made", make)
    service: Any = None
    request: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))

    async def ask(scoring: Any, span: Any = "week") -> Any:
        return await asyncio.wait_for(rankings_api._kept(request, service, scoring, 0.0, span), 5)

    await ask("ppr")
    others = [asyncio.create_task(ask(s)) for s in ("std", "std", "half")]
    await asyncio.sleep(0)
    assert (await asyncio.wait_for(ask("ppr"), 0.5)).scoring == "ppr"
    assert (await asyncio.wait_for(ask("ppr", "rest"), 0.5)).scoring == "ppr"
    slow.set()
    assert [k.scoring for k in await asyncio.gather(*others)] == ["std", "std", "half"]
    assert sorted(made) == ["half week", "ppr rest", "ppr week", "std week"]


def test_a_tight_end_premium_counts(fake_sleeper: FakeSleeperAPI) -> None:
    install(fake_sleeper)
    end = row("t1", "Tom", "End", "TE", 8)
    end["stats"] |= {"rec": 4.0, "bonus_rec_te": 4.0}
    fake_sleeper.router.get(url__startswith=f"{DEFAULT_WEEKLY_PROJECTIONS_URL}/projections/").mock(
        side_effect=lambda request: httpx.Response(200, json=[*PROJECTED, end])
    )
    with _api() as api:
        plain = api.get("/api/v1/rankings", params={"position": "TE"}).json()
        more = api.get("/api/v1/rankings", params={"position": "TE", "te_premium": "0.5"}).json()
    assert more["players"][0]["points"] == plain["players"][0]["points"] + 2.0


def test_out_of_season_it_says_when_it_opens_again(fake_sleeper: FakeSleeperAPI) -> None:
    install(fake_sleeper)
    fake_sleeper.responses["/state/nfl"] = {"season": "2027", "season_type": "off", "week": 0}
    with _api() as api:
        found = api.get("/api/v1/rankings").json()
    assert found["players"] == []
    assert found["closed"].startswith("Rankings open again")


def test_four_positions_at_once_are_the_single_lists(fake_sleeper: FakeSleeperAPI) -> None:
    install(fake_sleeper)
    with _api() as api:
        four = api.get("/api/v1/rankings", params={"position": "four"}).json()["players"]
        asked = _settled(fake_sleeper)
        alone = [
            p
            for position in ("QB", "RB", "WR", "TE")
            for p in api.get("/api/v1/rankings", params={"position": position}).json()["players"][
                : rankings_api.FOUR_ROWS
            ]
        ]
        assert len(fake_sleeper.router.calls) == asked
    assert four == alone
    assert [p["rank"] for p in four if p["position"] == "QB"] == [1, 2]


def test_each_of_the_four_stops_at_its_most(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rankings_api, "FOUR_ROWS", 1)
    install(fake_sleeper)
    with _api() as api:
        four = api.get("/api/v1/rankings", params={"position": "four"}).json()["players"]
    assert [(p["position"], p["rank"]) for p in four][:3] == [("QB", 1), ("RB", 1), ("WR", 1)]
