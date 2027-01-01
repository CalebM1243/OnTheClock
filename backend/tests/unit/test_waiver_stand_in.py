"""The stand-in for Sleeper's weekly numbers, and when the waiver service uses it."""

from __future__ import annotations

import asyncio
import shutil
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.accounts import Account
from ontheclock.adapters.errors import PlatformUnavailableError
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.api.security import Caller
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.features import STAND_IN, Features, feature_on
from ontheclock.waivers import stand_in as stand_in_module
from ontheclock.waivers.live_form import LiveForm
from ontheclock.waivers.own_week import UnavailableError
from ontheclock.waivers.own_week.data import Inputs
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.stand_in import (
    MIN_PROJECTED,
    Listed,
    Mode,
    StandIn,
    Week,
    listed_players,
    live_week,
    nfl_season,
    projected,
)
from tests.own_week_helpers import PLAYERS, inputs, sleeper

WEEK = 7
SEASON = "2025"
READ = datetime(2025, 10, 14, tzinfo=UTC)


def _entry(position: str, team: str, injury: str | None = None) -> dict[str, Any]:
    return {
        "first_name": "A",
        "last_name": "Player",
        "position": position,
        "team": team,
        "injury_status": injury,
    }


LISTED = {sleeper(p): _entry(position, team) for p, (team, position, _) in PLAYERS.items()} | {
    "k1": _entry("K", "AAA"),
}
SEASON_ROWS = [
    {
        "player_id": pid,
        "stats": {"pts_std": 170.0, "pts_ppr": 170.0, "pts_half_ppr": 170.0},
        "player": {"position": e["position"], "team": e["team"]},
    }
    for pid, e in LISTED.items()
]


def _week_rows(count: int) -> list[dict[str, Any]]:
    return [
        {"player_id": str(i), "stats": {"pts_std": 5.0}, "player": {"position": "RB"}}
        for i in range(count)
    ]


def _parsed(rows: list[dict[str, Any]]) -> list[SleeperStatRow]:
    return [SleeperStatRow.model_validate(r) for r in rows]


class _Client:
    def __init__(self) -> None:
        self.week_rows: list[dict[str, Any]] | None = _week_rows(MIN_PROJECTED)
        self.players: Any = LISTED
        self.season_down = False
        self.week_calls = 0
        self.player_calls = 0

    async def get_week_projections(self, season: str, week: int) -> Any:
        self.week_calls += 1
        if self.week_rows is None:
            raise PlatformUnavailableError("down")
        return _parsed(self.week_rows)

    async def get_season_projections(self, season: str) -> Any:
        if self.season_down:
            raise PlatformUnavailableError("down")
        return _parsed(SEASON_ROWS)

    async def get_week_stats(self, season: str, week: int, *, fresh: bool = False) -> Any:
        return _parsed(
            [
                {
                    "player_id": sleeper("r1"),
                    "stats": {"pts_std": 12.0, "gp": 1.0},
                    "player": {"position": "RB", "team": "AAA"},
                }
            ]
        )

    async def get_raw_players(self, fields: frozenset[str] | None = None) -> Any:
        self.player_calls += 1
        if self.players is None:
            raise PlatformUnavailableError("down")
        return self.players


class _Store:
    def __init__(self, data: Callable[[], Inputs] = inputs) -> None:
        self.data = data
        self.loads = 0
        self.failed: list[str] = []

    def load(self, season: int) -> Inputs:
        self.loads += 1
        return self.data()

    def fetched_at(self, season: int) -> datetime:
        return READ

    def refresh(self, season: int) -> list[str]:
        return self.failed


def _no_files() -> Inputs:
    raise UnavailableError("nothing fetched yet")


def _stand_in(
    tmp_path: Path,
    client: _Client,
    *,
    mode: Mode = "auto",
    store: _Store | None = None,
) -> StandIn:
    return StandIn(
        tmp_path,
        client,  # type: ignore[arg-type]
        mode=mode,
        store=store or _Store(),  # type: ignore[arg-type]
        today=lambda: date(2025, 10, 15),
    )


