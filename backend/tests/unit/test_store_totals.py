"""The three ESPN stores' totals (issue #1109): settings, fair eviction, the operator-only
dated copies once sign-up is open, and the share each store reports."""

from __future__ import annotations

import random
import zlib
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from ontheclock import league_copies
from ontheclock.config import Settings
from ontheclock.league_copies import Kind, LeagueCopies
from ontheclock.main import create_app
from ontheclock.sealing import DataKey
from ontheclock.waivers import espn_store
from ontheclock.waivers.espn_numbers import EspnNumbers
from ontheclock.waivers.espn_store import EspnWaiverStore
from tests.unit.test_espn_numbers import BEFORE, LEAGUE, LINES, parsed

ADMIN_EMAIL = "owner@example.com"


def _now(minutes: int = 0) -> datetime:
    return datetime.now(UTC) - timedelta(minutes=minutes)


# ----------------------------------------------------------------------- settings


def test_the_totals_are_settings_with_todays_values_as_defaults() -> None:
    settings = Settings(environment="test")
    assert settings.league_copies_total_mb * 1_000_000 == league_copies.MAX_TOTAL_BYTES
    assert settings.espn_uploads_total_mb * 1_000_000 == espn_store.MAX_UPLOAD_BYTES
    assert settings.espn_numbers_total_mb == 20
    with pytest.raises(ValidationError):
        Settings(environment="test", league_copies_total_mb=0)


def test_the_app_builds_its_stores_from_the_settings(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            environment="test",
            accounts_db=tmp_path / "accounts.db",
            data_key=SecretStr("k" * 43),
            league_copies_total_mb=7,
            espn_uploads_total_mb=3,
            espn_numbers_total_mb=2,
        )
    )
    with TestClient(app):
        assert app.state.league_restorer.store.max_total_bytes == 7_000_000
        assert app.state.espn_waivers.max_upload_bytes == 3_000_000
        assert app.state.espn_numbers.max_bytes == 2_000_000
        use = TestClient(app).get("/healthz").json()
        assert use.get("storeUse") is None or isinstance(use["storeUse"], dict)


def test_the_per_page_stores_hold_as_many_accounts_as_a_server_may_have() -> None:
    from ontheclock.config import MAX_ACCOUNTS_LIMIT
    from ontheclock.playoffodds import store as odds
    from ontheclock.rivalry import store as rivalry
    from ontheclock.scouting import store as scouting
    from ontheclock.trades import store as trades
    from ontheclock.transactions import store as moves

    for module in (espn_store, odds, rivalry, scouting, trades, moves):
        assert module.MAX_CALLERS == MAX_ACCOUNTS_LIMIT


# ------------------------------------------------------------------ league copies


@pytest.fixture
def copies(tmp_path: Path) -> Iterator[LeagueCopies]:
    store = LeagueCopies(tmp_path / "c.sqlite3", key=DataKey("k" * 40))
    yield store
    store.close()


def _size(store: LeagueCopies) -> int:
    return store.used_bytes()


def test_a_full_total_takes_from_the_account_that_uses_the_most(copies: LeagueCopies) -> None:
    big = bytes(range(256)) * 40
    for n in range(4):  # the heavy account: four leagues
        copies.save(1, f"h{n}", Kind.WAIVERS, big + bytes([n]), _now(minutes=40 - n))
    copies.save(2, "only", Kind.WAIVERS, b"x", _now(minutes=30))
    copies._max_total = _size(copies)  # exactly full
    copies.save(3, "new", Kind.WAIVERS, b"y", _now())
    assert copies.count(2) == 1, "another account's only league stays"
    assert copies.count(3) == 1
    assert copies.count(1) == 3, "the heaviest gave up one, its oldest"
    kept = {c.league_id for c in copies.load(1, copies.rows(1) or set())}
    assert kept == {"h1", "h2", "h3"}


def test_one_account_at_its_own_limit_cannot_push_out_anothers_only_league(
    copies: LeagueCopies, monkeypatch: pytest.MonkeyPatch
) -> None:
    copies.save(2, "mine", Kind.WAIVERS, b"x", _now(minutes=99))  # the oldest row of all
    big = bytes(range(256)) * 40
    one = len(zlib.compress(big, 6)) + 100
    monkeypatch.setattr(league_copies, "MAX_ACCOUNT_BYTES", one * 2)
    copies._max_total = one * 2 + copies.used_bytes()
    for n in range(8):
        copies.save(1, f"h{n}", Kind.WAIVERS, big + bytes([n]), _now(minutes=50 - n))
    assert copies.count(2) == 1
    assert 1 <= copies.count(1) <= 2


def test_the_read_just_saved_is_dropped_when_nothing_else_can_go(copies: LeagueCopies) -> None:
    copies.save(1, "a", Kind.WAIVERS, b"x", _now(minutes=5))
    copies.save(2, "b", Kind.WAIVERS, b"x", _now(minutes=4))
    copies._max_total = copies.used_bytes()
    copies.save(3, "c", Kind.WAIVERS, b"x", _now())
    assert (copies.count(1), copies.count(2), copies.count(3)) == (1, 1, 0)


def test_used_bytes_is_what_the_file_holds(copies: LeagueCopies) -> None:
    assert copies.used_bytes() == 0
    copies.save(1, "a", Kind.WAIVERS, b"x" * 100, _now())
    assert copies.used_bytes() > 0
    copies.delete_account(1)
    assert copies.used_bytes() == 0


# ------------------------------------------------------------------ memory uploads


