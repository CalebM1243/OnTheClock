"""Today's injury news for the defenders of an ESPN league (issue #1692): on the Lineup page
and in the alert, for the right man or for nobody. The league is the captured one with a
linebacker spot added; the men in it are made up."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.errors import PlatformUnavailableError
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.alerts_push.espn import EspnReader
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.api.waivers import espn_alert_week, get_espn_news, get_espn_store_of
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sealing import DataKey
from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList
from ontheclock.waivers.defenders import Defender
from ontheclock.waivers.espn import EspnSnapshotPlayer, EspnWaiverSnapshot
from ontheclock.waivers.espn_news import EspnNews, newer_defenders
from ontheclock.waivers.espn_store import EspnWaiverStore
from ontheclock.waivers.service import STALE_FALLBACK_SECONDS, WaiverService
from tests.unit.test_alerts_loop import World, slate
from tests.unit.test_espn_injury_news import LEAGUE, SEASON, SNAPSHOT, WEEK, Clock, Sleeper
from tests.unit.test_espn_injury_news import _payload as _names

STARTER, BENCH = 9000001, 9000002
LINEBACKER, LB_SLOT, BUFFALO, MIAMI = 11, 10, 2, 15
READ_AT = datetime(2026, 12, 20, 16, 5, tzinfo=UTC)


def _man(espn_id: int, name: str, club: int | None, status: str = "ACTIVE") -> dict[str, Any]:
    return {
        "id": espn_id,
        "fullName": name,
        "defaultPositionId": LINEBACKER,
        "proTeamId": club,
        "injuryStatus": status,
        "projected": 0.0 if status == "OUT" else 12.0 if espn_id == STARTER else 9.0,
        "seasonProjected": 36.0,
        "seasonPerGame": 12.0,
    }


def _league(status: str = "ACTIVE", *, slots: int = 1) -> dict[str, Any]:
    """The captured league with a linebacker started and another on the person's bench."""
    mine = SNAPSHOT["teamId"]
    return SNAPSHOT | {
        "lineupSlotCounts": SNAPSHOT["lineupSlotCounts"] | {str(LB_SLOT): slots},
        "players": [
            *SNAPSHOT["players"],
            _man(STARTER, "Lou Backer", BUFFALO, status),
            _man(BENCH, "Ben Chwarmer", MIAMI),
        ],
        "lineup": [
            *SNAPSHOT["lineup"],
            {"playerId": STARTER, "slotId": LB_SLOT, "locked": False},
        ],
        "teams": [
            t
            | {
                "players": [*t["players"], STARTER, BENCH],
                "starters": [*t["starters"], STARTER],
            }
            if t["id"] == mine
            else t
            for t in SNAPSHOT["teams"]
        ],
    }


class WithDefenders(Sleeper):
    """The stand-in for Sleeper, with a read of its own for defenders."""

    def __init__(self) -> None:
        super().__init__()
        self.status: str | None = None
        self.at = datetime.now(UTC)
        self.asked = 0
        self.broken = False
        self.stats = {"idp_tkl": 5.0}

    async def get_week_defenders(self, season: str, week: int) -> list[SleeperStatRow]:
        self.asked += 1
        if self.broken:
            raise PlatformUnavailableError("down")
        player = {"first_name": "Lou", "last_name": "Backer", "position": "LB", "team": "BUF"}
        said = {"injury_status": self.status, "news_updated": int(self.at.timestamp() * 1000)}
        row = {"player_id": "71", "week": week, "stats": self.stats, "player": player | said}
        return [SleeperStatRow.model_validate(row)]


@pytest.fixture
def server() -> Iterator[tuple[TestClient, WithDefenders, Clock]]:
    app = create_app(
        Settings(environment="test", api_requests_per_minute=100_000, espn_injury_news=True)
    )
    with TestClient(app) as client:
        sleeper, clock = WithDefenders(), Clock()

        async def players() -> Any:
            return _names()

        app.state.espn_news = EspnNews(
            WaiverService(sleeper, monotonic=clock, in_season_form=False),  # type: ignore[arg-type]
            SleeperPlayerList(players, PlayerListLimits(min_players=0)),
            monotonic=clock,
            read_seconds=30.0,
        )
        app.state.espn_waivers = EspnWaiverStore(monotonic=clock)
        yield client, sleeper, clock