def _service(client: _Client, stand_in: StandIn | None) -> WaiverService:
    return WaiverService(client, in_season_form=False, stand_in=stand_in)  # type: ignore[arg-type]


def _ask(service: WaiverService, *, owner: bool = True) -> tuple[Any, ...]:
    return asyncio.run(service.league_players({}, SEASON, WEEK, owner=owner))


# ------------------------------------------------------------- when it is used


def test_with_sleeper_working_nothing_changes(tmp_path: Path) -> None:
    client = _Client()
    plain = _ask(_service(client, None))
    with_stand_in = _ask(_service(client, _stand_in(tmp_path, client)))
    assert with_stand_in[0] == plain[0]
    assert with_stand_in[4] == plain[4] == "sleeper"
    assert client.player_calls == 0


@pytest.mark.parametrize("rows", [None, _week_rows(MIN_PROJECTED - 1)])
def test_a_broken_week_is_stood_in_for_the_owner(
    tmp_path: Path, rows: list[dict[str, Any]] | None
) -> None:
    client = _Client()
    client.week_rows = rows
    players, read_at, _, _, source = _ask(_service(client, _stand_in(tmp_path, client)))
    assert (source, read_at) == ("own", READ)
    assert players[sleeper("r1")].this_week > 0
    # A kicker is not forecast: the season estimate.
    assert players["k1"].this_week == pytest.approx(10.0)


@pytest.mark.parametrize("down", [False, True])
def test_only_sleepers_numbers_are_mixed_into_later_weeks(tmp_path: Path, down: bool) -> None:
    client = _Client()
    pid = sleeper("r1")
    mine = {"player_id": pid, "stats": {"pts_std": 30.0}, "player": {"position": "RB"}}
    client.week_rows = None if down else [*_week_rows(MIN_PROJECTED), mine]
    service = WaiverService(client, stand_in=_stand_in(tmp_path, client))  # type: ignore[arg-type]
    players, _, outlook, *_ = _ask(service)
    assert isinstance(outlook, LiveForm)
    assert players[pid].this_week > 0
    no_mix = replace(outlook, mix_this_week=False).per_game(pid, WEEK + 1)
    assert (outlook.per_game(pid, WEEK + 1) == pytest.approx(no_mix)) is down


def test_nobody_else_gets_the_stand_in(tmp_path: Path) -> None:
    client = _Client()
    client.week_rows = None
    stand_in = _stand_in(tmp_path, client)
    with pytest.raises(PlatformUnavailableError):
        _ask(_service(client, stand_in), owner=False)
    assert client.player_calls == 0


def test_mode_sleeper_never_stands_in(tmp_path: Path) -> None:
    client = _Client()
    client.week_rows = None
    with pytest.raises(PlatformUnavailableError):
        _ask(_service(client, _stand_in(tmp_path, client, mode="sleeper")))


def test_mode_own_does_not_read_sleepers_week(tmp_path: Path) -> None:
    client = _Client()
    assert _ask(_service(client, _stand_in(tmp_path, client, mode="own")))[4] == "own"
    assert client.week_calls == 0


def test_without_the_files_everyone_gets_form(tmp_path: Path) -> None:
    client = _Client()
    client.week_rows = None
    stand_in = _stand_in(tmp_path, client, store=_Store(_no_files))
    players, read_at, _, _, source = _ask(_service(client, stand_in))
    assert (source, read_at) == ("form", None)
    assert players[sleeper("r1")].this_week == pytest.approx(10.0)


def test_without_a_player_list_the_failure_shows(tmp_path: Path) -> None:
    client = _Client()
    client.week_rows = None
    client.players = None
    with pytest.raises(PlatformUnavailableError):
        _ask(_service(client, _stand_in(tmp_path, client)))


