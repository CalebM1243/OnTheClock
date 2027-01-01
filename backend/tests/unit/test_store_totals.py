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
from tests.unit.test_espn_draft_lists import DAY, players
from tests.unit.test_espn_numbers import BEFORE, LEAGUE, LINES, parsed, snapshot

ADMIN_EMAIL = "owner@example.com"


def _now(minutes: int = 0) -> datetime:
    return datetime.now(UTC) - timedelta(minutes=minutes)


# ----------------------------------------------------------------------- settings


def test_the_totals_are_settings_with_todays_values_as_defaults() -> None:
    settings = Settings(environment="test")
    assert settings.league_copies_total_mb is None
    assert settings.league_copies_limit_mb * 1_000_000 == league_copies.MAX_TOTAL_BYTES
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
        use = TestClient(app).get("/healthz").json()["storeUse"]
        assert {"leagueCopies", "espnUploads", "espnNumbers"} <= set(use)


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
    store._monotonic = lambda: at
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
        assert not store.keep_draft_list(other.id, 2027, players(), DAY, None)
        assert store.count(other.id) == 0
        assert store.keep_draft_list(owner.id, 2027, players(), DAY, None)
        assert store.count(owner.id) == 2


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
        assert {"leagueCopies", "espnUploads", "espnNumbers"} <= set(use)
        assert all(v["share"] == 0 for v in use.values())
        store: EspnNumbers = app.state.espn_numbers
        store.max_bytes = store.root.parent.stat().st_size or 1
        assert store.keep(1, LEAGUE, parsed(), BEFORE, LINES)
        later = api.get("/healthz").json()["storeUse"]["espnNumbers"]
        assert later["share"] > 0
        assert "usedMb" in later


# ----------------------------------------------- review of c92a5d89 (M1, M2, M3, L1, L3)


def test_the_operators_files_never_give_way_and_others_are_refused_instead(
    tmp_path: Path,
) -> None:
    store = EspnNumbers(tmp_path, protect=lambda account: account == 1)
    _fill(store, 1, 2, weeks=6)  # twelve weeks the owner can't read again
    for account in range(2, 9):
        store.max_bytes = store.used_bytes()  # full, always
        assert not store.keep(account, LEAGUE, parsed(), BEFORE, LINES)
    assert store.count(1) == 12
    assert sum(store.count(account) for account in range(2, 9)) == 0


def test_the_operator_takes_room_from_others_when_full(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path, protect=lambda account: account == 1)
    _fill(store, 2, 1, weeks=4)
    store.max_bytes = store.used_bytes()
    assert store.keep(1, LEAGUE, parsed(), BEFORE, LINES)
    assert store.count(2) == 3
    assert store.count(1) == 1


