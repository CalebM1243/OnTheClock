"""A finished ESPN league is kept until the August draft (issue #3044): practice, "Your
first rounds" and Scouting use it once the extension's own reads have run out."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import time_machine
from fastapi.testclient import TestClient

from ontheclock import league_copies
from ontheclock.account_data import forget_if_deleted
from ontheclock.accounts import AccountStore
from ontheclock.api import last_season as api_module
from ontheclock.api.league_news import read_espn_week
from ontheclock.league_copies import COPIES_FILE, Kind, LeagueCopies
from ontheclock.practice.drafts import ESPN_NO_STYLES, LAST_YEARS_TEAMS
from ontheclock.practice.last_season import LastSeason, final_places
from ontheclock.prediction.features import N_FEATURES, Weights
from ontheclock.prediction.models import LogitMixture, load_model, save_model
from ontheclock.privacy import ExclusionList
from ontheclock.scouting.service import LastRead, ScoutingService
from ontheclock.sealing import DataKey
from ontheclock.transactions.espn import EspnHistorySnapshot
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import TEAM_IDS, espn_past_season, owner_key
from tests.unit.test_api_practice import PRACTICE
from tests.unit.test_league_copies import ADMIN, DATA_KEY
from tests.unit.test_league_copies import _snapshot as real
from tests.unit.test_scouting_espn import LEAGUE, PATH, api, models_dir, snapshot

__all__ = ["models_dir"]

ROUTES = f"/api/v1/espn/leagues/{LEAGUE}/"
KEPT = "/api/v1/last-season"
JANUARY = datetime(2027, 1, 5, 18, tzinfo=UTC)
AUGUST = datetime(2027, 8, 20, 18, tzinfo=UTC)
NOTE = (
    "Your league as it was on January 5. Open it on ESPN after it is renewed to bring it up to "
    "date."
)
Headers = dict[str, str]


def _model(folder: Path, seed: int) -> None:
    """The test models with a second style, another one for each ``seed``."""
    path = folder / "archetypes.json"
    model = load_model(path)
    assert isinstance(model, LogitMixture)
    other = Weights.from_vector(np.linspace(-1.0, 1.0, N_FEATURES) * seed)
    save_model(
        LogitMixture(
            components=[model.components[0], other],
            log_prior=np.log([0.4, 0.4, 0.2]),
            autopick=model.autopick,
            name=model.name,
        ),
        path,
    )


@pytest.fixture
def people(tmp_path: Path) -> dict[str, Headers]:
    with AccountStore(tmp_path / "accounts.sqlite3", key=DataKey(DATA_KEY)) as store:
        return {
            name: {"Authorization": f"Bearer {store.create(name)[1]}"} for name in ("jake", "sam")
        }


@pytest.fixture
def server(fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path) -> Any:
    _model(models_dir, 1)

    @contextmanager
    def run(at: datetime, **settings: object) -> Iterator[TestClient]:
        values: dict[str, object] = {
            "accounts_db": tmp_path / "accounts.sqlite3",
            "admin_token": ADMIN,
            "data_key": DATA_KEY,
            "models_dir": models_dir,
            **settings,
        }
        with (
            time_machine.travel(at, tick=True),
            api(fake_sleeper, tmp_path, **values) as client,
        ):
            yield client

    return run


def finished(**changes: Any) -> dict[str, Any]:
    """The league page after its season: the draft of 2026 is on it."""
    league = espn_past_season("2026")["league"]
    return {"season": 2026, "teamId": 3, "league": {**league, **changes}}


def send(client: TestClient, who: Headers, page: str, body: Any, league: str = LEAGUE) -> None:
    said = client.post(f"/api/v1/espn/leagues/{league}/{page}", json=body, headers=who)
    assert said.status_code == 200, said.text


def listed(client: TestClient, who: Headers, page: str = "last-season") -> list[dict[str, Any]]:
    said = client.get(f"{PRACTICE}/{page}", headers=who)
    assert said.status_code == 200, said.text
    return said.json()  # type: ignore[no-any-return]


def start(client: TestClient, who: Headers) -> list[str]:
    said = client.post(PRACTICE, json={"espnLeague": LEAGUE}, headers=who)
    assert said.status_code == 201, said.text
    return said.json()["notes"]  # type: ignore[no-any-return]


def saved(folder: Path) -> list[LastSeason]:
    with closing(LeagueCopies(folder / COPIES_FILE, key=DataKey(DATA_KEY))) as store:
        return [
            LastSeason.model_validate_json(copy.payload)
            for account in store.accounts()
            for copy in store.load(
                account, {r for r in store.rows(account) or () if r[1] is Kind.LAST_SEASON}
            )
        ]


def test_the_league_read_in_january_is_practiced_in_august(
    server: Any, people: dict[str, Headers], models_dir: Path
) -> None:
    jake, sam = people["jake"], people["sam"]
    with server(JANUARY) as client:
        send(client, jake, "practice", finished())
        send(client, jake, "scouting", snapshot("2026"))
        assert listed(client, jake) == []
    _model(models_dir, 2)  # another pick model since
    with server(AUGUST) as client:
        (league,) = listed(client, jake)
        assert league["lastSeason"] is True
        assert league["draftSlot"] is None
        assert league["draftDate"] is None
        assert league["teams"] == len(TEAM_IDS)
        assert round(league["readAgeSeconds"] / 86400) == 227
        # The other pages never get last season's league.
        assert listed(client, jake, "espn-leagues") == []
        notes = start(client, jake)
        assert NOTE in notes
        assert LAST_YEARS_TEAMS in notes
        report = client.get(PATH, headers=jake).json()
        assert report["lastSeason"] is True
        assert report["season"] == 2026
        assert report["readAt"].startswith("2027-01-05")
        assert {m["seasons"] for m in report["leaguemates"]} == {1}
        # Another account in the same league has only what its own browser sent.
        assert listed(client, sam) == []
        assert client.get(PATH, headers=sam).status_code == 404
        assert client.post(PRACTICE, json={"espnLeague": LEAGUE}, headers=sam).status_code == 422


def test_a_new_seasons_read_wins_and_only_its_teams_keep_a_style(
    server: Any, people: dict[str, Headers]
) -> None:
    jake = people["jake"]
    left, joined = TEAM_IDS[-1], 40
    with server(JANUARY) as client:
        send(client, jake, "practice", finished())
    with server(AUGUST) as client:
        league = finished()["league"]
        teams = [t for t in league["teams"] if t["id"] != left]
        teams.append({"id": joined, "name": "New here"})
        order = [t["id"] for t in teams]
        league = {**league, "teams": teams, "draftDetail": {"drafted": False}}
        league["settings"]["draftSettings"]["pickOrder"] = order
        send(client, jake, "practice", {"season": 2027, "teamId": 3, "league": league})
        assert listed(client, jake) == []
        (row,) = listed(client, jake, "espn-leagues")
        assert row["lastSeason"] is False
        assert "New here" in row["teamNames"]
        notes = start(client, jake)
        assert NOTE not in notes
        assert LAST_YEARS_TEAMS in notes
        mates = client.get(PATH, headers=jake).json()["leaguemates"]
        seasons = {m["managerId"]: m["seasons"] for m in mates}
        assert seasons.pop(str(joined)) == 0
        assert str(left) not in seasons
        assert set(seasons.values()) == {1}


def test_the_history_alone_is_enough_when_the_league_page_has_run_out(
    server: Any, people: dict[str, Headers], tmp_path: Path
) -> None:
    jake = people["jake"]
    with server(datetime(2026, 12, 20, 18, tzinfo=UTC)) as client:
        send(client, jake, "waivers", real("waivers"))  # its scoring rules
    with server(datetime(2027, 1, 13, 18, tzinfo=UTC)) as client:
        send(client, jake, "transactions", real("transactions"))
    (last,) = saved(tmp_path)
    assert last.season == 2026
    assert last.team_id == 4
    assert len(last.league.teams) == 12
    assert len(last.league.draft_detail.picks) == 192
    assert len(last.rosters) == 12
    assert sorted(last.places) == list(range(1, 13))
    text = last.saved().decode()
    assert not any(word in text for word in ('points":{', "homeScore", "moves", "ownerKey"))
    with server(AUGUST) as client:
        (league,) = listed(client, jake)
        assert league["draftType"] == "snake"
        assert league["scoring"] is not None
        # The history itself has gone by now, and the league has not.
        assert client.get(ROUTES + "transactions", headers=jake).status_code != 200


def test_a_start_makes_the_copies_from_reads_already_kept(
    server: Any, people: dict[str, Headers], tmp_path: Path
) -> None:
    with server(JANUARY) as client:
        send(client, people["jake"], "practice", finished())
    path = tmp_path / COPIES_FILE
    with closing(sqlite3.connect(path)) as db, db:  # as a server from before this kind left it
        db.execute("DELETE FROM copies WHERE kind = 'last_season'")
    assert saved(tmp_path) == []
    with server(JANUARY + timedelta(days=3)) as client:
        assert asyncio.run(api_module.make_all(client.app, pause=0)) == 1
        assert asyncio.run(api_module.make_all(client.app, pause=0)) == 0
    assert len(saved(tmp_path)) == 1


@pytest.mark.parametrize("season", [10**12, 9999, -5, 0])
def test_a_season_that_cant_be_makes_no_copy_and_stops_nothing(
    server: Any, people: dict[str, Headers], tmp_path: Path, season: int
) -> None:
    with server(JANUARY) as client:
        send(client, people["jake"], "practice", {**finished(), "season": season})
        assert saved(tmp_path) == []
        send(client, people["sam"], "practice", finished())
    with closing(sqlite3.connect(tmp_path / COPIES_FILE)) as db, db:
        db.execute("DELETE FROM copies WHERE kind = 'last_season'")
    with server(JANUARY + timedelta(days=3)) as client:
        assert asyncio.run(api_module.make_all(client.app, pause=0)) == 1


def test_one_leagues_failure_ends_neither_the_upload_nor_the_start(
    server: Any, people: dict[str, Headers], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make, fails = api_module.make, [True]

    def failing(store: LeagueCopies, account: int, *args: Any) -> bool:
        if fails[0] and account == store.accounts()[0]:
            raise OverflowError("any kind")
        return make(store, account, *args)

    monkeypatch.setattr(api_module, "make", failing)
    checked: list[int] = []
    check = forget_if_deleted

    async def counted(app: Any, account: Any) -> bool:
        checked.append(account.id)
        return await check(app, account)

    with server(JANUARY) as client:
        for who in people.values():
            send(client, who, "practice", finished())
        assert len(saved(tmp_path)) == 1
        monkeypatch.setattr(api_module, "forget_if_deleted", counted)
        assert asyncio.run(api_module.make_all(client.app, pause=0)) == 0
        assert len(checked) == 1  # the one that failed, looked at all the same
        fails[0] = False
        assert asyncio.run(api_module.make_all(client.app, pause=0)) == 1


def test_what_is_worked_out_is_not_remembered_once_the_copy_is_deleted(
    server: Any, people: dict[str, Headers], monkeypatch: pytest.MonkeyPatch
) -> None:
    jake = people["jake"]
    work = ScoutingService.last_season
    with server(JANUARY) as client:
        send(client, jake, "practice", finished())
        (copy,) = client.get(KEPT, headers=jake).json()

        async def deleted_meanwhile(self: ScoutingService, *args: Any) -> LastRead:
            read = await work(self, *args)
            store = api_module._store(client.app)
            assert store is not None
            assert store.drop_last_season(store.accounts()[0], copy["league"], copy["season"])
            return read

        monkeypatch.setattr(ScoutingService, "last_season", deleted_meanwhile)
        assert client.get(PATH, headers=jake).status_code == 200
        assert not client.app.state.last_season_reads
        assert client.get(PATH, headers=jake).status_code == 404


def test_what_was_worked_out_goes_after_a_day(server: Any, people: dict[str, Headers]) -> None:
    jake = people["jake"]
    with server(JANUARY) as client:
        send(client, jake, "practice", finished())
        assert client.get(PATH, headers=jake).status_code == 200
        reads = client.app.state.last_season_reads
        api_module.drop_old_reads(client.app)
        ((key, known),) = reads.items()
        reads[key] = replace(known, at=known.at - api_module.REMEMBER_SECONDS)
        api_module.drop_old_reads(client.app)
        assert not reads


def test_a_league_still_playing_or_not_drafted_makes_no_copy(
    server: Any, people: dict[str, Headers], tmp_path: Path
) -> None:
    jake = people["jake"]
    with server(datetime(2026, 11, 5, 18, tzinfo=UTC)) as client:
        send(client, jake, "practice", finished())
        send(client, jake, "transactions", real("transactions"))
    with server(JANUARY) as client:
        send(client, jake, "practice", finished(draftDetail={"drafted": False}), "77")
    assert saved(tmp_path) == []


def test_it_is_listed_and_deleted_alone_and_stays_deleted(
    server: Any, people: dict[str, Headers], tmp_path: Path
) -> None:
    jake, sam = people["jake"], people["sam"]
    with server(JANUARY) as client:
        send(client, jake, "practice", finished())
        (row,) = client.get(KEPT, headers=jake).json()
        assert (row["name"], row["season"]) == ("Synthetic League", 2026)
        kept = {
            k["what"]: k["count"]
            for k in client.get("/api/v1/account", headers=jake).json()["kept"]
        }
        assert kept["Your ESPN leagues as last season ended, encrypted (kept up to 400 days)"] == 1
        assert client.get(KEPT, headers=sam).json() == []
        assert client.delete(f"{KEPT}/{row['league']}", headers=sam).status_code == 404
        assert client.delete(f"{KEPT}/{row['league']}", headers=jake).status_code == 204
        assert client.delete(f"{KEPT}/{row['league']}", headers=jake).status_code == 404
        # The practice read it came from is still there, and it isn't made from it again.
        send(client, jake, "practice", finished())
        asyncio.run(api_module.make_all(client.app, pause=0))
        assert client.get(KEPT, headers=jake).json() == []
        assert len(listed(client, jake, "espn-leagues")) == 1
    with server(AUGUST) as client:
        assert listed(client, jake) == []


def test_deleting_the_account_removes_it_and_nobody_elses(
    server: Any, people: dict[str, Headers], tmp_path: Path
) -> None:
    with server(JANUARY) as client:
        for who in people.values():
            send(client, who, "practice", finished())
        said = client.request(
            "DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=people["jake"]
        )
        assert said.status_code == 200, said.text
        assert len(client.get(KEPT, headers=people["sam"]).json()) == 1
    assert len(saved(tmp_path)) == 1


def test_without_a_data_key_nothing_is_kept(
    server: Any, people: dict[str, Headers], tmp_path: Path
) -> None:
    jake = people["jake"]
    with server(JANUARY, data_key=None) as client:
        send(client, jake, "practice", finished())
        assert client.get(KEPT, headers=jake).json() == []
        assert client.get(PATH, headers=jake).status_code == 404
    assert not (tmp_path / COPIES_FILE).exists()


def test_a_damaged_copy_is_as_none_and_a_new_read_replaces_it(
    server: Any, people: dict[str, Headers], tmp_path: Path
) -> None:
    jake = people["jake"]
    with server(JANUARY) as client:
        send(client, jake, "practice", finished())
    with closing(sqlite3.connect(tmp_path / COPIES_FILE)) as db, db:
        db.execute("UPDATE copies SET data = x'00' WHERE kind = 'last_season'")
    with server(JANUARY) as client:
        assert client.get(KEPT, headers=jake).json() == []
        assert len(listed(client, jake, "espn-leagues")) == 1
        send(client, jake, "practice", finished())
        assert len(client.get(KEPT, headers=jake).json()) == 1


def _opt_out(folder: Path, key: str) -> None:
    people = ExclusionList.load(folder / "exclusions", salt_file=folder / "salt")
    people.add(key)
    people.save(folder / "exclusions")


def _seasons(client: TestClient, who: Headers) -> dict[str, int]:
    mates = client.get(PATH, headers=who).json()["leaguemates"]
    return {m["managerId"]: m["seasons"] for m in mates}


def test_someone_who_asks_later_not_to_be_profiled_is_left_out(
    server: Any, people: dict[str, Headers], tmp_path: Path
) -> None:
    _opt_out(tmp_path, owner_key(99))  # the list and its salt are there
    with server(JANUARY) as client:
        send(client, people["jake"], "practice", finished())
    assert owner_key(5) not in saved(tmp_path)[0].saved().decode()
    _opt_out(tmp_path, owner_key(5))
    with server(AUGUST) as client:
        assert "5" not in _seasons(client, people["jake"])
        assert len(_seasons(client, people["jake"])) == len(TEAM_IDS) - 1


def test_owners_who_cant_be_told_are_left_out_once_anyone_asked(
    server: Any, people: dict[str, Headers], tmp_path: Path
) -> None:
    with server(JANUARY) as client:  # no salt yet: no owner's mark is kept
        send(client, people["jake"], "practice", finished())
    assert saved(tmp_path)[0].owners == {}
    _opt_out(tmp_path, owner_key(99))
    with server(AUGUST) as client:
        assert _seasons(client, people["jake"]) == {}


def test_a_team_with_another_owner_has_no_past(
    server: Any, people: dict[str, Headers], tmp_path: Path
) -> None:
    _opt_out(tmp_path, owner_key(99))
    jake = people["jake"]
    with server(JANUARY) as client:
        send(client, jake, "practice", finished())
    with server(AUGUST) as client:
        body = finished(draftDetail={"drafted": False})
        next(t for t in body["league"]["teams"] if t["id"] == 5)["ownerKey"] = owner_key(77)
        send(client, jake, "practice", {**body, "season": 2027})
        seasons = _seasons(client, jake)
        assert seasons.pop("5") == 0
        assert set(seasons.values()) == {1}


def test_styles_are_worked_out_once_for_each_model(
    server: Any, people: dict[str, Headers], models_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    jake = people["jake"]
    with server(JANUARY) as client:
        send(client, jake, "practice", finished())
    with server(AUGUST) as client:
        service = client.app.state.scouting
        made: list[int] = []
        work, marks = service.last_season, iter(["one", "one", "two", "two"])

        async def watched(*args: Any) -> Any:
            made.append(1)
            return await work(*args)

        async def mark() -> str:
            return next(marks)

        monkeypatch.setattr(service, "last_season", watched)
        monkeypatch.setattr(service, "model_mark", mark)
        for count in (1, 1, 2, 2):
            assert ESPN_NO_STYLES not in start(client, jake)
            assert len(made) == count


def test_a_new_model_is_worked_through_ahead_and_never_during_a_live_draft(
    server: Any, people: dict[str, Headers], monkeypatch: pytest.MonkeyPatch
) -> None:
    jake = people["jake"]
    with server(JANUARY) as client:
        send(client, jake, "practice", finished())
    with server(AUGUST) as client:
        service = client.app.state.scouting
        work, mark = service.last_season, ["one"]
        live = [True]
        log: list[str] = []

        async def watched(*args: Any) -> Any:
            assert not live[0]
            log.append(mark[0])
            return await work(*args)

        async def model_mark() -> str:
            return mark[0]

        async def sleep(seconds: float) -> None:
            if seconds == api_module.QUIET_SECONDS:
                log.append("waited")
                live[0] = False

        monkeypatch.setattr(service, "last_season", watched)
        monkeypatch.setattr(service, "model_mark", model_mark)
        rework = api_module.StyleRework(client.app, busy=lambda: live[0], pause=0, sleep=sleep)
        assert asyncio.run(rework.look()) == 1
        assert asyncio.run(rework.look()) == 0
        mark[0], live[0] = "two", True
        assert asyncio.run(rework.look()) == 1
        assert log == ["waited", "one", "waited", "two"]
        # A page that asks finds them ready.
        assert ESPN_NO_STYLES not in start(client, jake)
        assert log == ["waited", "one", "waited", "two"]


def test_an_accounts_weekly_reads_give_way_before_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(league_copies, "MAX_ACCOUNT_BYTES", 5_000)
    noise = np.random.default_rng(1).bytes(1_500)
    with closing(LeagueCopies(tmp_path / COPIES_FILE, key=DataKey(DATA_KEY))) as store:
        now = datetime.now(UTC)
        store.save(1, LEAGUE, Kind.LAST_SEASON, noise, now - timedelta(days=200))
        for i in range(4):
            store.save(1, str(i), Kind.WAIVERS, noise, now - timedelta(hours=4 - i))
        kinds = [kind for _, kind in store.rows(1) or ()]
    assert Kind.LAST_SEASON in kinds
    assert len(kinds) == 3


def test_a_full_file_takes_the_weekly_reads_first(tmp_path: Path) -> None:
    noise = np.random.default_rng(1).bytes(1_500)
    path = tmp_path / COPIES_FILE
    with closing(LeagueCopies(path, key=DataKey(DATA_KEY), max_total_bytes=5_000)) as store:
        now = datetime.now(UTC)
        store.save(1, LEAGUE, Kind.LAST_SEASON, noise, now - timedelta(days=200))
        for i in range(4):
            store.save(1, str(i), Kind.WAIVERS, noise, now - timedelta(hours=4 - i))
        assert Kind.LAST_SEASON in {kind for _, kind in store.rows(1) or ()}


def test_final_places_follow_the_bracket_then_the_season() -> None:
    body = real("transactions")
    games = [
        {"week": 1, "home": 1, "away": 2, "homeScore": 90, "awayScore": 80},
        {"week": 1, "home": 3, "away": 4, "homeScore": 120, "awayScore": 70},
    ]
    bracket = [
        {"week": 15, "home": 3, "away": 4, "winner": "AWAY"},
        {"week": 15, "home": 1, "winner": "HOME"},
        {"week": 16, "home": 1, "away": 4, "winner": "AWAY"},
    ]
    history = EspnHistorySnapshot.model_validate({**body, "games": games, "bracket": bracket})
    assert final_places(history) == [4, 1, 3, 2]
    assert json.dumps(final_places(history.model_copy(update={"games": []}))) == "[]"


def test_the_copy_tells_its_member_the_leagues_news_and_nobody_else(
    server: Any, people: dict[str, Headers], tmp_path: Path
) -> None:
    jake, sam = people["jake"], people["sam"]
    asked = {"platform": "espn", "league": LEAGUE}
    with server(JANUARY) as client:
        send(client, jake, "practice", finished())
        mine = client.get("/api/v1/league-news", params=asked, headers=jake)
        theirs = client.get("/api/v1/league-news", params=asked, headers=sam)
        # The weekly phone message reads the same copy, by account.
        app = client.app
        with AccountStore(tmp_path / "accounts.sqlite3", key=DataKey(DATA_KEY)) as accounts:
            ids = {a.name: a.id for a in accounts.accounts()}
        told = client.portal.call(read_espn_week, app, ids["jake"], LEAGUE)
        other = client.portal.call(read_espn_week, app, ids["sam"], LEAGUE)
    assert (told.state, other.state) == ("ok", "no_copy")
    assert mine.status_code == 200, mine.text
    assert mine.json()["state"] == "ok"
    assert theirs.json()["state"] == "no_copy"
