"""The weekly copies of ESPN's rest-of-season numbers (issue #602)."""

from __future__ import annotations

import gzip
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.accounts import AccountStore
from ontheclock.api import waivers as waivers_api
from ontheclock.api.waivers import get_game_lines
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.waivers import espn_numbers
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.espn_numbers import EspnNumbers
from ontheclock.waivers.matchup import Game, WeekLines

KICKOFF = datetime(2027, 10, 8, 0, 15, tzinfo=UTC)
BEFORE = KICKOFF - timedelta(days=2)
LINES = WeekLines(
    {
        "A": Game(None, None, True, KICKOFF + timedelta(days=3)),
        "B": Game(None, None, False, KICKOFF),
    },
    BEFORE,
)
LEAGUE = "987654321"


def snapshot(average: float = 11.5, **changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "season": 2027,
        "period": 5,
        "teamId": 7,
        "lineupSlotCounts": {"0": 1, "20": 3},
        "scoringType": "H2H_POINTS",
        "scoringItems": [{"statId": 53, "points": 1.0, "pointsOverrides": {"6": 1.5}}],
        "teams": [
            {"id": 7, "name": "Secret Team Name", "players": [424242]},
            {"id": 8, "name": "Other Secret Name", "players": []},
        ],
        "players": [
            {
                "id": 424242,
                "fullName": "Some Player",
                "defaultPositionId": 2,
                "injuryStatus": "QUESTIONABLE",
                "projected": 12.0,
                "seasonProjected": 150.0,
                "seasonPerGame": average,
            },
            {"id": 5, "fullName": "No Numbers", "defaultPositionId": 3},
        ],
    }
    return body | changes


def parsed(**changes: Any) -> EspnWaiverSnapshot:
    return EspnWaiverSnapshot.model_validate(snapshot(**changes))


def read(path: Path) -> dict[str, Any]:
    kept: dict[str, Any] = json.loads(gzip.decompress(path.read_bytes()))
    return kept


def week_file(root: Path) -> Path:
    (found,) = root.glob("1/2027/*/w05.json.gz")
    return found


