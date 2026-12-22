"""Sleeper's projections and player list kept on disk: a restart, an outage and a
half-written or damaged file."""

from __future__ import annotations

import asyncio
import gzip
import logging
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.config import Settings
from ontheclock.domain.enums import Platform
from ontheclock.main import create_app
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sessions.advice import (
    AdviceService,
    ProjectionStore,
    ProjectionsUnavailableError,
)
from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList
from ontheclock.sessions.kept import KeptCopies
from tests.espn_helpers import sleeper_players_payload
from tests.unit.test_sessions_advice import (
    QUICK,
    Clock,
    Followed,
    Odds,
    Sleeper,
    made_up_rows,
    unprojected,
)

DECEMBER = date(2027, 12, 1)  # 2027 is being played, 2028 is next
NOW = datetime.now(UTC)
SMALL = PlayerListLimits(min_players=0)  # the made-up list is a few players


def keep(folder: Path, season: str = "2027", days_ago: int = 0) -> KeptCopies:
    copies = KeptCopies(folder)
    copies.save_projections(season, made_up_rows(), NOW - timedelta(days=days_ago))
    return copies


def service_on(store: ProjectionStore, day: date) -> AdviceService:
    return AdviceService(store, Odds().service, QUICK, today=lambda: day)


def down() -> Sleeper:
    sleeper = Sleeper()
    sleeper.error = RuntimeError("503")
    return sleeper


async def settle(store: ProjectionStore) -> None:
    await asyncio.gather(*store._reading.values(), return_exceptions=True)
    await asyncio.gather(*store._saving)


def test_rows_come_back_as_they_were(tmp_path: Path) -> None:
    rows = STAT_ROWS.validate_python(
        [
            {
                "player_id": "DET",
                "stats": {"pts_std": 1.5, "sack": 40},
                "player": {
                    "position": "DEF",
                    "fantasy_positions": ["DEF"],
                    "injury_status": "Out",
                    "years_exp": 0,
                    "metadata": {"rookie_year": "2027"},
                },
                "team": "DET",
                "week": None,
                "updated_at": 1_800_000_000_000,
            },
            {"player_id": "7"},
        ]
    )
    copies = KeptCopies(tmp_path)
    copies.save_projections("2027", rows, NOW)
    assert copies.load_projections("2027") == (tuple(rows), NOW)


def test_only_the_newest_two_seasons_are_kept(tmp_path: Path) -> None:
    copies = KeptCopies(tmp_path)
    for season in ("2026", "2027", "2028", "2025"):
        copies.save_projections(season, made_up_rows(), NOW)
    assert copies.seasons() == ["2027", "2028"]
    assert not list(tmp_path.glob("*.part"))


@pytest.mark.parametrize(
    "damaged",
    [
        b"not gzip",
        gzip.compress(b'{"fetchedAt": "2027-01-01T00:00:00+00:00"', mtime=0),
        gzip.compress(b'{"fetchedAt": "2027-01-01T00:00:00+00:00", "data": [{}]}', mtime=0),
        gzip.compress(b'{"fetchedAt": "2027-01-01T00:00:00", "data": []}', mtime=0),
        gzip.compress(b'{"data": []}' * 50, mtime=0)[:20],
    ],
)
def test_a_damaged_file_is_ignored_with_one_line(
    tmp_path: Path, damaged: bytes, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "projections-2027.json.gz").write_bytes(damaged)
    (tmp_path / "players.json.gz").write_bytes(damaged)
    copies = KeptCopies(tmp_path)
    with caplog.at_level(logging.WARNING):
        assert copies.load_projections("2027") is None
        assert len(caplog.records) == 1
        assert copies.load_players() is None
        assert len(caplog.records) == 2


def test_no_folder_and_a_missing_file_are_quiet(tmp_path: Path) -> None:
    for folder in (None, tmp_path / "not-there"):
        copies = KeptCopies(folder)
        copies.clear_unfinished()
        assert copies.seasons() == []
        assert copies.load_projections("2027") is None
        assert copies.load_players() is None
    KeptCopies(None).save_projections("2027", made_up_rows(), NOW)