def test_without_season_projections_the_failure_shows(tmp_path: Path) -> None:
    client = _Client()
    client.week_rows = None
    client.season_down = True
    with pytest.raises(PlatformUnavailableError):
        _ask(_service(client, _stand_in(tmp_path, client)))


def test_season_rows_saved_on_disk_serve_the_owner(tmp_path: Path) -> None:
    client = _Client()
    client.season_down = True
    stand_in = _stand_in(tmp_path, client)
    saved = [SleeperStatRow(player_id="k1", stats={"pts_std": 1.0})]

    async def kept(season: str) -> list[SleeperStatRow]:
        return saved

    stand_in.kept_season_rows = kept  # type: ignore[method-assign]
    service = _service(client, stand_in)
    assert asyncio.run(service.season_rows(SEASON, owner=True)) == saved
    with pytest.raises(PlatformUnavailableError):
        asyncio.run(service.season_rows(SEASON))


# -------------------------------------------------------------- the stand-in


def test_the_week_is_built_once(tmp_path: Path) -> None:
    client, store = _Client(), _Store()
    stand_in = _stand_in(tmp_path, client, store=store)

    async def run() -> None:
        first = await stand_in.week(SEASON, WEEK)
        assert await stand_in.week(SEASON, WEEK) is first
        other = await stand_in.week(SEASON, WEEK - 1)
        assert other is not first

    asyncio.run(run())
    assert (store.loads, client.player_calls) == (1, 1)


def test_a_slow_read_of_the_files_does_not_hold_the_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def slow() -> Inputs:
        time.sleep(0.3)
        return inputs()

    monkeypatch.setattr(stand_in_module, "LOAD_WAIT_SECONDS", 0.02)
    client, store = _Client(), _Store(slow)
    stand_in = _stand_in(tmp_path, client, store=store)

    async def run() -> None:
        first = await stand_in.week(SEASON, WEEK)
        assert first is not None
        assert first.source == "form"
        await asyncio.sleep(0.5)
        second = await stand_in.week(SEASON, WEEK)
        assert second is not None
        assert second.source == "own"

    asyncio.run(run())
    assert store.loads == 1  # the slow read went on; nothing started a second


def test_a_refresh_says_when_something_failed_and_never_raises(tmp_path: Path) -> None:
    store = _Store()
    stand_in = _stand_in(tmp_path, _Client(), store=store)
    assert stand_in.refresh()
    store.failed = ["snap counts"]
    assert not stand_in.refresh()

    def broken(season: int) -> list[str]:
        raise OSError("disk")

    store.refresh = broken  # type: ignore[method-assign]
    assert not stand_in.refresh()


def test_nothing_is_fetched_onto_a_nearly_full_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(stand_in_module, "MIN_FREE_BYTES", 2**62)
    store = _Store()
    store.refresh = lambda season: pytest.fail("fetched")  # type: ignore[method-assign]
    assert not _stand_in(tmp_path, _Client(), store=store).refresh()


def test_nothing_is_fetched_in_the_spring(tmp_path: Path) -> None:
    stand_in = StandIn(
        tmp_path,
        _Client(),  # type: ignore[arg-type]
        today=lambda: date(2026, 5, 1),
    )
    assert stand_in.refresh()
    assert list(tmp_path.iterdir()) == []


def test_the_thread_starts_once_and_stops(tmp_path: Path) -> None:
    stand_in = _stand_in(tmp_path, _Client())
    stand_in.start()
    thread = stand_in._thread
    assert thread is not None
    stand_in.start()
    assert stand_in._thread is thread
    stand_in.stop()
    thread.join(5)
    assert not thread.is_alive()