def test_the_later_read_of_a_week_wins_until_its_first_kickoff(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    assert store.keep(1, LEAGUE, parsed(average=1.0), BEFORE, LINES)
    assert store.keep(1, LEAGUE, parsed(average=2.0), BEFORE + timedelta(hours=1), LINES)
    assert not store.keep(1, LEAGUE, parsed(average=3.0), KICKOFF, LINES)
    assert len(store.files()) == 1
    assert read(week_file(tmp_path))["players"][0]["seasonPerGame"] == 2.0


def test_a_read_after_kickoff_starts_no_copy(tmp_path: Path) -> None:
    assert not EspnNumbers(tmp_path).keep(1, LEAGUE, parsed(), KICKOFF + timedelta(days=1), LINES)
    assert list(tmp_path.rglob("*.gz")) == []


def test_without_a_schedule_the_first_copy_stays_and_says_so(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    assert store.keep(1, LEAGUE, parsed(average=1.0), BEFORE, None)
    assert not store.keep(1, LEAGUE, parsed(average=2.0), BEFORE, None)
    kept = read(week_file(tmp_path))
    assert kept["firstKickoff"] is None
    assert kept["players"][0]["seasonPerGame"] == 1.0
    # Once the schedule is back, a read before kickoff replaces it.
    assert store.keep(1, LEAGUE, parsed(average=3.0), BEFORE, LINES)
    assert read(week_file(tmp_path))["firstKickoff"] == KICKOFF.isoformat()


def test_nothing_about_the_league_or_its_teams_is_kept(tmp_path: Path) -> None:
    assert EspnNumbers(tmp_path).keep(1, LEAGUE, parsed(), BEFORE, LINES)
    assert read(week_file(tmp_path)) == {
        "season": 2027,
        "week": 5,
        "takenAt": BEFORE.isoformat(),
        "firstKickoff": KICKOFF.isoformat(),
        "scoringType": "H2H_POINTS",
        "scoringItems": [{"statId": 53, "points": 1.0, "pointsOverrides": {"6": 1.5}}],
        "players": [
            {
                "id": 424242,
                "position": "RB",
                "injuryStatus": "QUESTIONABLE",
                "projected": 12.0,
                "seasonProjected": 150.0,
                "seasonPerGame": 11.5,
            }
        ],
    }


def test_nothing_is_kept_past_the_nfl_season_or_without_numbers(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    assert not store.keep(1, LEAGUE, parsed(period=19), BEFORE, None)
    bare = [{"id": 424242, "fullName": "x", "defaultPositionId": 2}]
    assert not store.keep(1, LEAGUE, parsed(players=bare), BEFORE, LINES)
    assert store.files() == []


def test_the_limit_stops_new_files_but_not_replacements(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path, max_bytes=1)
    assert store.keep(1, LEAGUE, parsed(average=1.0), BEFORE, LINES)
    assert not store.keep(2, LEAGUE, parsed(), BEFORE, LINES)
    assert store.keep(1, LEAGUE, parsed(average=2.0), BEFORE, LINES)
    assert store.count(2) == 0


def test_larger_replacements_stop_at_the_limit_too(tmp_path: Path) -> None:
    players = [dict(snapshot()["players"][0], id=i, projected=i / 7) for i in range(1, 500)]
    large = parsed(players=players)
    store = EspnNumbers(tmp_path)
    for league in range(10):
        assert store.keep(1, str(league), parsed(), BEFORE, LINES)
    small = sum(kept.size for kept in store.files())
    store.max_account_bytes = small + 1
    assert [store.keep(1, str(n), large, BEFORE, LINES) for n in range(10)] == [True] + [False] * 9
    # In a full account a file can still give way to one of its own size.
    store.max_account_bytes = sum(kept.size for kept in store.files())
    assert store.keep(1, "0", large, BEFORE, LINES)
    store.max_account_bytes, store.max_bytes = 10**9, small + 1
    assert not store.keep(1, "5", large, BEFORE, LINES)


def test_one_account_cannot_fill_the_store(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path, max_account_bytes=1)
    assert store.keep(1, LEAGUE, parsed(), BEFORE, LINES)
    assert not store.keep(1, LEAGUE, parsed(season=2099), BEFORE, None)
    assert store.keep(2, LEAGUE, parsed(), BEFORE, LINES)


def test_the_last_week_of_the_season_is_kept(tmp_path: Path) -> None:
    assert EspnNumbers(tmp_path).keep(1, LEAGUE, parsed(period=18), BEFORE, LINES)


def test_a_full_disk_or_a_write_error_is_only_logged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert not EspnNumbers(tmp_path, min_free_bytes=10**18).keep(1, LEAGUE, parsed(), BEFORE, LINES)

    def fail(*_: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(espn_numbers, "write_gzip_atomic", fail)
    assert not EspnNumbers(tmp_path).keep(1, LEAGUE, parsed(), BEFORE, LINES)


def test_forgetting_an_account_leaves_the_others(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    store.keep(1, LEAGUE, parsed(), BEFORE, LINES)
    store.keep(12, LEAGUE, parsed(), BEFORE, LINES)
    assert store.forget(1) == 1
    assert store.forget(1) == 0
    assert store.count(12) == 1
    assert not (tmp_path / "1").exists()


def test_only_the_layouts_own_files_are_served(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path / "numbers")
    store.keep(1, LEAGUE, parsed(), BEFORE, LINES)
    (tmp_path / "secret.json.gz").write_bytes(b"x")
    (kept,) = store.files()
    assert store.path_of(kept.file) is not None
    missing = kept.file.replace("w05", "w06")
    outside = str(tmp_path / "secret.json.gz")
    for bad in ("../secret.json.gz", ".salt", missing, outside):
        assert store.path_of(bad) is None


def test_each_league_keeps_its_own_copy_without_its_id(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    assert store.keep(1, LEAGUE, parsed(average=1.0), BEFORE, LINES)
    assert store.keep(1, "222", parsed(average=2.0), BEFORE, LINES)
    # The same league later, after a restart: the same file.
    assert EspnNumbers(tmp_path).keep(1, LEAGUE, parsed(average=3.0), BEFORE, LINES)
    files = [kept.file for kept in store.files()]
    assert len(files) == 2
    assert not any(LEAGUE in name for name in files)
    averages = {read(tmp_path / name)["players"][0]["seasonPerGame"] for name in files}
    assert averages == {2.0, 3.0}


def test_the_league_tag_depends_on_the_stores_own_secret(tmp_path: Path) -> None:
    def tag(store: EspnNumbers) -> str:
        assert store.keep(1, LEAGUE, parsed(), BEFORE, LINES)
        (kept,) = store.files()
        return kept.file.split("/")[2]

    first = tag(EspnNumbers(tmp_path / "one"))
    assert tag(EspnNumbers(tmp_path / "two")) != first
    assert tag(EspnNumbers(tmp_path / "one")) == first  # after a restart


def test_an_older_extension_sends_no_scoring_rules(tmp_path: Path) -> None:
    body = snapshot()
    del body["scoringItems"]
    old = EspnWaiverSnapshot.model_validate(body)
    assert EspnNumbers(tmp_path).keep(1, LEAGUE, old, BEFORE, LINES)
    assert read(week_file(tmp_path))["scoringItems"] is None


# ------------------------------------------------------------------- through the app


class Schedule:
    """The week's games, without nflverse; the kickoff is always ahead."""

    def __init__(self) -> None:
        kickoff = datetime.now(UTC) + timedelta(days=2)
        self.lines = WeekLines({"A": Game(None, None, True, kickoff)}, kickoff)

    def now(self) -> datetime:
        return datetime.now(UTC)

    async def byes(self, season: int) -> None:
        return None

    async def week(self, season: int, week: int) -> WeekLines:
        return self.lines


def settings(tmp_path: Path) -> Settings:
    return Settings(
        environment="test",
        api_token=SecretStr("s3cret-token"),
        admin_token=SecretStr("a" * 44),
        accounts_db=tmp_path / "accounts.db",
        captures_dir=tmp_path / "data" / "captures",
        captures_min_free_mb=0,
    )


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    server = create_app(settings(tmp_path))
    schedule = Schedule()
    server.dependency_overrides[get_game_lines] = lambda: schedule
    return server


def new_account(path: Path) -> str:
    store = AccountStore(path)
    try:
        _, key = store.create("jake")
    finally:
        store.close()
    return key


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


URL = f"/api/v1/espn/leagues/{LEAGUE}/waivers"
ADMIN = "/api/v1/admin/espn-numbers"


def test_a_league_read_is_kept_listed_downloaded_and_deleted_with_the_account(
    app: FastAPI, tmp_path: Path
) -> None:
    with TestClient(app) as api:
        key = new_account(tmp_path / "accounts.db")
        assert api.post(URL, json=snapshot(), headers=bearer(key)).status_code == 200
        admin = bearer("a" * 44)
        listed = api.get(ADMIN, headers=admin).json()
        assert listed["total"] == 1
        file = listed["files"][0]["file"]
        assert (tmp_path / "espn-numbers" / file).is_file()
        got = api.get(f"{ADMIN}/file", params={"path": file}, headers=admin)
        assert got.status_code == 200
        assert hashlib.sha256(got.content).hexdigest() == listed["files"][0]["sha256"]
        text = gzip.decompress(got.content).decode()
        for private in ("Secret", "Some Player", LEAGUE, "teamId", "jake"):
            assert private not in text
        assert api.get(ADMIN, headers=bearer(key)).status_code in (401, 403)
        assert api.get(f"{ADMIN}/file", params={"path": "../x"}, headers=admin).status_code == 404
        deleted = api.request(
            "DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=bearer(key)
        )
        assert deleted.status_code == 200, deleted.text
        assert api.get(ADMIN, headers=admin).json()["total"] == 0


def test_a_write_error_never_fails_the_snapshot(
    app: FastAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(espn_numbers, "write_gzip_atomic", fail)
    with TestClient(app) as api:
        key = new_account(tmp_path / "accounts.db")
        assert api.post(URL, json=snapshot(), headers=bearer(key)).status_code == 200


def test_the_shared_token_keeps_nothing(app: FastAPI) -> None:
    """There is no account to delete the copy with."""
    with TestClient(app) as api:
        assert api.post(URL, json=snapshot(), headers=bearer("s3cret-token")).status_code == 200
        assert api.get(ADMIN, headers=bearer("a" * 44)).json()["total"] == 0


def test_the_account_page_counts_the_copies(app: FastAPI, tmp_path: Path) -> None:
    with TestClient(app) as api:
        key = new_account(tmp_path / "accounts.db")
        assert api.post(URL, json=snapshot(), headers=bearer(key)).status_code == 200
        kept = api.get("/api/v1/account", headers=bearer(key)).json()["kept"]
        label = app.state.account_data.label("espn-season-numbers")
        assert {"what": label, "count": 1} in kept


def test_with_captures_off_nothing_new_is_kept_and_deleting_still_deletes(tmp_path: Path) -> None:
    on = create_app(settings(tmp_path))
    on.dependency_overrides[get_game_lines] = Schedule
    with TestClient(on) as api:
        key = new_account(tmp_path / "accounts.db")
        assert api.post(URL, json=snapshot(), headers=bearer(key)).status_code == 200
    off = create_app(settings(tmp_path).model_copy(update={"captures_dir": None}))
    off.dependency_overrides[get_game_lines] = Schedule
    with TestClient(off) as api:
        admin = bearer("a" * 44)
        assert api.post(URL, json=snapshot(period=6), headers=bearer(key)).status_code == 200
        assert api.get(ADMIN, headers=admin).json()["total"] == 1
        deleted = api.request(
            "DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=bearer(key)
        )
        assert deleted.status_code == 200, deleted.text
        assert api.get(ADMIN, headers=admin).json()["total"] == 0


def test_the_disk_floor_comes_from_the_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    free = SimpleNamespace(free=200_000_000, total=5_000_000_000)
    monkeypatch.setattr("shutil.disk_usage", lambda _: free)
    server = create_app(settings(tmp_path).model_copy(update={"captures_min_free_mb": 300}))
    server.dependency_overrides[get_game_lines] = Schedule
    with TestClient(server) as api:
        key = new_account(tmp_path / "accounts.db")
        assert api.post(URL, json=snapshot(), headers=bearer(key)).status_code == 200
        assert api.get(ADMIN, headers=bearer("a" * 44)).json()["total"] == 0


def test_a_copy_written_while_the_account_is_deleted_does_not_stay(
    app: FastAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The read was let in before DELETE: the copy it writes afterwards is dropped by
    ``forget_if_deleted``, which must come after the write."""
    real = waivers_api.league_advice  # type: ignore[attr-defined]

    def delete_then_advise(*args: Any, **kwargs: Any) -> Any:
        account = app.state.accounts.accounts()[0]
        app.state.accounts.delete(account.name)
        app.state.account_data.forget(account.id)  # the delete's last drop
        return real(*args, **kwargs)

    monkeypatch.setattr(waivers_api, "league_advice", delete_then_advise)
    with TestClient(app) as api:
        key = new_account(tmp_path / "accounts.db")
        assert api.post(URL, json=snapshot(), headers=bearer(key)).status_code == 200
        assert api.get(ADMIN, headers=bearer("a" * 44)).json()["total"] == 0
