"""A Sleeper league that has drafted gets week 1's lineup, pickups and trades in the days
before Sleeper's calendar says ``regular`` (issue #1040). Driven by a moved clock; nothing
is read from the real Sleeper."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.alerts_push.loop import EveningLook, SleeperWaiverReader, WaiverRead
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.api import waivers as waivers_api
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sealing import DataKey
from ontheclock.waivers.matchup import EASTERN, Game, Slate, WeekLines
from ontheclock.waivers.service import (
    EARLY_DAYS,
    SEASON_IS_OVER,
    first_game_words,
    not_in_season,
    opener_near,
    week_to_advise,
)
from tests.conftest import FakeSleeperAPI
from tests.unit.test_alerts_evening import CLAIM, Evening
from tests.unit.test_alerts_loop import at, device
from tests.unit.test_trades_api import LEAGUE, PROJECTED, ROUTE, _row, league

__all__ = ["league"]  # the Sleeper fixture, used by name

BEFORE = "lineup advice is for the regular season"
OPENER = datetime(2027, 9, 9, 20, 20, tzinfo=EASTERN)
DATED = "Your season starts with week 1. The first game is Thursday, September 9."
PRE = {"season": "2027", "season_type": "pre", "week": 0, "season_start_date": "2027-09-09"}
DRAFTED = {"season": "2027", "status": "in_season"}


def _early(
    days: float, *, state: dict[str, Any] | None = None, league: dict[str, Any] | None = None
) -> tuple[int | None, str | None]:
    return week_to_advise(
        state or PRE,
        "2027",
        0,
        BEFORE,
        league=DRAFTED if league is None else league,
        first_game=OPENER,
        now=OPENER - timedelta(days=days),
    )


# ------------------------------------------------------------------ the shared week


@pytest.mark.parametrize("days", [0.5, 12, EARLY_DAYS])
def test_a_drafted_league_in_pre_gets_week_one_when_the_opener_is_near(days: float) -> None:
    assert _early(days) == (1, None)


@pytest.mark.parametrize("days", [EARLY_DAYS + 0.01, 30, 90])
def test_further_from_the_opener_it_gets_the_sentence_with_the_day(days: float) -> None:
    assert _early(days) == (None, DATED)


def test_after_the_opener_has_started_pre_is_not_week_one() -> None:
    assert _early(-1) == (None, DATED)


@pytest.mark.parametrize("status", ["pre_draft", "drafting", "complete", None])
def test_a_league_that_has_not_drafted_is_told_what_it_was_told(status: str | None) -> None:
    league: dict[str, Any] = {"season": "2027"}
    if status is not None:
        league["status"] = status
    assert _early(12, league=league) == (None, BEFORE)


def test_no_league_given_is_as_before() -> None:
    assert week_to_advise(PRE, "2027", 0, BEFORE, first_game=OPENER, now=OPENER) == (None, BEFORE)
    assert not_in_season(PRE, "2027", 0, BEFORE) == BEFORE


def test_without_a_first_game_the_page_keeps_its_own_words() -> None:
    got = week_to_advise(PRE, "2027", 0, BEFORE, league=DRAFTED, now=OPENER)
    assert got == (None, BEFORE)


def test_a_date_alone_names_the_day_and_is_enough_for_week_one() -> None:
    day = date(2027, 9, 9)
    near = week_to_advise(
        PRE, "2027", 0, BEFORE, league=DRAFTED, first_game=day, now=OPENER - timedelta(days=10)
    )
    far = week_to_advise(
        PRE, "2027", 0, BEFORE, league=DRAFTED, first_game=day, now=OPENER - timedelta(days=40)
    )
    assert near == (1, None)
    assert far == (None, DATED)


def test_the_sentence_is_worded_for_any_day() -> None:
    assert first_game_words(date(2028, 9, 7)) == (
        "Your season starts with week 1. The first game is Thursday, September 7."
    )


@pytest.mark.parametrize(
    ("state", "season", "said"),
    [
        ({**PRE, "season": "2028"}, "2027", SEASON_IS_OVER),  # a finished league of last season
        ({**PRE, "season": "2027", "season_type": "post"}, "2027", SEASON_IS_OVER),
        ({**PRE, "season": "2027", "season_type": "off"}, "2027", BEFORE),
        ({**PRE, "season": "2026"}, "2027", BEFORE),  # Sleeper's calendar has not turned yet
    ],
)
def test_a_finished_or_other_season_stays_as_before(
    state: dict[str, Any], season: str, said: str
) -> None:
    got = week_to_advise(
        state, season, 0, BEFORE, league={"season": season, "status": "in_season"},
        first_game=OPENER, now=OPENER - timedelta(days=5),
    )  # fmt: skip
    assert got == (None, said)


@pytest.mark.parametrize("week", [1, 2, 9, 18])
def test_from_the_regular_season_on_every_answer_is_the_states_own_week(week: int) -> None:
    state = {"season": "2027", "season_type": "regular", "week": week}
    now = OPENER + timedelta(days=week * 7)
    assert week_to_advise(
        state, "2027", week, BEFORE, league=DRAFTED, first_game=OPENER, now=now
    ) == (
        week,
        None,
    )
    assert week_to_advise(state, "2027", week, BEFORE) == (week, None)
    assert week_to_advise(state, "2026", week, BEFORE) == (None, SEASON_IS_OVER)


def test_a_week_the_state_does_not_hold_stays_before_the_season() -> None:
    state = {"season": "2027", "season_type": "regular", "week": None}
    assert week_to_advise(state, "2027", None, BEFORE, league=DRAFTED)[1] == BEFORE
    assert week_to_advise(state, "2027", 19, BEFORE)[1] == "this league is not playing this season"


@pytest.mark.parametrize(
    ("said", "days", "near"),
    [
        ("2027-09-09", 10, True),
        ("2027-09-09", 30, False),
        ("2027-09-09", -1, False),
        ("not a date", 10, False),
        (None, 10, False),
    ],
)
def test_the_opener_is_near_by_the_states_start_date(
    said: str | None, days: int, near: bool
) -> None:
    state = {**PRE, "season_start_date": said}
    assert (
        opener_near(state, datetime(2027, 9, 9, 12, tzinfo=EASTERN) - timedelta(days=days)) is near
    )
    assert opener_near({**state, "season_type": "regular"}, OPENER - timedelta(days=days)) is False


# ------------------------------------------------------------------ the pages


class Opener:
    """The schedule: week 1's first kickoff (``None``: no schedule)."""

    def __init__(self, kickoff: datetime | None) -> None:
        self.kickoff = kickoff
        self.asked: list[tuple[int, int]] = []

    def now(self) -> datetime:
        return datetime(2027, 8, 29, tzinfo=UTC)

    async def week(self, season: int, week: int) -> WeekLines | None:
        self.asked.append((season, week))
        if self.kickoff is None or week != 1:
            return None
        return WeekLines({"KC": Game(None, None, True, self.kickoff)}, self.now())

    async def byes(self, season: int) -> None:
        return None

    async def settled_clubs(self, season: int) -> None:
        return None

    async def upcoming(self) -> None:
        return None


