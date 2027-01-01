"""The League page tabs share the reads of weeks that are over
(``adapters/sleeper/weeks.py``): the answers are the same, with fewer Sleeper calls."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.errors import PlatformUnavailableError
from ontheclock.adapters.sleeper import SharedSleeperClient, SleeperClient, weeks
from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.powerrank.service import weeks_from_sleeper
from ontheclock.rivalry.sleeper import games_of_week
from tests.conftest import FakeSleeperAPI

LEAGUE = "1180000000000000901"
PAST = "1180000000000000900"
WEEK = 6
PLAYERS = [str(n) for n in range(1, 9)]
TABS = ("transactions", "rivalries", "playoff-odds", "draft-report", "power")


def _row(pid: str) -> dict[str, Any]:
    return {"player_id": pid, "stats": {"pts_std": 1}, "player": {
        "first_name": "P", "last_name": pid, "position": "RB", "team": "KC"}}  # fmt: skip


def _matchups(week: int, season: int, played: bool) -> list[dict[str, Any]]:
    out = []
    for team in range(1, 5):
        players = PLAYERS[(team - 1) * 2 : team * 2]
        points = {p: float((int(p) * week + season) % 17 + 1) if played else 0.0 for p in players}
        out.append({"roster_id": team, "matchup_id": (team + week) % 2 + 1 if team < 3 else
                    (team + week + 1) % 2 + 1, "points": sum(points.values()),
                    "starters": players, "players": players, "players_points": points})  # fmt: skip
    return out


def _league(league_id: str, season: int, previous: str | None, status: str) -> dict[str, Any]:
    return {
        "league_id": league_id, "season": str(season), "total_rosters": 4, "status": status,
        "previous_league_id": previous, "roster_positions": ["RB", "RB", "BN"],
        "scoring_settings": {},
        "settings": {"type": 0, "playoff_week_start": 9, "playoff_teams": 2},
    }  # fmt: skip


@pytest.fixture
def sleeper(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    r = fake_sleeper.responses
    r["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": WEEK}
    rosters = [
        {"roster_id": t, "owner_id": str(t), "players": PLAYERS[(t - 1) * 2 : t * 2],
         "settings": {}}
        for t in range(1, 5)
    ]  # fmt: skip
    for league_id, season, previous, status in (
        (LEAGUE, 2026, PAST, "in_season"),
        (PAST, 2025, None, "complete"),
    ):
        r[f"/league/{league_id}"] = _league(league_id, season, previous, status)
        r[f"/league/{league_id}/rosters"] = rosters
        r[f"/league/{league_id}/users"] = []
        r[f"/league/{league_id}/drafts"] = []
        for week in range(1, 18):
            played = season < 2026 or week <= WEEK
            r[f"/league/{league_id}/matchups/{week}"] = _matchups(week, season, played)
            r[f"/league/{league_id}/transactions/{week}"] = []
    fake_sleeper.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
        side_effect=lambda _: httpx.Response(200, json=[_row(p) for p in PLAYERS])
    )
    return fake_sleeper


def _tabs(sleeper: FakeSleeperAPI, order: tuple[str, ...]) -> tuple[dict[str, Any], list[str]]:
    sleeper.calls.clear()
    app = create_app(
        Settings(environment="test", api_requests_per_minute=100_000, sleeper_calls_per_minute=840)
    )
    answers: dict[str, Any] = {}
    with TestClient(app) as api:
        for tab in order:
            response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/{tab}")
            body = response.json()
            body.pop("readAt", None)
            answers[tab] = (response.status_code, body)
    return answers, list(sleeper.calls)


def _weeks_read(calls: list[str]) -> list[str]:
    return [c for c in calls if "/matchups/" in c or "/transactions/" in c]


@pytest.mark.parametrize("order", [TABS, tuple(reversed(TABS))])
def test_every_tab_answers_the_same_with_shared_weeks(
    sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch, order: tuple[str, ...]
) -> None:
    shared, calls = _tabs(sleeper, order)
    monkeypatch.setattr(weeks, "week_is_over", lambda *_: False)  # as before: keep nothing
    alone, calls_before = _tabs(sleeper, order)
    assert {tab: status for tab, (status, _) in shared.items()} == {
        "transactions": 200, "rivalries": 200, "playoff-odds": 200,
        "draft-report": 409, "power": 200,
    }  # fmt: skip
    assert shared == alone
    assert len(calls) < len(calls_before) - 8
    # The week being played is asked for by every tab that wants it, as before (the report
    # card, power rankings and rivalries grade only weeks that are over, so they skip it).
    live = f"/league/{LEAGUE}/matchups/{WEEK}"
    assert calls.count(live) == calls_before.count(live) >= 1
    if order == TABS:  # the report card reads first: later tabs reuse its weeks
        for week in range(1, WEEK):
            assert calls.count(f"/league/{LEAGUE}/matchups/{week}") == 1


@pytest.mark.parametrize(
    ("status", "state", "week", "over"),
    [
        ("in_season", {"season": "2026", "season_type": "regular", "week": 6}, 5, True),
        ("in_season", {"season": "2026", "season_type": "regular", "week": 6}, 6, False),
        ("in_season", {"season": "2026", "season_type": "regular", "week": 6}, 7, False),
        ("in_season", {"season": "2027", "season_type": "regular", "week": 6}, 5, False),
        ("in_season", {"season": "2026", "season_type": "pre", "week": 6}, 5, False),
        ("in_season", {"season": "2026", "season_type": "regular", "week": None}, 5, False),
        ("in_season", None, 5, False),
        ("complete", None, 17, True),
    ],
)
def test_when_a_week_is_over(
    status: str, state: dict[str, Any] | None, week: int, over: bool
) -> None:
    assert weeks.week_is_over({"season": "2026", "status": status}, state, week) is over


class _Client(SleeperClient):
    def __init__(self) -> None:
        super().__init__(http=httpx.AsyncClient())
        self.asked: list[str] = []
        self.answer: Any = [{"roster_id": 1}]

    async def get_raw(self, path: str) -> Any:
        self.asked.append(path)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def clock() -> list[float]:
    return [0.0]


async def _read(client: _Client, clock: list[float], week: int = 1, *, kind: str = "matchups",
                status: str = "in_season", league_id: str = LEAGUE) -> Any:  # fmt: skip
    return await weeks.read_week(
        client, league_id, kind, week, league={"season": "2026", "status": status},
        state={"season": "2026", "season_type": "regular", "week": 6},
        monotonic=lambda: clock[0],
    )  # fmt: skip


@pytest.mark.parametrize(
    ("kind", "status", "keep"),
    [
        ("matchups", "in_season", weeks.KEEP_SECONDS),
        ("matchups", "complete", weeks.KEEP_FINISHED_SECONDS),
        ("transactions", "complete", weeks.KEEP_SECONDS),
    ],
)
async def test_a_kept_week_is_read_again_when_its_time_is_up(
    clock: list[float], kind: str, status: str, keep: float
) -> None:
    client = _Client()
    await _read(client, clock, kind=kind, status=status)
    clock[0] = keep - 1
    await _read(client, clock, kind=kind, status=status)
    assert len(client.asked) == 1
    clock[0] = keep
    client.answer = [{"roster_id": 2}]
    assert await _read(client, clock, kind=kind, status=status) == [{"roster_id": 2}]
    assert len(client.asked) == 2


async def test_failures_and_odd_payloads_are_not_kept(clock: list[float]) -> None:
    client = _Client()
    client.answer = PlatformUnavailableError("down")
    with pytest.raises(PlatformUnavailableError):
        await _read(client, clock)
    client.answer = {"not": "a list"}
    assert await _read(client, clock) == {"not": "a list"}
    client.answer = [1]
    assert await _read(client, clock) == [1]
    assert len(client.asked) == 3


async def test_the_oldest_weeks_go_first_and_clients_do_not_share(
    clock: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, other = _Client(), _Client()
    await _read(client, clock, 1)
    one = weeks._KEPT[client].bytes
    monkeypatch.setattr(weeks, "MAX_KEPT_BYTES", one * 2)  # room for two
    for week in (2, 3):
        await _read(client, clock, week)
    await _read(client, clock, 3)
    await _read(client, clock, 2)
    assert len(client.asked) == 3
    await _read(client, clock, 1)
    assert len(client.asked) == 4
    assert weeks._KEPT[client].bytes <= one * 2
    await _read(other, clock, 3)
    assert len(other.asked) == 1


async def test_many_leagues_seasons_stay_kept(clock: list[float]) -> None:
    """A Sunday: a season page reads some 30 weeks of a league, and the next page of the
    same visit must still find them after many other people's."""
    client = _Client()
    client.answer = _matchups(1, 2026, True)
    for league in range(150):
        for week in range(1, WEEK):
            await _read(client, clock, week, league_id=str(league))
    asked = len(client.asked)
    for week in range(1, WEEK):
        await _read(client, clock, week, league_id="0")
    assert len(client.asked) == asked


