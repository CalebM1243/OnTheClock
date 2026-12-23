"""The dated copy of ESPN's draft list, average picks and projections (issue #761)."""

from __future__ import annotations

import gzip
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.accounts import AccountStore
from ontheclock.adapters.espn.schemas import EspnPlayer
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.waivers import espn_numbers
from ontheclock.waivers.espn_numbers import MIN_RANKED, EspnNumbers
from ontheclock.waivers.matchup import Game, WeekLines
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import espn_league, sleeper_players_payload

KICKOFF = datetime(2027, 9, 9, 0, 20, tzinfo=UTC)
DAY = datetime(2027, 8, 27, 15, 0, tzinfo=UTC)


def players(count: int = 300, **extra: Any) -> list[EspnPlayer]:
    return [
        EspnPlayer.model_validate(
            {
                "id": 1000 + i,
                "fullName": f"Secret Name {i}",
                "defaultPositionId": 1 + i % 4,
                "proTeamId": 3,
                "draftRanks": {"PPR": i + 1, "STANDARD": i + 2},
                "adp": 10.0 + i,
                "auctionAverage": 50.0 - i / 10,
                "auctionValues": {"PPR": 40.0},
                "seasonProjection": {"total": 250.5, "stats": {"53": 80.0}},
                **extra,
            }
        )
        for i in range(count)
    ]


def read(path: Path) -> dict[str, Any]:
    kept: dict[str, Any] = json.loads(gzip.decompress(path.read_bytes()))
    return kept


def one_file(root: Path) -> Path:
    (found,) = root.glob("1/2027/draft-lists/*.json.gz")
    return found