def _drafted(fake: FakeSleeperAPI, state: dict[str, Any] | None = None, **more: Any) -> None:
    body = fake.responses[f"/league/{LEAGUE}"]
    fake.responses[f"/league/{LEAGUE}"] = {**body, "season": "2027", "status": "in_season", **more}
    fake.responses["/state/nfl"] = state or PRE


def _api(now: datetime, kickoff: datetime | None = OPENER) -> tuple[TestClient, Opener]:
    api = TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))
    api.__enter__()
    lines = Opener(kickoff)
    app: Any = api.app
    app.state.game_lines = lines
    service = waivers_api.get_waivers_of(app)
    service._clock = lambda: now
    return api, lines


@pytest.fixture
def make_api() -> Iterator[Callable[..., tuple[TestClient, Opener]]]:
    opened: list[TestClient] = []

    def make(now: datetime, kickoff: datetime | None = OPENER) -> tuple[TestClient, Opener]:
        api, lines = _api(now, kickoff)
        opened.append(api)
        return api, lines

    yield make
    for api in opened:
        api.__exit__(None, None, None)


PAGES = [("lineup", "lineup"), ("trade-league", "trades"), ("waivers", "waivers")]


@pytest.mark.parametrize(("tab", "_"), PAGES)
def test_twelve_days_before_the_opener_every_page_has_week_one(
    league: FakeSleeperAPI, make_api: Callable[..., Any], tab: str, _: str
) -> None:
    _drafted(league)
    league.responses[f"/league/{LEAGUE}/matchups/1"] = []
    api, _lines = make_api(OPENER - timedelta(days=12))
    answer = api.get(f"{ROUTE}/{tab}", params={"user": "me_user"})
    assert answer.status_code == 200, answer.text
    assert answer.json()["week"] == 1