async def test_a_reader_cannot_change_what_the_next_one_gets(clock: list[float]) -> None:
    client = _Client()
    client.answer = [{"roster_id": 1, "players": ["a"], "points": 1.5}]
    await _read(client, clock)
    (await _read(client, clock))[0]["players"].append("b")
    assert await _read(client, clock) == [{"roster_id": 1, "players": ["a"], "points": 1.5}]


async def test_weeks_that_ran_out_are_dropped_from_memory(clock: list[float]) -> None:
    client = _Client()
    await _read(client, clock, kind="transactions")
    clock[0] = weeks.KEEP_SECONDS + 1
    await _read(client, clock, 2)
    assert list(weeks._KEPT[client].weeks) == [f"/league/{LEAGUE}/matchups/2"]


async def test_a_seasons_weeks_are_asked_a_few_at_a_time_and_come_back_in_order() -> None:
    under_way: list[int] = []
    most = 0

    async def read(week: int) -> int:
        nonlocal most
        under_way.append(week)
        most = max(most, len(under_way))
        await asyncio.sleep(0.02 if week % 2 else 0.01)
        under_way.remove(week)
        return week

    assert await weeks.in_week_order(_Client(), (read(w) for w in range(1, 18))) == list(
        range(1, 18)
    )
    assert most == weeks.WEEK_READS_AT_ONCE