def test_nothing_is_deleted_for_a_file_that_is_then_not_written(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    _fill(store, 1, 1, weeks=3)
    _fill(store, 2, 1, weeks=1)
    before = {k.file for k in store.files()}
    # More has to go than anyone may give: one file is spare, the new one needs two.
    store.max_bytes = store.used_bytes() // 2
    assert not store.keep(3, LEAGUE, parsed(), BEFORE, LINES)
    assert {k.file for k in store.files()} == before
    # A nearly full disk costs nobody a file either.
    store.max_bytes = store.used_bytes()
    store.min_free_bytes = 10**15
    assert not store.keep(3, LEAGUE, parsed(), BEFORE, LINES)
    assert {k.file for k in store.files()} == before


def test_room_comes_from_the_heaviest_account_not_the_lightest(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    _fill(store, 1, 1, weeks=5)
    _fill(store, 2, 1, weeks=2)
    store.max_bytes = store.used_bytes()
    assert store.keep(3, LEAGUE, parsed(), BEFORE, LINES)
    assert (store.count(1), store.count(2), store.count(3)) == (4, 2, 1)


def test_the_file_being_replaced_is_not_one_that_can_give_way(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    _fill(store, 1, 1, weeks=2)  # w05 and w06 of one league
    _fill(store, 2, 1)
    big = parsed(
        players=[dict(snapshot()["players"][0], id=i, projected=i / 7) for i in range(1, 400)]
    )
    old = next(k.size for k in store.files() if k.file.endswith("w05.json.gz") and k.file[0] == "1")
    store.max_bytes = store.used_bytes() - old  # full once the old w05 is counted as free
    assert not store.keep(1, "L1-0", big, BEFORE, LINES)
    assert store.count(1) == 2


def test_a_league_sent_again_a_little_larger_keeps_its_old_copy_when_it_does_not_fit(
    copies: LeagueCopies,
) -> None:
    old = bytes(range(256)) * 4
    for account in range(1, 6):
        copies.save(account, "only", Kind.WAIVERS, old, _now(minutes=10 - account))
    copies._max_total = copies.used_bytes()
    # Larger by more than the read's time can shrink it: the time is compressed with the
    # read, so its digits move the size by up to a dozen bytes, and four more bytes once
    # came out no larger on the file.
    more = random.Random(1).randbytes(64)  # noqa: S311  (does not compress)
    assert not copies.save(3, "only", Kind.WAIVERS, old + more, _now())
    assert copies.count(3) == 1
    assert [c.payload for c in copies.load(3, copies.rows(3) or set())] == [old]


def test_a_save_into_a_full_file_takes_one_pass_however_many_accounts(
    tmp_path: Path,
) -> None:
    """Counted, not timed: the number of statements does not grow with the accounts, and
    the rows are read once however many reads must go."""

    def statements(accounts: int) -> list[str]:
        store = LeagueCopies(tmp_path / f"c{accounts}.sqlite3", key=DataKey("k" * 40))
        now = _now().timestamp()
        rows = [
            (account, f"l{n}", "waivers", now - 100 + n, b"x" * 400)
            for account in range(1, accounts + 1)
            for n in range(2)
        ]
        with store._writing() as db:
            db.executemany("INSERT INTO copies VALUES (?, ?, ?, ?, ?)", rows)
        store._max_total = store.used_bytes() - 20 * 400  # twenty reads too many
        seen: list[str] = []
        store._db.set_trace_callback(seen.append)
        store.save(1, "new", Kind.WAIVERS, b"y", _now())
        store._db.set_trace_callback(None)
        assert store.used_bytes() <= store._max_total
        store.close()
        return seen

    few, many = statements(300), statements(3000)
    assert len(few) == len(many), "the work does not grow with the accounts"
    for seen in (few, many):
        reads = [sql for sql in seen if sql.startswith("SELECT rowid, account")]
        assert len(reads) == 1, "every row is read once, however many go"


def test_a_lone_upload_over_the_accounts_share_is_still_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(espn_store, "MAX_CALLER_UPLOAD_BYTES", 1_000)
    store = EspnWaiverStore(max_upload_bytes=10**9)
    _put(store, "a", "only", 3_000, 1)
    kept = store.get("a", "only")
    assert kept is not None
    assert kept.upload


def test_league_copies_take_from_the_heaviest_account_even_when_a_lighter_one_is_older(
    copies: LeagueCopies,
) -> None:
    big = bytes(range(256)) * 40
    for n in range(2):  # the light account's reads are the oldest rows of all
        copies.save(2, f"s{n}", Kind.WAIVERS, b"x", _now(minutes=90 - n))
    for n in range(3):
        copies.save(1, f"h{n}", Kind.WAIVERS, big + bytes([n]), _now(minutes=50 - n))
    copies._max_total = copies.used_bytes()
    copies.save(3, "new", Kind.WAIVERS, b"z", _now())
    assert copies.count(2) == 2, "the light account keeps both, though they are the oldest"
    assert copies.count(1) == 2


def test_only_a_league_of_ordinary_size_is_kept_when_the_file_is_full(
    copies: LeagueCopies, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(league_copies, "PROTECTED_LEAGUE_BYTES", 2_000)
    big = random.Random(7).randbytes(6_000)  # noqa: S311  (does not compress)
    for account in range(1, 5):
        copies.save(account, "large", Kind.WAIVERS, big + bytes([account]), _now(minutes=30))
    copies._max_total = copies.used_bytes()
    for account in range(10, 14):
        copies.save(account, "ordinary", Kind.WAIVERS, b"x" * 100, _now())
    assert [copies.count(account) for account in range(10, 14)] == [1, 1, 1, 1]
    assert sum(copies.count(account) for account in range(1, 5)) < 4
    assert copies.used_bytes() <= copies._max_total


# ------------------------------------------------ second review: the rest of the mutants


def test_on_an_invite_only_server_the_operators_dated_numbers_still_never_give_way(
    tmp_path: Path,
) -> None:
    app = _numbers_app(tmp_path, "invite")
    with TestClient(app):
        accounts = app.state.accounts
        owner = accounts.admit_google("op", ADMIN_EMAIL)
        accounts.allow_email("friend@example.com")
        friend = accounts.admit_google("fr", "friend@example.com")
        store: EspnNumbers = app.state.espn_numbers
        _fill(store, owner.id, 2, weeks=6)
        store.max_bytes = store.used_bytes()
        assert not store.keep(friend.id, LEAGUE, parsed(), BEFORE, LINES)
        assert store.count(owner.id) == 12
        assert store.count(friend.id) == 0


def test_the_oldest_spare_read_goes_first_whatever_its_place_in_the_file(
    copies: LeagueCopies,
) -> None:
    now = _now().timestamp()
    rows = [  # the newest league is first in the file, the oldest is not second
        (1, "newest", "waivers", now - 10, b"x" * 800),
        (1, "middle", "waivers", now - 500, b"x" * 800),
        (1, "oldest", "waivers", now - 900, b"x" * 800),
        (1, "second", "waivers", now - 600, b"x" * 800),
    ]
    with copies._writing() as db:
        db.executemany("INSERT INTO copies VALUES (?, ?, ?, ?, ?)", rows)
    copies._max_total = copies.used_bytes()  # full: the save below needs one read gone
    copies.save(2, "other", Kind.WAIVERS, b"x" * 800, _now())
    found = {league for league, _ in copies.rows(1) or set()}
    assert found == {"newest", "middle", "second"}


def test_league_copies_re_weigh_an_account_after_each_read_taken(copies: LeagueCopies) -> None:
    rng = random.Random(3)  # noqa: S311
    now = _now().timestamp()
    rows = [(1, f"a{n}", "waivers", now - 100 + n, rng.randbytes(1000)) for n in range(5)] + [
        (2, f"b{n}", "waivers", now - 100 + n, rng.randbytes(970)) for n in range(5)
    ]
    with copies._writing() as db:
        db.executemany("INSERT INTO copies VALUES (?, ?, ?, ?, ?)", rows)
    sizes = {r[0]: r[1] for r in copies._db.execute("SELECT account, LENGTH(data) FROM copies")}
    assert sizes[1] > sizes[2]
    a, b = sizes[1], sizes[2]
    assert 4 * a < 5 * b, "after one read goes, the lighter account is the heavier one"
    # Room for the new read, with two older reads to take: one from each account.
    new = len(copies._key.seal_bytes(zlib.compress(b"y"), "ctx"))  # type: ignore[union-attr]
    copies._max_total = copies.used_bytes() - a - b + 10 * new
    copies.save(3, "new", Kind.WAIVERS, b"y", _now())
    assert (copies.count(1), copies.count(2)) == (4, 4)


def test_dated_numbers_re_weigh_an_account_after_each_file_taken(tmp_path: Path) -> None:
    store = EspnNumbers(tmp_path)
    wide = parsed(
        players=[dict(snapshot()["players"][0], id=i, projected=i * 1.37) for i in range(1, 40)]
    )
    narrow = parsed(
        players=[dict(snapshot()["players"][0], id=i, projected=i * 1.37) for i in range(1, 33)]
    )
    for week in range(5):
        assert store.keep(1, "A", wide.model_copy(update={"period": 5 + week}), BEFORE, LINES)
        assert store.keep(2, "B", narrow.model_copy(update={"period": 5 + week}), BEFORE, LINES)
    sizes: dict[int, list[int]] = {1: [], 2: []}
    for kept in store.files():
        sizes[int(kept.file.split("/")[0])].append(kept.size)
    a = max(sizes[1])
    assert sum(sizes[1]) > sum(sizes[2])
    assert sum(sizes[1]) - a < sum(sizes[2]), "A drops one, then B is the heaviest"
    oldest_a = min(sizes[1])
    store.max_bytes = store.used_bytes() - oldest_a - 1  # one file and a little more must go
    assert store.keep(3, LEAGUE, parsed(), BEFORE, LINES)
    assert (store.count(1), store.count(2)) == (4, 4)


def test_healthz_reads_the_upload_count_on_the_event_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading

    app = create_app(
        Settings(
            environment="test", accounts_db=tmp_path / "accounts.db", data_key=SecretStr("k" * 43)
        )
    )
    seen: list[bool] = []
    original = EspnWaiverStore.upload_bytes

    def spy(self: EspnWaiverStore) -> int:
        seen.append(threading.current_thread() is threading.main_thread())
        return original(self)

    monkeypatch.setattr(EspnWaiverStore, "upload_bytes", spy)
    with TestClient(app) as api:
        seen.clear()
        assert "espnUploads" in api.get("/healthz").json()["storeUse"]
    assert seen
    assert not any(seen), "the TestClient runs the app in its own thread, never the test's"
