"""The store of followed players (issue #1980): limits, order, sealing, deletion, damage."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.followed import (
    FOLLOWED_FILE,
    MAX_PER_ACCOUNT,
    MAX_PER_LEAGUE,
    Followed,
    FollowLimitError,
    FollowStore,
)
from ontheclock.main import create_app
from ontheclock.sealing import DataKey

ME = "account:1"
KEY = DataKey("k" * 44)


@pytest.fixture
def memory() -> Iterator[Callable[[DataKey | None], FollowStore]]:
    """Stores in memory, closed when the test ends."""
    made: list[FollowStore] = []

    def make(key: DataKey | None) -> FollowStore:
        made.append(FollowStore(None, key=key))
        return made[-1]

    yield make
    for store in made:
        store.close()


def _player(pid: str) -> Followed:
    return Followed(pid, f"Player {pid}", "RB", "KC")


def _ids(store: FollowStore, league: str = "9", account: str = ME) -> list[str]:
    return [f.player_id for f in store.all(account, "sleeper", league)]


def test_they_come_back_in_the_order_followed_and_following_again_keeps_the_place(
    memory: Callable[[DataKey | None], FollowStore],
) -> None:
    store = memory(KEY)
    for pid in ("c", "a", "b"):
        store.add(ME, "sleeper", "9", _player(pid))
    store.add(ME, "sleeper", "9", _player("c"))
    assert _ids(store) == ["c", "a", "b"]
    store.remove(ME, "sleeper", "9", "a")
    assert _ids(store) == ["c", "b"]


def test_leagues_sites_and_accounts_are_kept_apart(
    memory: Callable[[DataKey | None], FollowStore],
) -> None:
    store = memory(KEY)
    store.add(ME, "sleeper", "9", _player("a"))
    store.add(ME, "espn", "9", _player("b"))
    store.add("account:2", "sleeper", "9", _player("c"))
    assert _ids(store) == ["a"]
    assert [f.player_id for f in store.all(ME, "espn", "9")] == ["b"]
    assert _ids(store, account="account:2") == ["c"]


def test_a_league_holds_thirty_and_says_so_about_the_next(
    memory: Callable[[DataKey | None], FollowStore],
) -> None:
    store = memory(None)
    for n in range(MAX_PER_LEAGUE):
        store.add(ME, "sleeper", "9", _player(str(n)))
    with pytest.raises(FollowLimitError, match="at most 30 players in a league"):
        store.add(ME, "sleeper", "9", _player("more"))
    store.add(ME, "sleeper", "9", _player("0"))  # already followed: no new place needed
    store.add(ME, "sleeper", "10", _player("more"))  # another league has its own thirty


def test_an_account_has_a_bound_over_all_leagues(
    memory: Callable[[DataKey | None], FollowStore],
) -> None:
    store = memory(None)
    for n in range(MAX_PER_ACCOUNT):
        store.add(ME, "sleeper", str(n // MAX_PER_LEAGUE), _player(str(n)))
    with pytest.raises(FollowLimitError, match="in all your leagues"):
        store.add(ME, "sleeper", "999", _player("more"))


def test_the_file_shows_no_player_or_league_and_gives_them_back(tmp_path: Path) -> None:
    path = tmp_path / FOLLOWED_FILE
    store = FollowStore(path, key=KEY)
    store.add(ME, "sleeper", "123456789", Followed("7564", "Zed Secretname", "WR", "KC"))
    store.close()
    raw = path.read_bytes()
    for secret in (b"Zed Secretname", b"123456789", b"7564"):
        assert secret not in raw
    again = FollowStore(path, key=KEY)
    assert again.all(ME, "sleeper", "123456789") == [Followed("7564", "Zed Secretname", "WR", "KC")]
    again.close()


def test_without_the_key_that_sealed_it_nothing_is_shown(tmp_path: Path) -> None:
    path = tmp_path / FOLLOWED_FILE
    store = FollowStore(path, key=KEY)
    store.add(ME, "sleeper", "9", _player("a"))
    store.close()
    other = FollowStore(path, key=DataKey("z" * 44))
    assert other.all(ME, "sleeper", "9") == []
    assert other.count(ME) == 1  # still there, and still deleted with the account
    assert other.delete_account(ME) == 1
    other.close()


def test_deleting_the_account_deletes_them(tmp_path: Path) -> None:
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts) as made:
        account, key = made.create("jake")
    app = create_app(Settings(environment="test", accounts_db=accounts))
    with TestClient(app) as api:
        app.state.followed.add(f"account:{account.id}", "sleeper", "9", _player("a"))
        response = api.request(
            "DELETE",
            "/api/v1/account",
            json={"confirm": "jake"},
            headers={"Authorization": f"Bearer {key}"},
        )
        assert response.status_code == 200, response.text
        assert app.state.followed.count(f"account:{account.id}") == 0


def test_a_damaged_file_is_set_aside_and_the_server_starts(tmp_path: Path) -> None:
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts) as made:
        made.create("jake")
    (tmp_path / FOLLOWED_FILE).write_bytes(b"\x00garbage" * 2000)
    app = create_app(Settings(environment="test", accounts_db=accounts))
    with TestClient(app):
        assert app.state.followed.count(ME) == 0
    assert list(tmp_path.glob(f"{FOLLOWED_FILE}.damaged-*"))