async def test_a_full_disk_fails_neither_the_read_nor_the_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def full(*_: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("ontheclock.sessions.kept.os.fsync", full)
    store = ProjectionStore(Sleeper().fetch, kept=KeptCopies(tmp_path))
    assert (await store.payload("2027")).rows
    await settle(store)
    await store.close()
    assert KeptCopies(tmp_path).seasons() == []
    assert await asyncio.to_thread(os.listdir, tmp_path) == []
    assert "could not keep" in caplog.text


async def test_a_good_read_is_saved_and_an_unprojected_one_is_not(tmp_path: Path) -> None:
    sleeper = Sleeper()
    store = ProjectionStore(sleeper.fetch, kept=KeptCopies(tmp_path))
    await store.payload("2027")
    await settle(store)
    sleeper.rows = unprojected("2028")
    await store.payload("2028")
    await settle(store)
    assert KeptCopies(tmp_path).seasons() == ["2027"]


async def test_after_a_restart_with_sleeper_down_there_is_advice_at_once(tmp_path: Path) -> None:
    keep(tmp_path, days_ago=3)
    sleeper = down()
    store = ProjectionStore(sleeper.fetch, kept=KeptCopies(tmp_path))
    store.load_kept(DECEMBER)
    service = service_on(store, DECEMBER)
    served = await service.advice(Followed(platform=Platform.SLEEPER).session, "m1")
    assert served.projections.season == "2027"
    assert served.projections.stands_in_for is None
    assert not served.projections.unread
    assert served.projections.days_old == 3
    await settle(store)
    assert sleeper.calls == ["2027"]  # one read in the background, and then a rest
    await store.payload("2027")
    assert sleeper.calls == ["2027"]
    await service.close()


async def test_the_fresh_read_replaces_the_saved_copy_without_being_waited_for(
    tmp_path: Path,
) -> None:
    keep(tmp_path, days_ago=3)
    sleeper = Sleeper()
    sleeper.gate.clear()
    store = ProjectionStore(sleeper.fetch, kept=KeptCopies(tmp_path))
    store.load_kept(DECEMBER)
    old = await store.payload("2027")
    assert old.saved_copy
    sleeper.gate.set()
    await settle(store)
    new = await store.payload("2027")
    assert not new.saved_copy
    assert new.stamp > old.stamp
    saved = KeptCopies(tmp_path).load_projections("2027")
    assert saved is not None
    assert saved[1] == new.fetched
    await store.close()


async def test_seasons_nobody_can_ask_about_are_not_loaded(tmp_path: Path) -> None:
    keep(tmp_path, "2020")
    store = ProjectionStore(down().fetch, kept=KeptCopies(tmp_path))
    store.load_kept(DECEMBER)
    assert not store._payloads
    assert not store._reading


async def test_an_answer_with_far_fewer_players_is_a_failed_read(tmp_path: Path) -> None:
    keep(tmp_path)
    sleeper = Sleeper()
    sleeper.rows = made_up_rows(10)
    store = ProjectionStore(sleeper.fetch, kept=KeptCopies(tmp_path))
    store.load_kept(DECEMBER)
    await settle(store)
    assert len((await store.payload("2027")).rows) == len(made_up_rows())
    saved = KeptCopies(tmp_path).load_projections("2027")
    assert saved is not None
    assert len(saved[0]) == len(made_up_rows())
    await store.close()


class Flaky(Sleeper):
    """Fails for the seasons in ``down``."""

    def __init__(self, *down: str) -> None:
        super().__init__()
        self.down = set(down)

    async def fetch(self, season: str) -> Any:
        self.calls.append(season)
        if season in self.down:
            raise RuntimeError("503")
        return made_up_rows(season=season)


async def test_one_failed_read_uses_the_saved_copy_not_last_years(tmp_path: Path) -> None:
    keep(tmp_path, "2027")
    sleeper = Flaky("2027")
    clock = Clock()
    store = ProjectionStore(sleeper.fetch, kept=KeptCopies(tmp_path), clock=clock)
    store.load_kept(date(2027, 5, 1))  # spring: 2026 could stand in
    service = service_on(store, date(2027, 5, 1))
    for _ in range(3):
        served = await service.advice(Followed().session, "m1")
        assert served.projections.season == "2027"
        assert served.projections.stands_in_for is None
        clock.now += 61
    await service.close()


async def test_with_no_copy_last_years_stands_in_and_says_why() -> None:
    sleeper = Flaky("2027")
    service = service_on(ProjectionStore(sleeper.fetch), date(2027, 5, 1))
    served = await service.advice(Followed().session, "m1")
    assert served.projections.season == "2026"
    assert served.projections.stands_in_for == "2027"
    assert served.projections.unread
    sleeper.down.clear()
    await service.close()


async def test_a_season_not_out_yet_is_not_called_unread() -> None:
    class Spring(Flaky):
        async def fetch(self, season: str) -> Any:
            return unprojected(season) if season == "2027" else await super().fetch(season)

    service = service_on(ProjectionStore(Spring().fetch), date(2027, 5, 1))
    served = await service.advice(Followed().session, "m1")
    assert served.projections.stands_in_for == "2027"
    assert not served.projections.unread
    assert served.projections.days_old is None
    await service.close()


async def test_unread_with_nothing_to_stand_in_asks_to_try_again() -> None:
    class Empty(Flaky):
        async def fetch(self, season: str) -> Any:
            return [] if season == "2026" else await super().fetch(season)

    service = service_on(ProjectionStore(Empty("2027").fetch), date(2027, 5, 1))
    with pytest.raises(ProjectionsUnavailableError, match="could not be read"):
        await service.advice(Followed().session, "m1")
    assert not issubclass(ProjectionsUnavailableError, AdviceUnavailableError)
    await service.close()


async def test_the_player_list_is_saved_and_used_at_once_after_a_restart(tmp_path: Path) -> None:
    async def good() -> Any:
        return sleeper_players_payload()

    first = SleeperPlayerList(good, SMALL, kept=KeptCopies(tmp_path))
    read = await first.index()
    assert read is not None
    await first.close()

    release = asyncio.Event()

    async def hanging() -> Any:
        await asyncio.wait_for(release.wait(), 10)
        return {}  # far fewer players than the copy: a failed read

    second = SleeperPlayerList(hanging, SMALL, kept=KeptCopies(tmp_path))
    second.load_kept()
    async with asyncio.timeout(1):
        saved = await second.index()
    assert saved is not None
    assert saved.players == read.players
    release.set()
    await asyncio.gather(second._reading or asyncio.sleep(0), return_exceptions=True)
    assert await second.index() is saved
    await second.close()


async def test_a_list_switched_off_loads_nothing(tmp_path: Path) -> None:
    players = SleeperPlayerList(None, kept=KeptCopies(tmp_path))
    players.load_kept()
    assert await players.index() is None


async def test_the_server_loads_the_copies_at_start(tmp_path: Path) -> None:
    season = str(NOW.year if NOW.month >= 3 else NOW.year - 1)
    keep(tmp_path, season)

    async def good() -> Any:
        return sleeper_players_payload()

    listed = SleeperPlayerList(good, SMALL, kept=KeptCopies(tmp_path))
    await listed.index()
    await listed.close()
    (tmp_path / "left.part").write_bytes(b"half")
    settings = Settings(
        environment="test",
        advice_projections="sleeper",
        kept_dir=tmp_path,
        sleeper_base_url="http://127.0.0.1:9/v1",
        sleeper_projections_url="http://127.0.0.1:9",
        sleeper_retry_backoff_seconds=0,
    )
    app = create_app(settings)
    async with asyncio.timeout(30), app.router.lifespan_context(app):
        payload = await app.state.projections.payload(season)
        assert payload.saved_copy
        assert app.state.sleeper_players.index_now() is not None
    assert not (tmp_path / "left.part").exists()


async def test_the_next_season_does_not_push_this_ones_good_copy_out() -> None:
    sleeper = Flaky()
    clock = Clock()
    store = ProjectionStore(sleeper.fetch, clock=clock)
    for season in ("2026", "2027", "2028"):
        await store.payload(season)
    sleeper.down = {"2027"}
    clock.now += 7 * 3600
    assert (await store.payload("2027")).season == "2027"
    await store.close()


async def test_in_spring_last_years_copy_alone_is_taken_up(tmp_path: Path) -> None:
    keep(tmp_path, "2026")
    store = ProjectionStore(down().fetch, kept=KeptCopies(tmp_path))
    store.load_kept(date(2027, 5, 1))
    assert (await store.payload("2026")).saved_copy
    await store.close()


@pytest.mark.parametrize(("players", "taken"), [(20, True), (19, False)])
async def test_half_the_players_is_still_a_good_read(players: int, taken: bool) -> None:
    sleeper = Sleeper()
    clock = Clock()
    store = ProjectionStore(sleeper.fetch, clock=clock)
    await store.payload("2027")
    sleeper.rows = made_up_rows(players)
    clock.now += 7 * 3600
    assert len((await store.payload("2027")).rows) == (players if taken else len(made_up_rows()))
    await store.close()


@pytest.mark.parametrize(("players", "saved"), [(10, True), (9, False)])
async def test_a_season_counts_as_projected_from_ten_players(
    tmp_path: Path, players: int, saved: bool
) -> None:
    sleeper = Sleeper()
    sleeper.rows = made_up_rows(players)
    clock = Clock()
    store = ProjectionStore(sleeper.fetch, kept=KeptCopies(tmp_path), clock=clock)
    await store.payload("2027")
    await settle(store)
    assert bool(KeptCopies(tmp_path).seasons()) is saved
    sleeper.rows = made_up_rows(1)
    clock.now += 7 * 3600
    # Only a projected copy is something a small answer is measured against.
    assert len((await store.payload("2027")).rows) == (players if saved else 1)
    await store.close()


async def test_a_copy_exactly_a_day_old_says_so(tmp_path: Path) -> None:
    keep(tmp_path, days_ago=1)
    store = ProjectionStore(down().fetch, kept=KeptCopies(tmp_path))
    store.load_kept(DECEMBER)
    service = service_on(store, DECEMBER)
    served = await service.advice(Followed(platform=Platform.SLEEPER).session, "m1")
    assert served.projections.days_old == 1
    await service.close()