@pytest.mark.parametrize(("tab", "_"), PAGES)
def test_thirty_days_before_it_says_so_with_the_day(
    league: FakeSleeperAPI, make_api: Callable[..., Any], tab: str, _: str
) -> None:
    _drafted(league)
    api, _lines = make_api(OPENER - timedelta(days=30))
    answer = api.get(f"{ROUTE}/{tab}", params={"user": "me_user"})
    assert (answer.status_code, answer.json()["detail"]) == (409, DATED)


def test_the_day_comes_from_the_state_when_the_schedule_has_none(
    league: FakeSleeperAPI, make_api: Callable[..., Any]
) -> None:
    _drafted(league)
    api, lines = make_api(OPENER - timedelta(days=40), kickoff=None)
    answer = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert (answer.status_code, answer.json()["detail"]) == (409, DATED)
    assert (2027, 1) in lines.asked


def test_with_no_day_anywhere_the_sentence_stays_as_it_is(
    league: FakeSleeperAPI, make_api: Callable[..., Any]
) -> None:
    _drafted(league, {k: v for k, v in PRE.items() if k != "season_start_date"})
    api, _lines = make_api(OPENER - timedelta(days=12), kickoff=None)
    answer = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert (answer.status_code, answer.json()["detail"]) == (409, BEFORE)


def test_an_undrafted_league_is_told_what_it_was_told(
    league: FakeSleeperAPI, make_api: Callable[..., Any]
) -> None:
    _drafted(league, status="pre_draft")
    api, _lines = make_api(OPENER - timedelta(days=12))
    answer = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert (answer.status_code, answer.json()["detail"]) == (409, BEFORE)


def test_a_finished_league_of_last_season_stays_finished(
    league: FakeSleeperAPI, make_api: Callable[..., Any]
) -> None:
    _drafted(league, {**PRE, "season": "2028"})
    api, _lines = make_api(OPENER - timedelta(days=12))
    answer = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert (answer.status_code, answer.json()["detail"]) == (409, SEASON_IS_OVER)


def _projections(league: FakeSleeperAPI, rows: list[dict[str, Any]]) -> None:
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        league.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=rows)
        )


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [_row("fa", "RB", 4), _row("fw", "WR", 3)],  # nobody who is rostered
        [
            _row(p, pos, 0.0)
            for p, pos in [
                ("q1", "QB"),
                ("r1", "RB"),
                ("w1", "WR"),
                ("q2", "QB"),
                ("r2", "RB"),
                ("w2", "WR"),
            ]
        ],
        [
            _row("q1", "QB", 20),
            _row("r1", "RB", 0),
            _row("w1", "WR", 0),
            _row("q2", "QB", 0),
            _row("r2", "RB", 0),
            _row("w2", "WR", 0),
        ],
    ],
)
def test_without_usable_numbers_it_says_the_sentence_with_the_day_and_moves_nothing(
    league: FakeSleeperAPI, make_api: Callable[..., Any], rows: list[dict[str, Any]]
) -> None:
    _drafted(league)
    _projections(league, rows)
    api, _lines = make_api(OPENER - timedelta(days=12))
    for tab, _ in PAGES:
        answer = api.get(f"{ROUTE}/{tab}", params={"user": "me_user"})
        assert (answer.status_code, answer.json()["detail"]) == (409, DATED), tab


def test_exactly_half_with_points_is_enough(
    league: FakeSleeperAPI, make_api: Callable[..., Any]
) -> None:
    _drafted(league)
    league.responses[f"/league/{LEAGUE}/matchups/1"] = []
    rows = [_row("q1", "QB", 20), _row("r1", "RB", 14), _row("w1", "WR", 12),
            _row("q2", "QB", 0), _row("r2", "RB", 0), _row("w2", "WR", 0)]  # fmt: skip
    _projections(league, rows)
    api, _lines = make_api(OPENER - timedelta(days=12))
    assert api.get(f"{ROUTE}/lineup", params={"user": "me_user"}).status_code == 200