def _put(store: EspnWaiverStore, caller: str, league: str, size: int, at: float) -> None:
    store._monotonic = lambda: at  # type: ignore[method-assign]
    store.put(
        caller,
        league,
        2027,
        object(),  # type: ignore[arg-type]
        datetime.now(UTC),
        upload=random.Random(at).randbytes(size),  # noqa: S311,
    )


def test_a_heavy_account_loses_its_own_uploads_before_anyone_elses() -> None:
    store = EspnWaiverStore(max_upload_bytes=20_000)
    _put(store, "small", "s", 1000, 1)
    for n in range(10):
        _put(store, "heavy", f"h{n}", 6000, 10 + n)

    def held(caller: str) -> list[bool]:
        return [bool(k.upload) for k in store.leagues(caller)]

    assert held("small") == [True], "another account's upload is kept"
    assert store.upload_bytes() <= 20_000
    assert sum(held("heavy")) < 10
    assert all(store.get("heavy", f"h{n}") is not None for n in range(10)), "advice stays"
    newest = store.get("heavy", "h9")
    assert newest is not None
    assert newest.upload, "its newest upload is the one kept"


def test_one_account_cannot_use_more_than_its_share_of_uploads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(espn_store, "MAX_CALLER_UPLOAD_BYTES", 5_000)
    store = EspnWaiverStore(max_upload_bytes=10**9)
    for n in range(6):
        _put(store, "a", f"l{n}", 2000, 1 + n)
    assert 0 < sum(len(k.upload) for k in store.leagues("a")) <= 5_000 + 2_100
    _put(store, "b", "only", 2000, 99)
    assert store.get("b", "only").upload  # type: ignore[union-attr]


# ------------------------------------------------------------------ dated numbers


def _fill(store: EspnNumbers, account: int, leagues: int, weeks: int = 1) -> None:
    for league in range(leagues):
        for week in range(weeks):
            assert store.keep(
                account, f"L{account}-{league}", parsed(period=5 + week), BEFORE, LINES
            )


def test_a_full_total_takes_the_heaviest_accounts_older_files(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    _fill(store, 1, 2, weeks=4)
    mine = {k.file for k in store.files()}
    size = store.used_bytes()
    store.max_bytes = size  # full already
    _fill(store, 2, 1)
    assert store.count(2) == 1
    assert store.count(1) == 7, "the heaviest account gave up one old file"
    gone = mine - {k.file for k in store.files()}
    assert len(gone) == 1
    assert gone.pop().endswith(("w05.json.gz", "w06.json.gz"))


def test_an_account_with_one_file_per_league_is_never_emptied_by_others(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    _fill(store, 1, 3)
    store.max_bytes = store.used_bytes()
    assert not store.keep(2, LEAGUE, parsed(), BEFORE, LINES)
    assert store.count(1) == 3
    assert store.count(2) == 0


def test_an_account_at_its_own_limit_cannot_push_out_another(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    _fill(store, 2, 1)
    _fill(store, 1, 1, weeks=6)
    store.max_account_bytes = store.used_bytes() // 3  # account 1 is over its own limit
    assert not store.keep(1, "L1-0", parsed(period=15), BEFORE, LINES)
    assert store.count(2) == 1


def test_used_bytes_counts_every_copy(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path / "none")
    assert store.used_bytes() == 0
    _fill(store, 1, 1)
    assert store.used_bytes() == sum(k.size for k in store.files())


# ---------------------------------------------------- the operator's copies only


def _numbers_app(tmp_path: Path, signup: str) -> FastAPI:
    return create_app(
        Settings(
            environment="test",
            accounts_db=tmp_path / "accounts.db",
            captures_dir=tmp_path / "captures",
            captures_min_free_mb=0,
            signup=signup,  # type: ignore[arg-type]
            admin_emails=ADMIN_EMAIL,
        )
    )


def test_with_signup_open_only_the_operators_league_reads_are_kept(tmp_path: Path) -> None:
    app = _numbers_app(tmp_path, "open")
    with TestClient(app):
        owner = app.state.accounts.admit_google("op", ADMIN_EMAIL)
        other = app.state.accounts.admit_google("them", "someone@example.com")
        store: EspnNumbers = app.state.espn_numbers
        assert not store.keep(other.id, LEAGUE, parsed(), BEFORE, LINES)
        assert store.files() == []
        assert store.keep(owner.id, LEAGUE, parsed(), BEFORE, LINES)
        assert store.count(owner.id) == 1
        assert store.count(other.id) == 0
        assert not store.keep_draft_list(other.id, 2027, [], BEFORE, None)


def test_with_signup_invite_every_account_is_kept_as_before(tmp_path: Path) -> None:
    app = _numbers_app(tmp_path, "invite")
    with TestClient(app):
        store: EspnNumbers = app.state.espn_numbers
        assert store.keep_for is None
        assert store.keep(7, LEAGUE, parsed(), BEFORE, LINES)


# --------------------------------------------------------------------------- health


def test_healthz_shows_each_stores_share_to_readers_of_the_details(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            environment="test",
            accounts_db=tmp_path / "accounts.db",
            captures_dir=tmp_path / "captures",
            data_key=SecretStr("k" * 43),
            espn_numbers_total_mb=1,
        )
    )
    with TestClient(app) as api:
        use = api.get("/healthz").json()["storeUse"]
        assert set(use) == {"leagueCopies", "espnUploads", "espnNumbers"}
        assert all(v["share"] == 0 for v in use.values())
        store: EspnNumbers = app.state.espn_numbers
        store.max_bytes = store.root.parent.stat().st_size or 1
        assert store.keep(1, LEAGUE, parsed(), BEFORE, LINES)
        later = api.get("/healthz").json()["storeUse"]["espnNumbers"]
        assert later["share"] > 0
        assert "usedMb" in later
