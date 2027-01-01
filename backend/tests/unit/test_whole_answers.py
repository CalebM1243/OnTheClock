"""Sleeper answering with something missing (issue #1664): the pages say they can't read it,
nothing worked out from it reaches a phone, and whole answers are never taken for broken."""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock import main as server
from ontheclock.adapters.errors import NotFoundError, PlatformUnavailableError
from ontheclock.adapters.ratelimit import Limiter
from ontheclock.adapters.sleeper import whole
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.projections import SEASON_POSITIONS
from ontheclock.adapters.sleeper.whole import NotWholeError, SeasonSleeperClient, check
from ontheclock.alerts_push.decide import _Week
from ontheclock.alerts_push.loop import Read, SleeperReader, SleeperWaiverReader
from ontheclock.alerts_push.names import A_PLAYER
from ontheclock.alerts_push.store import League
from ontheclock.api.waivers import NO_INJURIES, get_waivers_of
from ontheclock.config import Settings
from ontheclock.lineups.sleeper import LineupService
from ontheclock.waivers import service as service_module
from ontheclock.waivers.matchup import Game, GameLines, LinesError, Slate, WeekLines
from ontheclock.waivers.service import WaiverService
from tests.sleeper_live import fake_leagues as twin
from tests.unit.test_alerts_loop import SUNDAY, fine, week

ME = twin.user_id(1)
KEY = "made-up-access-key"
PAGES = ("lineup", "waivers")
CANT_READ = "Unexpected data from Sleeper"
NOT_ANSWERING = "Sleeper is unavailable"
DOWN = 503
PROJECTIONS = r"/projections/nfl/\d{4}(/\d+)?"
Break = Callable[[Any], Any]


def without(*fields: str) -> Break:
    """The answer with ``fields`` renamed wherever they are."""

    def change(value: Any) -> Any:
        if isinstance(value, dict):
            return {f"x_{k}" if k in fields else k: change(v) for k, v in value.items()}
        return [change(v) for v in value] if isinstance(value, list) else value

    return change


class Sleeper:
    """The made-up Sleeper with as many players as the real one has, and what is broken."""

    def __init__(self) -> None:
        self.broken: dict[str, Break | int] = {}
        self.calls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v1")
        self.calls.append(path)
        answer = twin.handle(request).json()
        if re.fullmatch(PROJECTIONS, path):
            answer = [*answer, *extra(answer[0])]
        for pattern, how in self.broken.items():
            if re.fullmatch(pattern, path):
                if isinstance(how, int):
                    return httpx.Response(how, json=None)
                answer = how(answer)
        return httpx.Response(200, content=json.dumps(answer))


def extra(like: dict[str, Any]) -> list[dict[str, Any]]:
    """300 players nobody would want, 30 of them hurt."""
    return [
        like
        | {
            "player_id": f"9{n:05}",
            "stats": {"pts_std": 0.1, "pts_ppr": 0.1},
            "player": like["player"]
            | {"first_name": "Spare", "last_name": str(n), "position": "WR"}
            | {"fantasy_positions": ["WR"], "injury_status": "Out" if n < 30 else None},
        }
        for n in range(300)
    ]