def test_two_reads_in_a_day_leave_the_later_one(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    assert store.keep_draft_list(1, 2027, players(adp=11.0), DAY, KICKOFF)
    assert store.keep_draft_list(1, 2027, players(adp=22.0), DAY + timedelta(hours=3), KICKOFF)
    assert len(store.files()) == 1
    assert one_file(tmp_path).name == "2027-08-27.json.gz"
    assert read(one_file(tmp_path))["players"][0]["averageDraftPosition"] == 22.0
    assert store.keep_draft_list(1, 2027, players(), DAY + timedelta(days=1), KICKOFF)
    assert len(store.files()) == 2


def test_the_file_holds_the_numbers_and_nothing_about_names(tmp_path: Path) -> None:
    assert EspnNumbers(tmp_path).keep_draft_list(1, 2027, players(), DAY, KICKOFF)
    kept = read(one_file(tmp_path))
    assert kept["season"] == 2027
    assert kept["takenAt"] == DAY.isoformat()
    assert kept["firstKickoff"] == KICKOFF.isoformat()
    assert kept["players"][0] == {
        "id": 1000,
        "position": "QB",
        "ranks": {"PPR": 1, "STANDARD": 2},
        "auctionValues": {"PPR": 40.0},
        "averageDraftPosition": 10.0,
        "averageAuctionPrice": 50.0,
        "seasonProjection": {"total": 250.5, "stats": {"53": 80.0}},
    }
    assert "Secret" not in gzip.decompress(one_file(tmp_path).read_bytes()).decode()


def test_an_older_extension_sends_ranks_only_and_the_rest_is_null(tmp_path: Path) -> None:
    old = [EspnPlayer.model_validate({"id": i, "draftRanks": {"PPR": i}}) for i in range(1, 301)]
    assert EspnNumbers(tmp_path).keep_draft_list(1, 2027, old, DAY, KICKOFF)
    first = read(one_file(tmp_path))["players"][0]
    assert first["ranks"] == {"PPR": 1}
    assert first["averageDraftPosition"] is None
    assert first["averageAuctionPrice"] is None
    assert first["auctionValues"] is None
    assert first["seasonProjection"] is None


def test_espns_170_for_everyone_is_stored_as_null(tmp_path: Path) -> None:
    assert EspnNumbers(tmp_path).keep_draft_list(1, 2027, players(adp=170.0), DAY, KICKOFF)
    kept = read(one_file(tmp_path))["players"]
    assert {p["averageDraftPosition"] for p in kept} == {None}


def test_odd_numbers_are_dropped_on_the_way_in() -> None:
    odd = EspnPlayer.model_validate(
        {
            "id": 1,
            "draftRanks": {"PPR": 1},
            "adp": "x",
            "auctionAverage": float("nan"),
            "auctionValues": {"PPR": -5, "bad kind": 3, "STANDARD": 12},
            "seasonProjection": {"total": "x", "stats": {"bad": 1, "53": float("inf")}},
        }
    )
    assert odd.adp is None
    assert odd.auction_average is None
    assert odd.auction_values == {"STANDARD": 12.0}
    assert odd.season_projection is None
    assert EspnPlayer.model_validate({"id": 2, "seasonProjection": [1]}).season_projection is None


def test_a_short_list_is_a_failed_read_and_is_not_kept(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    assert not store.keep_draft_list(1, 2027, players(MIN_RANKED - 1), DAY, KICKOFF)
    unranked = [EspnPlayer.model_validate({"id": i}) for i in range(500)]
    assert not store.keep_draft_list(1, 2027, unranked, DAY, KICKOFF)
    assert store.files() == []
    assert store.keep_draft_list(1, 2027, players(MIN_RANKED), DAY, KICKOFF)


def test_nothing_is_written_from_the_first_kickoff_on(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    assert not store.keep_draft_list(1, 2027, players(), KICKOFF, KICKOFF)
    assert not store.keep_draft_list(1, 2027, players(), KICKOFF + timedelta(days=30), KICKOFF)
    assert store.files() == []


def test_without_a_schedule_the_file_is_kept_with_a_null_kickoff(tmp_path: Path) -> None:
    assert EspnNumbers(tmp_path).keep_draft_list(1, 2027, players(), DAY, None)
    assert read(one_file(tmp_path))["firstKickoff"] is None


def test_an_implausible_season_is_refused(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    assert not store.keep_draft_list(1, 1999, players(), DAY, None)
    assert not store.keep_draft_list(1, 2099, players(), DAY, None)
    assert store.files() == []


def test_only_the_best_ranked_players_are_kept(tmp_path: Path) -> None:
    assert EspnNumbers(tmp_path).keep_draft_list(1, 2027, players(900), DAY, KICKOFF)
    kept = read(one_file(tmp_path))["players"]
    assert len(kept) == espn_numbers.MAX_LIST_PLAYERS
    assert kept[0]["id"] == 1000


def test_size_limits_hold(tmp_path: Path) -> None:
    # As for the weekly copies, a full store (or account) refuses new files, not the first.
    store = EspnNumbers(tmp_path / "a", max_bytes=1)
    assert store.keep_draft_list(1, 2027, players(), DAY, KICKOFF)
    assert not store.keep_draft_list(2, 2027, players(), DAY, KICKOFF)
    assert store.keep_draft_list(1, 2027, players(), DAY, KICKOFF)  # a replacement
    mine = EspnNumbers(tmp_path / "b", max_account_bytes=1)
    assert mine.keep_draft_list(1, 2027, players(), DAY, KICKOFF)
    assert not mine.keep_draft_list(1, 2027, players(), DAY + timedelta(days=1), KICKOFF)
    assert mine.keep_draft_list(2, 2027, players(), DAY, KICKOFF)
    floor = EspnNumbers(tmp_path / "c", min_free_bytes=10**18)
    assert not floor.keep_draft_list(1, 2027, players(), DAY, KICKOFF)


def test_an_account_keeps_at_most_forty_days(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    for day in range(espn_numbers.MAX_LISTS_PER_ACCOUNT):
        assert store.keep_draft_list(1, 2027, players(), DAY - timedelta(days=day + 1), KICKOFF)
    assert not store.keep_draft_list(1, 2027, players(), DAY, KICKOFF)
    # Today's earlier file can still be replaced.
    assert store.keep_draft_list(1, 2027, players(), DAY - timedelta(days=1), KICKOFF)
    assert store.keep_draft_list(2, 2027, players(), DAY, KICKOFF)


def test_a_write_error_is_only_logged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(espn_numbers, "write_gzip_atomic", fail)
    assert not EspnNumbers(tmp_path).keep_draft_list(1, 2027, players(), DAY, KICKOFF)


def test_off_keeps_nothing(tmp_path: Path) -> None:
    assert not EspnNumbers(tmp_path, keeping=False).keep_draft_list(
        1, 2027, players(), DAY, KICKOFF
    )


def test_listed_served_counted_and_forgotten_with_the_account(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    store.keep_draft_list(1, 2027, players(), DAY, KICKOFF)
    store.keep_draft_list(12, 2027, players(), DAY, KICKOFF)
    (kept, _) = store.files()
    assert kept.file == "1/2027/draft-lists/2027-08-27.json.gz"
    assert store.path_of(kept.file) is not None
    assert store.path_of("1/2027/draft-lists/../x.json.gz") is None
    assert store.path_of("1/2027/draft-lists/2027-8-27.json.gz") is None
    assert store.count(1) == 1
    assert store.forget(1) == 1
    assert store.count(12) == 1


# ------------------------------------------------------------------- through the app


class Schedule:
    asked: list[tuple[int, int]]

    def __init__(self, kickoff: datetime | None) -> None:
        self.kickoff = kickoff
        self.asked = []

    def now(self) -> datetime:
        return datetime.now(UTC)

    async def byes(self, season: int) -> None:
        return None

    async def week(self, season: int, week: int) -> WeekLines | None:
        self.asked.append((season, week))
        if self.kickoff is None:
            return None
        later = self.kickoff + timedelta(days=3)
        return WeekLines(
            {
                "LATE": Game(None, None, True, later),
                "FIRST": Game(None, None, False, self.kickoff),
            },
            self.kickoff,
        )


def settings(tmp_path: Path, **changes: Any) -> Settings:
    base = Settings(
        environment="test",
        api_token=SecretStr("s3cret-token"),
        admin_token=SecretStr("a" * 44),
        accounts_db=tmp_path / "accounts.db",
        captures_dir=tmp_path / "data" / "captures",
        captures_min_free_mb=0,
        api_requests_per_minute=100_000,
    )
    return Settings.model_validate({**base.model_dump(), **changes})


def api_with(tmp_path: Path, kickoff: datetime | None, **changes: Any) -> FastAPI:
    server = create_app(settings(tmp_path, **changes))
    server.state.game_lines = Schedule(kickoff)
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


def start_body(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "leagueId": "424242",
        "season": str(datetime.now(UTC).year),
        "league": espn_league(),
        "players": rows,
    }


def rows(count: int = 300, **extra: Any) -> list[dict[str, Any]]:
    return [
        {
            "id": 1000 + i,
            "fullName": f"Secret Name {i}",
            "defaultPositionId": 2,
            "draftRanks": {"PPR": i + 1},
            **extra,
        }
        for i in range(count)
    ]


ADMIN = "/api/v1/admin/espn-numbers"
FEEDS = "/api/v1/espn/feeds"


def test_starting_a_draft_keeps_the_list_and_deleting_the_account_removes_it(
    tmp_path: Path, fake_sleeper: FakeSleeperAPI
) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    soon = datetime.now(UTC) + timedelta(days=30)
    with TestClient(api_with(tmp_path, soon)) as api:
        key = new_account(tmp_path / "accounts.db")
        admin = bearer("a" * 44)
        body = start_body(rows(adp=33.3))
        assert api.post(FEEDS, json=body, headers=bearer(key)).status_code == 201
        listed = api.get(ADMIN, headers=admin).json()
        assert listed["total"] == 1
        file = listed["files"][0]["file"]
        assert "/draft-lists/" in file
        got = api.get(f"{ADMIN}/file", params={"path": file}, headers=admin)
        assert got.status_code == 200
        text = gzip.decompress(got.content).decode()
        assert json.loads(text)["players"][0]["averageDraftPosition"] == 33.3
        for private in ("Secret", "424242", "jake"):
            assert private not in text
        deleted = api.request(
            "DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=bearer(key)
        )
        assert deleted.status_code == 200, deleted.text
        assert api.get(ADMIN, headers=admin).json()["total"] == 0


def test_after_the_first_kickoff_or_with_the_shared_token_nothing_is_kept(
    tmp_path: Path, fake_sleeper: FakeSleeperAPI
) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    past = datetime.now(UTC) - timedelta(days=1)
    with TestClient(api_with(tmp_path, past)) as api:
        key = new_account(tmp_path / "accounts.db")
        assert api.post(FEEDS, json=start_body(rows()), headers=bearer(key)).status_code == 201
        assert api.get(ADMIN, headers=bearer("a" * 44)).json()["total"] == 0
    soon = datetime.now(UTC) + timedelta(days=30)
    with TestClient(api_with(tmp_path / "two", soon)) as api:
        shared = bearer("s3cret-token")
        assert api.post(FEEDS, json=start_body(rows()), headers=shared).status_code == 201
        assert api.get(ADMIN, headers=bearer("a" * 44)).json()["total"] == 0


def test_a_failing_save_or_schedule_never_fails_the_draft(
    tmp_path: Path, fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()

    def fail(*_: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(espn_numbers, "write_gzip_atomic", fail)
    soon = datetime.now(UTC) + timedelta(days=30)
    with TestClient(api_with(tmp_path, soon)) as api:
        key = new_account(tmp_path / "accounts.db")
        assert api.post(FEEDS, json=start_body(rows()), headers=bearer(key)).status_code == 201

    class Broken:
        async def week(self, season: int, week: int) -> None:
            raise RuntimeError("nflverse is down")

    server = create_app(settings(tmp_path / "three"))
    server.state.game_lines = Broken()
    with TestClient(server) as api:
        key = new_account(tmp_path / "three" / "accounts.db")
        assert api.post(FEEDS, json=start_body(rows()), headers=bearer(key)).status_code == 201


def test_an_unknown_schedule_still_keeps_the_list(
    tmp_path: Path, fake_sleeper: FakeSleeperAPI
) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    with TestClient(api_with(tmp_path, None)) as api:
        key = new_account(tmp_path / "accounts.db")
        assert api.post(FEEDS, json=start_body(rows()), headers=bearer(key)).status_code == 201
        assert api.get(ADMIN, headers=bearer("a" * 44)).json()["total"] == 1


# ------------------------------------------------------- findings of the review of PR 793


def test_a_poorer_read_the_same_day_never_replaces_a_fuller_one(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    ranks_only = [
        EspnPlayer.model_validate({"id": i, "draftRanks": {"PPR": i}}) for i in range(1, 301)
    ]
    assert store.keep_draft_list(1, 2027, players(adp=11.0), DAY, KICKOFF)
    assert not store.keep_draft_list(1, 2027, ranks_only, DAY + timedelta(hours=3), KICKOFF)
    assert read(one_file(tmp_path))["players"][0]["averageDraftPosition"] == 11.0
    # Lacking only one kind (the projection) is also poorer.
    no_projection = players(adp=12.0, seasonProjection=None)
    assert not store.keep_draft_list(1, 2027, no_projection, DAY + timedelta(hours=4), KICKOFF)
    assert read(one_file(tmp_path))["players"][0]["seasonProjection"] is not None
    # A read at least as full replaces it; so does one with more kinds.
    assert store.keep_draft_list(1, 2027, players(adp=13.0), DAY + timedelta(hours=5), KICKOFF)
    assert read(one_file(tmp_path))["players"][0]["averageDraftPosition"] == 13.0


def test_a_fuller_read_replaces_a_poorer_one(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    ranks_only = [
        EspnPlayer.model_validate({"id": i, "draftRanks": {"PPR": i}}) for i in range(1, 301)
    ]
    assert store.keep_draft_list(1, 2027, ranks_only, DAY, KICKOFF)
    assert store.keep_draft_list(1, 2027, players(adp=21.0), DAY + timedelta(hours=1), KICKOFF)
    assert read(one_file(tmp_path))["players"][0]["averageDraftPosition"] == 21.0


def test_an_unreadable_file_is_replaced(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    assert store.keep_draft_list(1, 2027, players(), DAY, KICKOFF)
    one_file(tmp_path).write_bytes(b"not gzip")
    assert store.keep_draft_list(1, 2027, players(), DAY, KICKOFF)
    assert read(one_file(tmp_path))["season"] == 2027


def test_with_more_than_the_most_the_best_ranked_are_kept_not_the_lowest_ids(
    tmp_path: Path,
) -> None:
    rows = [
        EspnPlayer.model_validate({"id": 5000 - i, "draftRanks": {"PPR": i + 1}})
        for i in range(900)
    ]
    assert EspnNumbers(tmp_path).keep_draft_list(1, 2027, rows, DAY, KICKOFF)
    kept = read(one_file(tmp_path))["players"]
    assert [p["id"] for p in kept[:2]] == [5000, 4999]
    assert min(p["id"] for p in kept) == 5000 - (espn_numbers.MAX_LIST_PLAYERS - 1)


def test_next_year_is_accepted_and_the_one_after_is_not(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    assert store.keep_draft_list(1, 2028, players(), DAY, None)  # read in 2027
    assert not store.keep_draft_list(1, 2029, players(), DAY, None)


def test_the_file_is_named_by_the_utc_day(tmp_path: Path) -> None:
    from datetime import timezone

    late_evening = datetime(2027, 8, 26, 22, 30, tzinfo=timezone(timedelta(hours=-5)))
    assert EspnNumbers(tmp_path).keep_draft_list(1, 2027, players(), late_evening, KICKOFF)
    assert one_file(tmp_path).name == "2027-08-27.json.gz"


def test_the_limit_of_forty_counts_every_season(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    for day in range(20):
        assert store.keep_draft_list(1, 2026, players(), DAY - timedelta(days=day + 1), None)
    for day in range(20):
        assert store.keep_draft_list(1, 2027, players(), DAY - timedelta(days=day + 1), None)
    assert not store.keep_draft_list(1, 2027, players(), DAY, None)
    assert not store.keep_draft_list(1, 2026, players(), DAY, None)


def test_odd_numbers_and_stat_ids_are_dropped() -> None:
    odd = EspnPlayer.model_validate(
        {
            "id": 1,
            "adp": True,
            "auctionAverage": float("inf"),
            "auctionValues": {"PPR": float("nan"), "STANDARD": True},
            "seasonProjection": {"total": True, "stats": {"12abc": 1, "53": float("nan"), "42": 7}},
        }
    )
    assert odd.adp is None
    assert odd.auction_average is None
    assert odd.auction_values == {}
    assert odd.season_projection == {"total": None, "stats": {"42": 7.0}}


def test_a_projection_with_only_a_total_or_only_a_line_is_kept_and_a_long_line_whole() -> None:
    total = EspnPlayer.model_validate({"id": 1, "seasonProjection": {"total": 200}})
    assert total.season_projection == {"total": 200.0, "stats": {}}
    line = {str(i): float(i) for i in range(1, 31)}
    only_line = EspnPlayer.model_validate({"id": 2, "seasonProjection": {"stats": line}})
    assert only_line.season_projection == {"total": None, "stats": line}


def test_the_first_kickoff_is_the_earliest_game_of_week_one(
    tmp_path: Path, fake_sleeper: FakeSleeperAPI
) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    soon = datetime.now(UTC) + timedelta(days=30)
    server = api_with(tmp_path, soon)
    with TestClient(server) as api:
        key = new_account(tmp_path / "accounts.db")
        assert api.post(FEEDS, json=start_body(rows()), headers=bearer(key)).status_code == 201
        admin = bearer("a" * 44)
        file = api.get(ADMIN, headers=admin).json()["files"][0]["file"]
        got = api.get(f"{ADMIN}/file", params={"path": file}, headers=admin)
        kept = json.loads(gzip.decompress(got.content))
        assert datetime.fromisoformat(kept["firstKickoff"]) == soon
    assert (datetime.now(UTC).year, 1) in server.state.game_lines.asked


def test_a_list_saved_while_the_account_is_deleted_does_not_stay(
    tmp_path: Path, fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    soon = datetime.now(UTC) + timedelta(days=30)
    server = api_with(tmp_path, soon)
    real = EspnNumbers.keep_draft_list

    def delete_then_keep(self: EspnNumbers, *args: Any) -> bool:
        account = server.state.accounts.accounts()[0]
        server.state.accounts.delete(account.name)
        server.state.account_data.forget(account.id)  # the delete's last drop
        return real(self, *args)

    monkeypatch.setattr(EspnNumbers, "keep_draft_list", delete_then_keep)
    with TestClient(server) as api:
        key = new_account(tmp_path / "accounts.db")
        assert api.post(FEEDS, json=start_body(rows()), headers=bearer(key)).status_code == 201
        assert api.get(ADMIN, headers=bearer("a" * 44)).json()["total"] == 0