def test_live_week_byes_tags_and_scoring() -> None:
    week = Week(
        SEASON,
        WEEK,
        {
            "out": Listed("out", "O", Position.K, "AAA", "Out"),
            "bye": Listed("bye", "B", Position.RB, "CCC"),
            "fit": Listed("fit", "F", Position.DEF, "AAA"),
        },
        forecast=None,
        byes={"CCC": WEEK},
        playing=frozenset({"AAA"}),
        read_at=None,
    )
    made = live_week(week, [], {}, lambda _: 8.0, lambda _: 8.0)
    assert {p: made[p].this_week for p in made} == {"out": 0.0, "bye": 0.0, "fit": 8.0}
    assert made["bye"].bye_week == WEEK
    assert [r.player_id for r in week.playing_rows()] == ["AAA"]


def test_listed_players_skips_what_it_cannot_use() -> None:
    made = listed_players(
        {
            "1": _entry("RB", "AAA") | {"team": "KC"},
            "2": _entry("LB", "KC"),
            "3": _entry("WR", "KC") | {"team": None},
            "4": "nonsense",
        }
    )
    assert list(made) == ["1"]
    assert listed_players([1, 2]) == {}


def test_counting_projected_players_and_the_season() -> None:
    assert projected(_parsed(_week_rows(3))) == 3
    assert projected([SleeperStatRow(player_id="x", stats={})]) == 0
    assert nfl_season(date(2026, 8, 1)) == 2026
    assert nfl_season(date(2027, 1, 5)) == 2026
    assert nfl_season(date(2027, 4, 1)) is None


# ------------------------------------------------------------- who is the owner


def _account(number: int, email: str) -> Account:
    return Account(number, f"a{number}", "otc_xxxx", datetime(2026, 1, 1, tzinfo=UTC), email=email)


@pytest.mark.parametrize(
    ("caller", "owner"),
    [
        (None, False),
        (Caller("ip"), True),  # the shared token, or a local server with no keys
        (Caller("account:1", account=_account(1, "me@example.com")), True),
        (Caller("account:2", account=_account(2, "friend@example.com")), False),
    ],
)
def test_only_the_operator_is_the_owner(caller: Caller | None, owner: bool) -> None:
    settings = Settings(admin_emails="Me@Example.com", _env_file=None)
    features = Features(settings.feature_levels, settings.admin_email_set, lambda: None)
    app = SimpleNamespace(state=SimpleNamespace(settings=settings, features=features))
    request = SimpleNamespace(state=SimpleNamespace(caller=caller), app=app)
    assert feature_on(request, STAND_IN) is owner  # type: ignore[arg-type]


# ---------------------------------------------------------------- disk floor (#859)

MB = 1_000_000
VOLUME = 500 * MB


def _volume(monkeypatch: pytest.MonkeyPatch, folder: Path, *, other: int) -> None:
    """A 500 MB volume: ``other`` bytes used by other things, plus what ``folder``
    holds right now."""

    def usage(path: object) -> SimpleNamespace:
        used = other + stand_in_module._folder_bytes(folder)
        return SimpleNamespace(total=VOLUME, used=used, free=VOLUME - used)

    monkeypatch.setattr(shutil, "disk_usage", usage)


class _Writes(_Store):
    """A store that writes 109 MB (sparse) as a refresh does."""

    def __init__(self, folder: Path) -> None:
        super().__init__()
        self.folder, self.refreshes = folder, 0

    def refresh(self, season: int) -> list[str]:
        self.refreshes += 1
        with (self.folder / "big.bin").open("wb") as handle:
            handle.truncate(109 * MB)
        return []


@pytest.mark.parametrize(
    ("other", "held", "fetches"),
    [
        (0, 0, True),  # a new, empty volume
        (0, 110, True),  # 110 MB used, all by this folder
        (200 * MB, 100, True),  # 200 free, but 300 with what this folder holds
        (250 * MB, 0, False),  # others use 250 MB: 250 MB free < 260 MB
        (440 * MB, 0, False),  # 60 MB free
    ],
)
def test_the_disk_floor_counts_what_the_folder_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, other: int, held: int, fetches: bool
) -> None:
    if held:
        with (tmp_path / "old.bin").open("wb") as handle:
            handle.truncate(held * MB)
    _volume(monkeypatch, tmp_path, other=other)
    store = _Writes(tmp_path)
    assert _stand_in(tmp_path, _Client(), store=store).refresh() is fetches
    assert store.refreshes == int(fetches)