@pytest.fixture(autouse=True)
def real_limits(few_players_are_enough: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(whole, "MIN_PROJECTED", 200)
    monkeypatch.setattr(whole, "MIN_INJURED", 20)
    monkeypatch.setattr(whole, "season_on", lambda _: int(twin.SEASON))


@pytest.fixture
def sleeper() -> Sleeper:
    return Sleeper()


@pytest.fixture
def world(sleeper: Sleeper, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """The whole server, reading the made-up Sleeper in week 12 and nothing else."""

    def client(
        settings: Settings, limit: Limiter, kind: type[SleeperClient] = SleeperClient
    ) -> SleeperClient:
        del settings, limit
        return kind(http=_http(sleeper), backoff_seconds=0)

    async def no_schedule(_self: GameLines) -> Any:
        raise LinesError("no downloads here")

    monkeypatch.setattr(twin, "WEEK", 12)
    monkeypatch.setattr(server, "_sleeper_client", client)
    monkeypatch.setattr(GameLines, "_fetch", no_schedule)
    settings = Settings(
        environment="test", api_token=SecretStr(KEY), api_requests_per_minute=100_000,
        advice_projections="sleeper", prediction_workers=1,
        espn_projection_average=False, sleeper_projection_average=False,
    )  # fmt: skip
    with TestClient(server.create_app(settings)) as api:
        yield api


def _http(sleeper: Sleeper) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(sleeper))


def _page(world: TestClient, page: str) -> tuple[int, Any]:
    path = f"/api/v1/sleeper/leagues/{twin.LEAGUES[0]}/{page}?user={ME}"
    answer = world.get(path, headers={"Authorization": f"Bearer {KEY}"})
    return answer.status_code, answer.json()


BREAKAGES: dict[str, tuple[dict[str, Break | int], int, str]] = {
    "players missing in the rosters": (
        {r"/league/\d+/rosters": without("players")}, 502, CANT_READ),
    "every roster empty in a league that plays": (
        {r"/league/\d+/rosters": lambda teams: [t | {"players": None} for t in teams]},
        502, CANT_READ),
    "no teams in a league that plays": ({r"/league/\d+/rosters": lambda _: []}, 502, CANT_READ),
    "stats missing in the projections": ({PROJECTIONS: without("stats")}, 502, CANT_READ),
    "no projections": ({PROJECTIONS: lambda _: []}, 502, CANT_READ),
    "week missing in the state": ({"/state/nfl": without("week")}, 502, CANT_READ),
    "season missing in the state": ({"/state/nfl": without("season")}, 502, CANT_READ),
    "season type missing in the state": ({"/state/nfl": without("season_type")}, 502, CANT_READ),
    "every projection at 0": (
        {PROJECTIONS: lambda rows: [r | {"stats": dict.fromkeys(r["stats"], 0)} for r in rows]},
        502, CANT_READ),
    "NFL teams missing": ({PROJECTIONS: without("team")}, 502, CANT_READ),
    "positions missing": ({PROJECTIONS: without("position")}, 502, CANT_READ),
    "names missing": ({PROJECTIONS: without("last_name")}, 502, CANT_READ),
    "owners missing in the rosters": (
        {r"/league/\d+/rosters": without("owner_id")}, 502, CANT_READ),
    "every roster cut to 4 players": (
        {r"/league/\d+/rosters": lambda teams: [
            t | {"players": t["players"][:4]} for t in teams]},
        502, CANT_READ),
    "season missing in the league": ({r"/league/\d+": without("season")}, 502, CANT_READ),
    "state not found": ({"/state/nfl": 404}, 503, NOT_ANSWERING),
    "state null": ({"/state/nfl": lambda _: None}, 503, NOT_ANSWERING),
    "projections not found": ({PROJECTIONS: 404}, 503, NOT_ANSWERING),
    "Sleeper down": ({r"/.*": DOWN}, 503, NOT_ANSWERING),
}  # fmt: skip


@pytest.mark.parametrize("name", BREAKAGES)
@pytest.mark.parametrize("page", [*PAGES, "trade-league"])
def test_a_page_says_it_cant_read_sleeper(
    page: str, name: str, world: TestClient, sleeper: Sleeper
) -> None:
    sleeper.broken, status, words = BREAKAGES[name]
    assert _page(world, page) == (status, {"detail": words})


@pytest.mark.parametrize(
    "broken",
    [
        {r"/league/\d+/rosters": without("starters")},
        {r"/league/\d+/matchups/\d+": without("starters")},
        {PROJECTIONS: without("pts_ppr")},
        {r"/(stats|scores)/nfl/.*": 404},
    ],
    ids=["starters in the rosters", "starters in the matchups", "pts_ppr", "stats and scores"],
)
def test_what_the_pages_can_do_without_doesnt_stop_them(
    broken: dict[str, Break | int], world: TestClient, sleeper: Sleeper
) -> None:
    sleeper.broken = broken
    assert [_page(world, page)[0] for page in PAGES] == [200, 200]


def _read(sleeper: Sleeper, monkeypatch: pytest.MonkeyPatch) -> tuple[Read, Any]:
    """What the alerts read of the league's lineup and waivers."""
    monkeypatch.setattr(twin, "WEEK", 12)
    slate = Slate(int(twin.SEASON), 12, {})

    async def go() -> tuple[Read, Any]:
        client = SeasonSleeperClient(http=_http(sleeper), backoff_seconds=0)
        service = WaiverService(client)
        league = League("sleeper", twin.LEAGUES[0], ME)
        lines = GameLines()
        lineup = await SleeperReader(service, LineupService(service))(1, league, slate)
        return lineup, await SleeperWaiverReader(service, lines)(1, league, slate)

    return asyncio.run(go())


@pytest.fixture
def no_schedule(monkeypatch: pytest.MonkeyPatch) -> None:
    async def week(_self: GameLines, _season: int, _week: int) -> WeekLines:
        return WeekLines({"KC": Game(None, None, True, datetime.now(UTC) + timedelta(days=1))},
                         datetime.now(UTC))  # fmt: skip

    monkeypatch.setattr(GameLines, "week", week)


@pytest.mark.usefixtures("no_schedule")
@pytest.mark.parametrize("name", BREAKAGES)
def test_alerts_count_it_as_not_read(
    name: str, sleeper: Sleeper, monkeypatch: pytest.MonkeyPatch
) -> None:
    """So the last check before a kickoff says "Couldn't check your Sleeper lineup"
    (tests/unit/test_alerts_loop.py), and nothing else goes out."""
    sleeper.broken = BREAKAGES[name][0]
    lineup, waivers = _read(sleeper, monkeypatch)
    assert lineup == Read(failed=True)
    assert waivers.failed
    assert waivers.advice is None


MATCHUPS = r"/league/\d+/matchups/\d+"
LINEUPS: dict[str, dict[str, Break | int]] = {
    "every lineup empty": {MATCHUPS: lambda teams: [t | {"starters": []} for t in teams]},
    "every spot marked empty": {
        MATCHUPS: lambda teams: [t | {"starters": ["0"] * 8} for t in teams]
    },
    "every lineup cut to 2 players": {
        MATCHUPS: lambda teams: [t | {"starters": t["starters"][:2]} for t in teams]
    },
    "no lineups anywhere": {r"/league/\d+/(rosters|matchups/\d+)": without("starters")},
    "no answer about the matchups": {MATCHUPS: lambda _: None},
}


@pytest.mark.usefixtures("no_schedule")
@pytest.mark.parametrize("name", LINEUPS)
def test_a_league_without_lineups_is_not_one_with_empty_spots(
    name: str, sleeper: Sleeper, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No "Your QB spot is empty" for a spot that isn't, and no silence either."""
    sleeper.broken = LINEUPS[name]
    assert _read(sleeper, monkeypatch)[0] == Read(failed=True)


@pytest.mark.usefixtures("no_schedule")
def test_one_empty_lineup_is_one_persons_doing(
    sleeper: Sleeper, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleeper.broken = {
        MATCHUPS: lambda teams: [
            t | {"starters": ["0"] * 8} if t["roster_id"] == 1 else t for t in teams
        ]
    }
    week = _read(sleeper, monkeypatch)[0].week
    assert week is not None
    assert set(week.mine.starters or ()) == {"0"}


@pytest.mark.parametrize("none", [None, []])
def test_a_team_that_starts_players_has_some(none: list[str] | None) -> None:
    """One roster alone that came back empty. A team that really has nobody starts nobody."""
    team = {"owner_id": "5", "players": ["7", "8"], "starters": ["7", "0"]}
    path = "/league/1/rosters"
    check(path, [team, team | {"players": none, "starters": ["0", "0"]}], TODAY)
    check(path, [team, team | {"players": none, "starters": None}], TODAY)
    with pytest.raises(NotWholeError):
        check(path, [team, team | {"players": none}], TODAY)


def test_nobody_sets_a_lineup_in_a_best_ball_league() -> None:
    teams = [{"players": ["1"], "starters": []}]
    whole.check_lineups({"settings": {"best_ball": 1}}, teams, [], 9)
    with pytest.raises(NotWholeError):
        whole.check_lineups({"settings": {}}, teams, [], 9)


@pytest.mark.usefixtures("no_schedule")
def test_whole_answers_are_read(sleeper: Sleeper, monkeypatch: pytest.MonkeyPatch) -> None:
    lineup, waivers = _read(sleeper, monkeypatch)
    assert lineup.week is not None
    assert waivers.advice is not None


@pytest.mark.usefixtures("no_schedule")
def test_without_injury_news_pages_say_so_and_alerts_are_held(
    world: TestClient, sleeper: Sleeper, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole_answers = [_page(world, page)[1] for page in PAGES]
    assert NO_INJURIES not in whole_answers[0]["notes"]
    assert "notes" not in whole_answers[1]
    sleeper.broken = {PROJECTIONS: without("injury_status")}
    lineup, waivers = _read(sleeper, monkeypatch)
    assert lineup == Read(failed=True)
    assert waivers.failed


def test_without_injury_news_the_pages_stay_up(world: TestClient, sleeper: Sleeper) -> None:
    sleeper.broken = {PROJECTIONS: without("injury_status")}
    (first, lineup), (second, waivers) = (_page(world, page) for page in PAGES)
    assert (first, second) == (200, 200)
    assert lineup["notes"][0] == NO_INJURIES
    assert waivers["notes"] == [NO_INJURIES]
    status, trades = _page(world, "trade-league")
    assert status == 200
    assert trades["notes"] == [
        "Injury news isn't available right now. Check the players before you trade."
    ]


def test_pages_say_how_old_the_numbers_are_that_stand_in(
    world: TestClient, sleeper: Sleeper
) -> None:
    service = get_waivers_of(cast(FastAPI, world.app))
    whole_answers = [_page(world, page)[1] for page in PAGES]
    sleeper.broken = {PROJECTIONS: without("stats")}
    for age, said in ((95, "1 hour old"), (3 * 60, "3 hours old"), (31, "31 minutes old")):
        read = time.monotonic() - age * 60 - 5
        service._kept = {k: replace(kept, at=read) for k, kept in service._kept.items()}
        service._not_whole.clear()
        for page, whole_answer in zip(PAGES, whole_answers, strict=True):
            status, answer = _page(world, page)
            assert status == 200
            assert said in answer["notes"][0], page
            assert "Check your players for injuries" in answer["notes"][0]
            assert answer["notes"][1:] == whole_answer.get("notes", [])


# ------------------------------------------------------------- numbers read before it broke


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_numbers_of_the_same_week_stand_in_for_a_day(
    sleeper: Sleeper, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(twin, "WEEK", 12)
    clock, start = Clock(), datetime(2026, 11, 25, tzinfo=UTC)
    hour = 3600.0

    async def go() -> None:
        service = WaiverService(
            SeasonSleeperClient(http=_http(sleeper), backoff_seconds=0),
            monotonic=clock,
            clock=lambda: start + timedelta(seconds=clock.now),
        )
        rows, read_at = await service.week_rows(twin.SEASON, 12, max_age=300)
        assert read_at == start
        sleeper.broken = {PROJECTIONS: without("stats")}
        clock.now = 23 * hour
        again, read_at = await service.week_rows(twin.SEASON, 12, max_age=300)
        assert (again, read_at) == (rows, start)  # with its age
        with pytest.raises(NotWholeError):
            await service.week_rows(twin.SEASON, 13, max_age=300)
        # A page after another doesn't fetch the megabytes again for a minute.
        asked = len(sleeper.calls)
        await service.week_rows(twin.SEASON, 12, max_age=300)
        with pytest.raises(NotWholeError):
            await service.week_rows(twin.SEASON, 13, max_age=300)
        assert len(sleeper.calls) == asked
        clock.now = 25 * hour
        with pytest.raises(NotWholeError):
            await service.week_rows(twin.SEASON, 12, max_age=300)
        sleeper.broken = {}
        clock.now += service_module.NOT_WHOLE_RETRY_SECONDS
        _, read_at = await service.week_rows(twin.SEASON, 12, max_age=300)
        assert read_at == start + timedelta(seconds=clock.now)

    asyncio.run(go())


# ------------------------------------------------------------------------- what is whole

TODAY = date(2026, 12, 25)
ALL = "&".join(f"position[]={p}" for p in SEASON_POSITIONS)


@pytest.mark.parametrize(
    ("path", "answer"),
    [
        # As Sleeper sends it now, before the season, and after it.
        ("/state/nfl", {"season": "2026", "season_type": "regular", "week": 16}),
        ("/state/nfl", {"season": "2027", "season_type": "pre", "week": 0}),
        ("/state/nfl", {"season": "2026", "season_type": "off"}),
        # A league before its draft, and one with a team nobody runs.
        ("/league/1/rosters", [{"roster_id": 1, "players": None}, {"roster_id": 2, "players": []}]),
        ("/league/1/rosters", [{"roster_id": 1, "players": ["4"]}, {"roster_id": 2}]),
        ("/league/1/rosters", [{"roster_id": 1, "starters": ["0", "0"]}, {"roster_id": 2}]),
        ("/league/1/rosters", []),
        # Another season's list is thin for good reasons: 2027's had no points in December 2026.
        (f"/projections/nfl/{int(twin.SEASON) + 1}?season_type=regular&{ALL}", [{"stats": {}}]),
        # A read of one position.
        (f"/projections/nfl/{twin.SEASON}/3?position[]=K", [{"stats": {"pts_std": 7}}]),
    ],
)
def test_whole_as_it_is(path: str, answer: Any) -> None:
    check(path, answer, TODAY)


@pytest.mark.parametrize(("with_points", "is_whole"), [(382, True), (200, True), (199, False)])
@pytest.mark.parametrize("name", whole.POINTS)
def test_a_week_with_as_many_players_as_the_thinnest_real_one(
    name: str, with_points: int, is_whole: bool
) -> None:
    """3,302 rows and 382 with points: week 10 of 2025, six teams on a bye."""
    player = {"last_name": "Spare", "position": "WR"}
    rows = [
        {"stats": {name: 1.0} if n < with_points else {}, "team": "KC", "player": player}
        for n in range(3302)
    ]
    path = f"/projections/nfl/{twin.SEASON}/10?season_type=regular&{ALL}"
    if is_whole:
        check(path, rows, TODAY)
    else:
        with pytest.raises(NotWholeError):
            check(path, rows, TODAY)


@pytest.mark.parametrize("status", ["pre_draft", "drafting", "complete"])
def test_a_league_that_isnt_playing_may_have_no_players(status: str) -> None:
    whole.check_drafted({"status": status}, [{"players": None}])


def test_one_team_with_players_is_enough() -> None:
    whole.check_drafted({"status": "in_season"}, [{"players": []}, {"players": ["4"]}])


def test_a_league_that_isnt_there_is_still_not_found(sleeper: Sleeper) -> None:
    del sleeper

    async def go(path: str) -> None:
        answer = httpx.MockTransport(lambda _: httpx.Response(404))
        client = SeasonSleeperClient(http=httpx.AsyncClient(transport=answer), backoff_seconds=0)
        await client.get_raw(path)

    with pytest.raises(PlatformUnavailableError):
        asyncio.run(go("/state/nfl"))
    with pytest.raises(NotFoundError):
        asyncio.run(go("/league/1"))


def test_a_player_nobody_knows_is_not_called_by_his_number() -> None:
    look = _Week(week(fine(), ["6797"]), {"BUF": SUNDAY}, None, None)
    assert look.name("6797") == A_PLAYER