def test_a_week_that_cannot_be_read_is_not_advised(
    league: FakeSleeperAPI, make_api: Callable[..., Any]
) -> None:
    _drafted(league)
    league.router.get(url__startswith=f"{DEFAULT_WEEKLY_PROJECTIONS_URL}/projections/").mock(
        return_value=httpx.Response(500)
    )
    api, _lines = make_api(OPENER - timedelta(days=12))
    answer = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert (answer.status_code, answer.json()["detail"]) == (409, DATED)


def test_nothing_is_read_for_a_league_that_will_not_be_advised(
    league: FakeSleeperAPI, make_api: Callable[..., Any]
) -> None:
    _drafted(league)
    api, _lines = make_api(OPENER - timedelta(days=30))
    api.get(f"{ROUTE}/waivers", params={"user": "me_user"})
    assert not any("projections" in str(c.request.url) for c in league.router.calls)


def test_from_regular_week_one_the_answer_is_as_today(
    league: FakeSleeperAPI, make_api: Callable[..., Any]
) -> None:
    _drafted(league, {"season": "2027", "season_type": "regular", "week": 1})
    league.responses[f"/league/{LEAGUE}/matchups/1"] = []
    api, _lines = make_api(OPENER + timedelta(days=1))
    answer = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert answer.status_code == 200
    assert answer.json()["week"] == 1


def test_the_early_week_reads_no_weekly_stats_so_no_preseason_game_counts(
    league: FakeSleeperAPI, make_api: Callable[..., Any]
) -> None:
    _drafted(league)
    league.responses[f"/league/{LEAGUE}/matchups/1"] = []
    api, _lines = make_api(OPENER - timedelta(days=12))
    assert api.get(f"{ROUTE}/waivers", params={"user": "me_user"}).status_code == 200
    assert not any("/stats/" in str(c.request.url) for c in league.router.calls)


async def _await(pending: Any) -> Any:
    return await pending


@pytest.mark.parametrize(("days", "expected"), [(10, (2027, 1)), (40, None)])
def test_the_schedule_fallback_calls_the_days_before_the_opener_week_one(
    league: FakeSleeperAPI, days: int, expected: tuple[int, int] | None
) -> None:
    start = (datetime.now(EASTERN) + timedelta(days=days)).date().isoformat()
    league.responses["/state/nfl"] = {**PRE, "season_start_date": start}
    api = TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))
    with api:
        app: Any = api.app
        current = waivers_api.game_lines_of(app)._current
        assert current is not None
        got: Any = asyncio.run(_await(current()))
    assert got == expected


# ------------------------------------------------------------------ the alert


class Planned:
    """A waiver service that has week ``week``'s advice for the league."""

    def __init__(self, week: int) -> None:
        self.week = week

    def injuries_known(self, season: str, week: int) -> bool:
        return True

    async def advice_and_roster_size(self, *args: Any, **kwargs: Any) -> Any:
        return CLAIM.model_copy(update={"week": self.week}), None

    client: Any = None


def test_the_reader_takes_week_one_advice_for_a_week_one_slate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def same(live: Any, *args: Any, **kwargs: Any) -> Any:
        return live

    monkeypatch.setattr("ontheclock.alerts_push.loop.streamed", same)
    lines: Any = Opener(OPENER)
    made = SleeperWaiverReader(Planned(1), lines)  # type: ignore[arg-type]
    league = League("sleeper", "1", "someone", waivers=True)
    done = asyncio.run(
        made._read(1, league, Slate(2027, 1, {"KC": OPENER}), frozenset(), previous=True)
    )
    assert done.advice is not None
    assert done.advice.week == 1


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    yield made
    made.close()


def test_one_waiver_message_before_the_first_run_and_none_twice(store: PushStore) -> None:
    """Drafted on Saturday 28 August 2027; the first run is Wednesday 1 September, 3 AM
    Eastern; week 1 is the slate, the first game 9 September."""
    run = datetime(2027, 9, 1, 3, tzinfo=EASTERN)
    world = Evening(store, at("2027-08-31", "19:30"), week=1)
    world.want("1", claim_for(run))
    world.run_to(at("2027-08-31", "20:40"))
    [sent] = world.sent
    assert sent["title"] == "Waiver claims run tonight"
    world.run_to(at("2027-08-31", "23:55"))
    world.run_to(at("2027-09-01", "20:40"))
    assert len(world.sent) == 1  # the same evening is not told again
    world.restart()
    world.run_to(at("2027-09-01", "20:50"))
    assert len(world.sent) == 1