def _later(
    server: tuple[TestClient, WithDefenders, Clock], status: str | None, hours: float
) -> Any:
    """The Lineup page once Sleeper has news from ``hours`` after the ESPN read."""
    client, sleeper, clock = server
    sleeper.status, sleeper.at = status, datetime.now(UTC) + timedelta(hours=hours)
    clock.now += 3600.0
    answer = client.get(f"{LEAGUE}/lineup")
    assert answer.status_code == 200, answer.text
    return answer.json()


def _swaps(page: Any) -> list[tuple[str, str]]:
    """Who the page tells the person to start, and for whom."""
    fixes = page["changes"] + [hole["fix"] for hole in page["holes"] if hole["fix"]]
    return [(fix["start"]["name"], fix["sit"]["name"]) for fix in fixes if fix["sit"]]


SWAP = ("Ben Chwarmer", "Lou Backer")


def test_a_defender_ruled_out_since_the_read_leaves_the_lineup(
    server: tuple[TestClient, WithDefenders, Clock],
) -> None:
    client, sleeper, _ = server
    assert client.post(f"{LEAGUE}/waivers", json=_league()).status_code == 200
    assert SWAP not in _swaps(client.get(f"{LEAGUE}/lineup").json())
    assert SWAP in _swaps(_later(server, "Out", 1))
    assert sleeper.asked > 0


def test_one_cleared_since_the_read_gets_his_number_back(
    server: tuple[TestClient, WithDefenders, Clock],
) -> None:
    client = server[0]
    client.post(f"{LEAGUE}/waivers", json=_league("OUT"))
    assert SWAP in _swaps(client.get(f"{LEAGUE}/lineup").json())
    assert SWAP in _swaps(_later(server, None, 1)), "too soon after the read to believe"
    assert SWAP not in _swaps(_later(server, None, 30))


def test_one_cleared_before_sleeper_has_a_number_for_him_is_no_hole(
    server: tuple[TestClient, WithDefenders, Clock],
) -> None:
    client, sleeper, _ = server
    client.post(f"{LEAGUE}/waivers", json=_league("OUT"))
    before = client.get(f"{LEAGUE}/lineup").json()["holes"]
    assert [hole["player"]["name"] for hole in before] == ["Lou Backer"]
    sleeper.stats = {}
    assert _later(server, None, 30)["holes"] == []


def test_news_that_cant_be_read_changes_nothing(
    server: tuple[TestClient, WithDefenders, Clock],
) -> None:
    client, sleeper, _ = server
    sleeper.broken = True
    client.post(f"{LEAGUE}/waivers", json=_league())
    assert SWAP not in _swaps(_later(server, "Out", 1))
    assert sleeper.asked > 0


def test_a_league_without_defender_spots_asks_nothing_new(
    server: tuple[TestClient, WithDefenders, Clock],
) -> None:
    client, sleeper, _ = server
    client.post(f"{LEAGUE}/waivers", json=SNAPSHOT)
    _later(server, "Out", 1)
    assert sleeper.asked == 0


def test_the_alert_names_him_and_who_fits_once(
    server: tuple[TestClient, WithDefenders, Clock], tmp_path: Any
) -> None:
    client, sleeper, clock = server
    app: Any = client.app
    client.post(f"{LEAGUE}/waivers", json=_league())
    kept = get_espn_store_of(app).get(next(iter(get_espn_store_of(app)._by_caller)), "11111111")
    assert kept is not None
    now = datetime.now(UTC)
    sleeper.status, sleeper.at = "Out", now + timedelta(minutes=1)
    clock.now += 3600.0
    service = get_espn_news(app)
    assert service is not None

    async def keeper(account: int, league_id: str) -> Any:
        return kept

    async def week_of(snapshot: EspnWaiverSnapshot, read_at: datetime, latest: Any) -> Any:
        return await espn_alert_week(app, snapshot, read_at, latest)

    at = now + timedelta(minutes=50)
    schedule = slate(BUF=at, MIA=at)
    schedule = replace(schedule, season=SEASON, week=WEEK)
    reader = EspnReader(keeper, service.read, week_of, clock=lambda: now)
    found: Read = asyncio.run(reader(1, League("espn", "11111111"), schedule))
    assert found.week is not None
    store = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    world = World(store, schedule, now)
    world.watch("11111111", found)
    world.run_to(now + timedelta(minutes=20))
    store.close()
    told = [line for body in world.bodies for line in body.splitlines() if "Lou Backer" in line]
    assert len(told) == 1
    assert told[0].startswith("Lou Backer is out. Start Ben Chwarmer")


