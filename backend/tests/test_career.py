"""Your career (#2224): made-up people, leagues and seasons."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from ontheclock.adapters.errors import PlatformUnavailableError
from ontheclock.adapters.sleeper.schemas import SleeperUser
from ontheclock.api import career as api
from ontheclock.api.security import Caller, limit_client, require_token
from ontheclock.api.sleeper import get_sleeper_client
from ontheclock.career.read import AT_A_TIME, read_more
from ontheclock.career.store import CareerStore
from ontheclock.career.summary import kind_of, record_of, totals
from ontheclock.sealing import DataKey

NOW = datetime(2026, 12, 28, tzinfo=UTC)


def league(
    league_id: str, season: str, status: str = "complete", **settings: Any
) -> dict[str, Any]:
    return {
        "league_id": league_id,
        "season": season,
        "name": f"Made-up {league_id}",
        "status": status,
        "settings": {"last_scored_leg": 17, "start_week": 1, **settings},
    }


def roster(number: int, owner: str, wins: int, losses: int, points: int, ties: int = 0) -> Any:
    return {
        "roster_id": number,
        "owner_id": owner,
        "settings": {"wins": wins, "losses": losses, "ties": ties, "fpts": points},
    }


class Fake:
    """Seasons -> leagues; every league has the same two teams and a final team 1 wins."""

    def __init__(self, seasons: dict[str, list[dict[str, Any]]]) -> None:
        self.seasons = seasons
        self.asked: list[str] = []
        self.broken = ""

    async def get_user(self, name: str) -> SleeperUser:
        return SleeperUser(user_id="10")

    async def get_raw_nfl_state(self) -> Any:
        return {"season": "2026", "league_season": "2026"}

    async def get_raw(self, path: str) -> Any:
        self.asked.append(path)
        if self.broken and self.broken in path:
            raise PlatformUnavailableError("down")
        parts = path.strip("/").split("/")
        if parts[0] == "user":
            return self.seasons.get(parts[-1], [])
        if parts[-1] == "rosters":
            return [roster(1, "10", 9, 4, 1500, 1), roster(2, "20", 4, 9, 1700, 1)]
        if parts[-1] == "winners_bracket":
            return [{"r": 1, "m": 1, "t1": 1, "t2": 2, "w": 1, "l": 2, "p": 1}]
        if parts[-1] == "drafts":
            return [{"draft_id": "7"}]
        return [
            {"roster_id": 1, "player_id": "99", "metadata": {"first_name": "Al", "position": "WR"}}
        ]


def test_what_counts() -> None:
    assert kind_of(league("1", "2024"), 1000, "2026") == "counted"
    assert kind_of(league("1", "2026", "in_season"), 100, "2026") == "playing"
    assert kind_of(league("1", "2024", "in_season"), 100, "2026") == "left_out"
    assert kind_of(league("1", "2024", best_ball=1), 100, "2026") == "apart"
    assert kind_of(league("1", "2024", type=3), 100, "2026") == "apart"
    assert kind_of(league("1", "2024", last_scored_leg=1), 100, "2026") == "apart"
    assert kind_of(league("1", "2024", last_scored_leg=5), 100, "2026") == "left_out"
    assert kind_of(league("1", "2024"), 0, "2026") == "left_out"


def test_one_season_and_the_sums_with_ties() -> None:
    fake = Fake({})
    rosters = asyncio.run(fake.get_raw("/league/1/rosters"))
    bracket = asyncio.run(fake.get_raw("/league/1/winners_bracket"))
    record = record_of(league("1", "2024"), rosters, bracket, [], "10", "2026")
    assert (record["wins"], record["losses"], record["ties"]) == (9, 4, 1)
    assert (record["place"], record["pointsPlace"], record["title"]) == (1, 2, True)
    other = record_of(league("2", "2023"), rosters, [], [], "20", "2026")
    assert (other["place"], other["playoffs"], other["title"]) == (2, False, False)
    gone = record_of(league("3", "2023"), rosters, [], [], "55", "2026")
    assert gone["kind"] == "left_out"
    summed = totals([record, other, gone])
    assert (summed["wins"], summed["losses"], summed["ties"], summed["titles"]) == (13, 13, 2, 1)
    assert (summed["best"], summed["worst"], summed["leftOut"]) == ("2024", "2023", 1)


def held() -> dict[str, Any]:
    return {"username": "sam", "userId": "10"}


def test_sixty_leagues_a_few_at_a_time_and_none_twice() -> None:
    fake = Fake(
        {str(y): [league(f"{y}{n:02}", str(y)) for n in range(20)] for y in range(2022, 2026)}
    )
    kept = held()
    for _ in range(20):
        listed, stopped = asyncio.run(read_more(fake, kept, "2026", NOW))  # type: ignore[arg-type]
    assert len(listed) == 60
    assert len(kept["leagues"]) == 60
    assert not stopped
    assert sum("rosters" in path for path in fake.asked) == 60
    assert sum(path.startswith("/user/") for path in fake.asked) == 10


def test_what_is_kept_stays_small_for_someone_in_very_many_leagues() -> None:
    many = {str(y): [league(f"{y}{n:04}", str(y)) for n in range(800)] for y in range(2017, 2027)}
    for one in (one for season in many.values() for one in season):
        one["name"] = "A long name " * 40
        one["settings"] |= {f"setting_{n}": n for n in range(60)}
        one["scoring_settings"] = {"rec": 1}
    kept = held()
    for _ in range(12):
        listed, _ = asyncio.run(read_more(Fake(many), kept, "2026", NOW))  # type: ignore[arg-type]
    assert [one["league_id"] for one in listed] == [f"2026{n:04}" for n in range(60)]
    assert len(kept["leagues"]) == 60
    assert len(json.dumps(kept)) < 300_000


def test_a_failure_in_the_middle_goes_on_later() -> None:
    fake = Fake({"2024": [league(str(n), "2024") for n in range(1, 4)]})
    fake.broken = "/league/2/"
    kept = held()
    _, stopped = asyncio.run(read_more(fake, kept, "2026", NOW))  # type: ignore[arg-type]
    assert stopped
    assert list(kept["leagues"]) == ["1"]
    fake.broken = ""
    _, stopped = asyncio.run(read_more(fake, kept, "2026", NOW + timedelta(minutes=1)))  # type: ignore[arg-type]
    assert not stopped
    assert sorted(kept["leagues"]) == ["1", "2", "3"]
    assert sum(path == "/league/1/rosters" for path in fake.asked) == 1
    assert AT_A_TIME >= 3


def test_the_store_seals_and_forgets(tmp_path: Path) -> None:
    store = CareerStore(tmp_path, DataKey("k" * 40))
    store.save(3, {"username": "sam"})
    assert "sam" not in (tmp_path / "3.json").read_text()
    assert store.get(3) == {"username": "sam"}
    assert (store.forget(3), store.count(3), store.forget(3)) == (1, 0, 0)


def client_for(fake: Fake) -> TestClient:
    app = FastAPI()
    app.include_router(api.router)
    app.state.accounts = None
    app.state.career = CareerStore(None, None)

    def as_owner(request: Request) -> None:
        request.state.caller = Caller(key="local", account=None)

    app.dependency_overrides[require_token] = as_owner
    app.dependency_overrides[limit_client] = lambda: None
    app.dependency_overrides[get_sleeper_client] = lambda: fake
    return TestClient(app)


def test_the_route() -> None:
    fake = Fake({"2024": [league("1", "2024")], "2025": [league("2", "2025")]})
    client = client_for(fake)
    assert client.get("/api/v1/sleeper/career").json()["name"] is None
    found = client.get("/api/v1/sleeper/career?username=sam").json()
    assert (found["read"], found["total"], found["stopped"]) == (2, 2, False)
    assert found["totals"]["titles"] == 2
    assert found["totals"]["taken"] == [
        {"playerId": "99", "name": "Al", "position": "WR", "times": 2}
    ]
    assert found["leagues"][0]["season"] == "2025"


def test_the_route_says_how_many_older_leagues_are_not_read() -> None:
    fake = Fake(
        {str(y): [league(f"{y}{n:02}", str(y)) for n in range(25)] for y in range(2023, 2026)}
    )
    found = client_for(fake).get("/api/v1/sleeper/career?username=sam").json()
    assert (found["total"], found["older"]) == (60, 15)