def claim_for(run: datetime) -> Any:
    return EveningLook(run, read=WaiverRead(CLAIM))


def test_no_kickoff_message_fires_for_a_week_ten_days_off(store: PushStore) -> None:
    world = Evening(store, at("2027-08-29", "09:00"), week=1)
    store.add(1, device("p1"))
    world.run_to(at("2027-08-29", "23:30"))
    assert world.sent == []
    world.run_to(at("2027-09-02", "23:30"))
    assert world.sent == []


# ------------------------------------------------------------------ each read is its own


def _by_week(league: FakeSleeperAPI, week: dict[int, Any], season: Any) -> None:
    """Week 1 and week 2 (``Any``: rows, or an HTTP status) and the season's rows."""

    def answer(body: Any) -> httpx.Response:
        return httpx.Response(body) if isinstance(body, int) else httpx.Response(200, json=body)

    made = [
        league.router.get(
            url__regex=rf"https://api\.sleeper\.app/projections/nfl/2027/{number}\?"
        ).mock(return_value=answer(body))
        for number, body in week.items()
    ]
    made.append(
        league.router.get(url__regex=r"https://api\.sleeper\.com/projections/nfl/2027\?").mock(
            return_value=answer(season)
        )
    )
    # The first route that matches wins: these go before the fixture's catch-alls.
    routes = league.router.routes._routes
    for route in made:
        routes.remove(route)
    routes[:0] = made


@pytest.mark.parametrize(
    ("week_one", "week_two", "season"),
    [
        (PROJECTED, 500, PROJECTED),  # week 2 cannot be read
        ([], PROJECTED, PROJECTED),  # week 1 holds nobody
        (PROJECTED, PROJECTED, 500),  # the season's rows can't be read
    ],
)
def test_each_of_the_three_reads_must_work_or_nothing_is_advised(
    league: FakeSleeperAPI,
    make_api: Callable[..., Any],
    week_one: Any,
    week_two: Any,
    season: Any,
) -> None:
    _drafted(league)
    _by_week(league, {1: week_one, 2: week_two}, season)
    api, _lines = make_api(OPENER - timedelta(days=12))
    answer = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert (answer.status_code, answer.json()["detail"]) == (409, DATED)


def test_the_positions_come_from_the_season_rows_when_week_one_has_none() -> None:
    """A rostered player's position is found in the season rows, so a week 1 row with no
    player block still counts (and a roster nobody can place is not advised)."""
    service = _service_with(
        {1: [{"player_id": "q1", "stats": {"pts_std": 5.0}}], 2: PROJECTED},
        PROJECTED,
    )
    assert asyncio.run(service._week_one_usable("2027", [{"players": ["q1"]}])) is True
    nobody = _service_with({1: PROJECTED, 2: PROJECTED}, [])
    assert asyncio.run(nobody._week_one_usable("2027", [{"players": ["zz"]}])) is False


def _service_with(weeks: dict[int, Any], season: Any) -> Any:
    from ontheclock.adapters.sleeper.projections import SleeperStatRow
    from ontheclock.waivers.service import WaiverService

    def rows(body: Any) -> list[SleeperStatRow]:
        return [SleeperStatRow.model_validate(r) for r in body]

    class Client:
        async def get_week_projections(self, year: str, week: int) -> list[SleeperStatRow]:
            return rows(weeks[week])

        async def get_season_projections(self, year: str) -> list[SleeperStatRow]:
            return rows(season)

    return WaiverService(Client(), in_season_form=False)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("offset", "near"),
    [
        (timedelta(days=21), True),
        (timedelta(days=21, seconds=1), False),
        (timedelta(0), True),
        (timedelta(seconds=-1), False),
    ],
)
def test_the_window_of_the_schedule_fallback_has_exact_edges(offset: timedelta, near: bool) -> None:
    start = datetime(2027, 9, 9, tzinfo=EASTERN)
    assert opener_near(PRE, start - offset) is near