def test_two_refreshes_in_a_row_both_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On today's code (500 MB free asked of a 500 MB volume) the second one is refused."""
    _volume(monkeypatch, tmp_path, other=60 * MB)
    store = _Writes(tmp_path)
    stand_in = _stand_in(tmp_path, _Client(), store=store)
    assert stand_in.refresh()
    assert stand_in.refresh()
    assert store.refreshes == 2


def test_a_refusal_logs_both_numbers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    _volume(monkeypatch, tmp_path, other=440 * MB)
    with caplog.at_level("WARNING"):
        assert not _stand_in(tmp_path, _Client(), store=_Writes(tmp_path)).refresh()
    assert "60 MB free, 0 MB held" in caplog.text


# ------------------------------------------------------------- weeklyFiles health


def _health_stand_in(tmp_path: Path, now: list[datetime], store: _Store | None = None) -> StandIn:
    stand_in = StandIn(
        tmp_path,
        _Client(),  # type: ignore[arg-type]
        store=store or _Store(),  # type: ignore[arg-type]
        today=lambda: now[0].date(),
    )
    stand_in._now = lambda: now[0]  # type: ignore[method-assign]
    return stand_in


def test_weekly_files_are_late_after_36_hours_also_across_a_restart(tmp_path: Path) -> None:
    now = [datetime(2026, 10, 14, 12, tzinfo=UTC)]
    first = _health_stand_in(tmp_path, now)
    first.start()
    first.stop()
    assert first.refresh()
    assert first.health() == "ok"
    now[0] = datetime(2026, 10, 16, 0, 30, tzinfo=UTC)  # 36.5 hours on
    assert first.health() == "late"
    restarted = _health_stand_in(tmp_path, now)  # a restart resets nothing
    restarted.start()
    restarted.stop()
    assert restarted.health() == "late"
    now[0] = datetime(2026, 10, 15, 23, tzinfo=UTC)
    assert restarted.health() == "ok"


def test_a_failed_refresh_does_not_count_as_a_success(tmp_path: Path) -> None:
    now = [datetime(2026, 10, 14, 12, tzinfo=UTC)]
    store = _Store()
    store.failed = ["schedules"]
    stand_in = _health_stand_in(tmp_path, now, store)
    assert not stand_in.refresh()
    now[0] = datetime(2026, 10, 16, tzinfo=UTC)
    assert stand_in.health() == "late"


def test_a_first_start_gets_two_hours(tmp_path: Path) -> None:
    now = [datetime(2026, 10, 14, 12, tzinfo=UTC)]
    stand_in = _health_stand_in(tmp_path, now)
    stand_in.start()
    stand_in.stop()
    now[0] = datetime(2026, 10, 14, 13, 59, tzinfo=UTC)
    # Inside the season's first 36 hours it never starts late; use a mid-season date.
    assert stand_in.health() == "ok"
    now[0] = datetime(2026, 10, 14, 14, 1, tzinfo=UTC)
    assert stand_in.health() == "late"


def test_the_start_of_the_season_gets_36_hours(tmp_path: Path) -> None:
    now = [datetime(2026, 8, 1, 20, tzinfo=UTC)]
    stand_in = _health_stand_in(tmp_path, now)
    stand_in._write_status(
        ok=datetime(2026, 1, 20, tzinfo=UTC), first=datetime(2026, 1, 1, tzinfo=UTC)
    )
    assert stand_in.health() == "ok"
    now[0] = datetime(2026, 8, 2, 13, tzinfo=UTC)
    assert stand_in.health() == "late"


def test_weekly_files_are_off_in_april(tmp_path: Path) -> None:
    now = [datetime(2026, 4, 14, 12, tzinfo=UTC)]
    assert _health_stand_in(tmp_path, now).health() == "off"