async def test_with_calls_queued_the_weeks_are_asked_one_at_a_time() -> None:
    client = _Client()
    queued = [3]
    client.waiting = lambda: queued[0]  # type: ignore[method-assign]
    under_way = 0
    at_once: list[int] = []

    async def read(week: int) -> int:
        nonlocal under_way
        under_way += 1
        at_once.append(under_way)
        await asyncio.sleep(0.005)
        under_way -= 1
        if week == 5:
            queued[0] = 0  # the queue has gone
        return week

    got = await weeks.in_week_order(client, (read(w) for w in range(1, 12)))
    assert got == list(range(1, 12))
    assert at_once[:5] == [1, 1, 1, 1, 1]
    assert max(at_once) == weeks.WEEK_READS_AT_ONCE


def test_a_client_says_how_many_calls_are_queued() -> None:
    class Queue:
        async def acquire(self) -> None: ...
        def waiting(self) -> int:
            return 7

    assert SleeperClient(limiter=Queue()).waiting() == 7
    assert SharedSleeperClient(limiter=Queue()).waiting() == 7
    assert SleeperClient().waiting() == 0


async def test_the_first_week_that_fails_ends_the_asking() -> None:
    asked: list[int] = []

    async def read(week: int) -> int:
        asked.append(week)
        await asyncio.sleep(0.01 * week)
        if week in (2, 3):
            raise PlatformUnavailableError(f"week {week}")
        return week

    with pytest.raises(PlatformUnavailableError, match="week 2"):
        await weeks.in_week_order(_Client(), (read(w) for w in range(1, 18)))
    assert len(asked) < 2 * weeks.WEEK_READS_AT_ONCE


@pytest.mark.parametrize("order", [TABS, tuple(reversed(TABS))])
def test_every_tab_answers_the_same_as_when_weeks_were_read_one_at_a_time(
    sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch, order: tuple[str, ...]
) -> None:
    together, calls = _tabs(sleeper, order)
    monkeypatch.setattr(weeks, "WEEK_READS_AT_ONCE", 1)
    one_by_one, calls_before = _tabs(sleeper, order)
    assert together == one_by_one
    assert sorted(calls) == sorted(calls_before)  # no call more, none fewer


# As Sleeper sends it: the commissioner set team 1's score to 0 (an illegal lineup).
SET_WEEK = [
    {"roster_id": 1, "matchup_id": 1, "points": 120.0, "custom_points": 0.0},
    {"roster_id": 2, "matchup_id": 1, "points": 100.0, "custom_points": None},
]


def test_a_set_score_replaces_the_points_and_nothing_else_does() -> None:
    rows: list[Any] = [
        *SET_WEEK,
        {"roster_id": 3, "points": 90.0},
        {"roster_id": 4, "points": 80.0, "custom_points": "7"},
        {"roster_id": 5, "points": 70.0, "custom_points": float("nan")},
        "junk",
    ]
    given = [dict(r) if isinstance(r, dict) else r for r in rows[:4]]
    out = weeks.with_set_scores(rows)
    assert [r["points"] for r in out[:5]] == [0.0, 100.0, 90.0, 80.0, 70.0]
    assert out[5] == "junk"
    assert rows[:4] == given  # the rows as read are left alone


def test_rivalries_and_power_rankings_use_the_score_the_commissioner_set() -> None:
    (game,), _ = games_of_week(2025, 1, SET_WEEK, {1: 1, 2: 2})
    assert game.winner == 2
    assert weeks_from_sleeper({1: SET_WEEK}, [], []).weekly[1] == {1: 0.0, 2: 100.0}


def test_the_playoff_odds_count_the_score_the_commissioner_set(sleeper: FakeSleeperAPI) -> None:
    path = f"/league/{LEAGUE}/matchups/1"
    before, _ = _tabs(sleeper, ("playoff-odds",))
    first, *rest = sleeper.responses[path]
    sleeper.responses[path] = [first | {"custom_points": first["points"] + 1000}, *rest]
    after, _ = _tabs(sleeper, ("playoff-odds",))

    # A thousand more points in one week moves the standings, so the odds move.
    assert after["playoff-odds"][1]["teams"] != before["playoff-odds"][1]["teams"]