def _matched(defenders: dict[str, Defender], *, club: int | None = BUFFALO) -> bool:
    index = SleeperIndex.from_payload(
        {"80": {"first_name": "Known", "last_name": "Byid", "position": "LB", "espn_id": BENCH}}
    )
    men = [EspnSnapshotPlayer.model_validate(_man(STARTER, "Lou Backer Jr.", club))]
    return STARTER in newer_defenders(men, defenders, index, READ_AT)


def _said(team: str | None = "BUF", name: str = "Lou Backer") -> Defender:
    after = (READ_AT + timedelta(minutes=30)).timestamp() * 1000
    return Defender(name, "LB", team, "Out", news_updated=after)


def test_only_a_sure_match_counts() -> None:
    assert _matched({"1": _said()})
    assert not _matched({"1": _said(), "2": _said()}), "two men with one name at one club"
    assert _matched({"1": _said(), "2": _said("MIA")})
    assert not _matched({"1": _said("MIA")}), "another club"
    assert not _matched({"1": _said(None)})
    assert not _matched({"1": _said()}, club=None)


def test_the_id_sleeper_knows_him_by_comes_first() -> None:
    index = SleeperIndex.from_payload(
        {"80": {"first_name": "Al", "last_name": "Ias", "position": "LB", "espn_id": STARTER}}
    )
    men = [EspnSnapshotPlayer.model_validate(_man(STARTER, "Lou Backer", BUFFALO))]
    assert newer_defenders(men, {"1": _said()}, index, READ_AT) == {}
    found = newer_defenders(men, {"1": _said(), "80": _said("MIA", "Al Ias")}, index, READ_AT)
    assert found[STARTER].injury == "Out"


def test_a_man_who_isnt_a_defender_is_left_to_the_other_read() -> None:
    index = SleeperIndex.from_payload({})
    runner = _man(STARTER, "Lou Backer", BUFFALO) | {"defaultPositionId": 2}
    men = [EspnSnapshotPlayer.model_validate(runner)]
    assert newer_defenders(men, {"1": _said()}, index, READ_AT) == {}


def test_a_slow_read_gets_the_last_good_copy_while_it_is_fresh_enough() -> None:
    class Stalls(WithDefenders):
        stalled = False

        async def get_week_defenders(self, season: str, week: int) -> list[SleeperStatRow]:
            if self.stalled:
                await asyncio.sleep(30)
            return await super().get_week_defenders(season, week)

    async def run() -> None:
        sleeper, clock = Stalls(), Clock()
        sleeper.status = "Out"
        waivers = WaiverService(sleeper, monotonic=clock, in_season_form=False)  # type: ignore[arg-type]
        news = EspnNews(waivers, None, monotonic=clock, read_seconds=0.05)
        sleeper.stalled = True
        assert await news.defenders(SEASON, WEEK) == {}, "nothing read yet"
        for task in list(news._tasks):
            task.cancel()
        await asyncio.gather(*news._tasks, return_exceptions=True)
        sleeper.stalled = False
        assert (await news.defenders(SEASON, WEEK))["71"].injury == "Out"
        sleeper.stalled, clock.now = True, clock.now + STALE_FALLBACK_SECONDS - 1
        assert (await news.defenders(SEASON, WEEK))["71"].injury == "Out"
        clock.now += 1
        assert await news.defenders(SEASON, WEEK) == {}, "too old to stand in"
        for task in list(news._tasks):
            task.cancel()
        await asyncio.gather(*news._tasks, return_exceptions=True)

    asyncio.run(run())