def test_a_failed_wednesday_job_is_not_a_success(tmp_path: Path) -> None:
    now = [datetime(2026, 10, 14, 12, tzinfo=UTC)]
    stand_in = StandIn(
        tmp_path,
        _Client(),  # type: ignore[arg-type]
        store=_Store(),  # type: ignore[arg-type]
        today=lambda: now[0].date(),
        also=lambda season: False,
    )
    stand_in._now = lambda: now[0]  # type: ignore[method-assign]
    assert not stand_in.refresh()
    now[0] = datetime(2026, 10, 16, tzinfo=UTC)
    assert stand_in.health() == "late"


def test_a_damaged_status_file_never_breaks_health(tmp_path: Path) -> None:
    now = [datetime(2026, 10, 14, 12, tzinfo=UTC)]
    stand_in = _health_stand_in(tmp_path, now)
    for text in (
        "not json",
        "[1, 2]",
        '{"ok": "yesterday"}',
        '{"ok": 5, "first": null}',
        '{"ok": "2026-10-14T00:00:00"}',  # no time zone
    ):
        (tmp_path / stand_in_module.STATUS_FILE).write_text(text)
        assert stand_in.health() in ("ok", "late"), text


class _Unpublished(_Store):
    """Only this season's files are not out: before week 1."""

    def __init__(self, first: date) -> None:
        super().__init__()
        self.unpublished = ["player_stats 2026"]
        self._first = first

    def first_day(self, season: int) -> date:
        return self._first


@pytest.mark.parametrize(
    ("today", "ok"),
    [
        (date(2026, 8, 12), True),  # before the season: nothing to fetch yet
        (date(2026, 9, 15), True),  # the first game was 6 days ago
        (date(2026, 9, 16), False),  # 7 days after it, still not published
        (date(2026, 10, 14), False),
    ],
)
def test_unpublished_files_count_only_a_week_after_the_first_game(
    tmp_path: Path, today: date, ok: bool
) -> None:
    now = [datetime(today.year, today.month, today.day, 12, tzinfo=UTC)]
    stand_in = StandIn(
        tmp_path,
        _Client(),  # type: ignore[arg-type]
        store=_Unpublished(date(2026, 9, 9)),  # type: ignore[arg-type]
        today=lambda: now[0].date(),
    )
    stand_in._now = lambda: now[0]  # type: ignore[method-assign]
    assert stand_in.refresh() is ok
    if ok:
        assert stand_in.health() == "ok"
    else:
        now[0] = now[0] + timedelta(days=2)
        assert stand_in.health() == "late"


def test_the_store_tells_unpublished_files_from_failures(tmp_path: Path) -> None:
    from ontheclock.nflverse.cache import NflverseError, NotPublishedError
    from ontheclock.waivers.own_week import OwnWeekStore

    class Cache:
        def __init__(self) -> None:
            self.held: set[str] = set()

        def fetch(self, table: str, year: int | None, **_: object) -> None:
            if table == "schedules":
                raise NflverseError("down")  # a real failure
            if year == 2026:
                raise NotPublishedError(f"{table} is not published")

        def entry(self, table: str, year: int | None = None) -> object | None:
            return object() if f"{table} {year}" in self.held else None

        def rows(self, table: str) -> list[object]:
            raise NflverseError("no copy")

    cache = Cache()
    store = OwnWeekStore(tmp_path, cache=cache)  # type: ignore[arg-type]
    failed = store.refresh(2026)
    assert "schedules" in failed
    assert store.unpublished
    assert all(name.endswith(" 2026") for name in store.unpublished)
    assert not any(name.endswith(" 2026") for name in failed)
    cache.held = set(store.unpublished)  # a copy was held: now a failure
    failed = store.refresh(2026)
    assert store.unpublished == []
    assert all(name in failed for name in cache.held)
