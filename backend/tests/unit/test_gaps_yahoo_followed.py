"""Edges of the Yahoo sign-in's limits, and of the followed players' file."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import httpx
import pytest

from ontheclock import yahoo_accounts
from ontheclock.followed import Followed, FollowStore
from ontheclock.sealing import PREFIX, DataKey
from ontheclock.yahoo_accounts import FLOW_SECONDS, MAX_TOKEN_LENGTH, YahooSignInError
from tests.unit.test_yahoo_accounts import CODE, Desk

# ------------------------------------------------------------------- Yahoo


@pytest.fixture
def desk(tmp_path: Path) -> Iterator[Desk]:
    made = Desk(tmp_path)
    yield made
    made.store.close()


def answer(**body: object) -> httpx.Response:
    return httpx.Response(200, json=body)


async def test_only_so_many_sign_ins_are_under_way_the_oldest_ends(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(yahoo_accounts, "MAX_PENDING", 2)
    first, cookie = desk.start(1)
    desk.start(2)
    third, third_cookie = desk.start(3)
    assert await desk.refused(first, cookie, CODE) == "expired"
    assert (await desk.accounts.finish(third, third_cookie, CODE, refused=False)).account == 3


async def test_a_sign_in_past_its_time_is_not_kept_waiting(desk: Desk) -> None:
    desk.start(1)
    desk.clock.now += FLOW_SECONDS - 1
    desk.start(2)
    assert len(desk.accounts._flows) == 2
    desk.clock.now += 1
    desk.start(3)
    assert len(desk.accounts._flows) == 2


@pytest.mark.parametrize(("length", "kept"), [(0, False), (2048, True), (2049, False)])
async def test_how_long_the_code_yahoo_sends_back_may_be(
    desk: Desk, length: int, kept: bool
) -> None:
    state, cookie = desk.start()
    desk.yahoo.token_answers = [answer(access_token="a", refresh_token="r")]
    if kept:
        await desk.accounts.finish(state, cookie, "c" * length, refused=False)
    else:
        assert await desk.refused(state, cookie, "c" * length) == "failed"
    assert (desk.store.connected(1) is not None) is kept


@pytest.mark.parametrize(
    ("length", "kept"), [(0, False), (MAX_TOKEN_LENGTH, True), (MAX_TOKEN_LENGTH + 1, False)]
)
@pytest.mark.parametrize("which", ["access_token", "refresh_token"])
async def test_how_long_yahoos_tokens_may_be(
    desk: Desk, which: str, length: int, kept: bool
) -> None:
    body: dict[str, object] = {"access_token": "a", "refresh_token": "r", "expires_in": 3600}
    body[which] = "t" * length
    desk.yahoo.token_answers = [answer(**body)]
    state, cookie = desk.start()
    if kept:
        await desk.accounts.finish(state, cookie, CODE, refused=False)
    else:
        with pytest.raises(YahooSignInError, match="failed"):
            await desk.accounts.finish(state, cookie, CODE, refused=False)
    assert (desk.store.connected(1) is not None) is kept


async def test_closing_lets_go_of_everything_held(desk: Desk) -> None:
    await desk.connect()
    desk.accounts.person(1)
    await desk.accounts.aclose()
    assert not desk.accounts._people
    assert not desk.accounts._access


# ---------------------------------------------------------- followed players

KEY = DataKey("k" * 44)
ME = "account:1"
HIM = Followed("123", "A Player", "RB", "GB")


def test_a_file_from_before_messages_spoke_of_them_still_opens(tmp_path: Path) -> None:
    path = tmp_path / "followed.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE followed (account TEXT NOT NULL, league TEXT NOT NULL,"
            " player TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (account, league, player))"
        )
        db.execute(
            "INSERT INTO followed VALUES (?, 'sleeper:1', '123', ?)",
            (ME, '{"player_id": "123", "name": "A Player", "position": "RB", "team": "GB"}'),
        )
    store = FollowStore(path)
    assert store.watched(ME, "sleeper", "1") == [(HIM, True)]
    store.set_told(ME, "sleeper", "1", ["123"], False)
    assert store.watched(ME, "sleeper", "1") == [(HIM, False)]
    store.close()


def test_the_data_folder_is_made_if_it_is_not_there(tmp_path: Path) -> None:
    store = FollowStore(tmp_path / "a" / "b" / "followed.sqlite3")
    store.add(ME, "sleeper", "1", HIM)
    assert store.count(ME) == 1
    store.close()


def test_a_row_sealed_under_another_key_is_left_out_of_every_list(tmp_path: Path) -> None:
    path = tmp_path / "followed.sqlite3"
    store = FollowStore(path, key=KEY)
    store.add(ME, "sleeper", "1", HIM)
    store.close()
    with closing(sqlite3.connect(path)) as db:
        # The same rows under the same tags, read by a server with no key.
        tags = db.execute("SELECT league, player, data FROM followed").fetchone()
    plain = FollowStore(path)
    assert plain.everything(ME) == []
    assert plain._open(ME, tags[0], tags[1], tags[2]) is None
    plain.close()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE followed SET data = ?", (PREFIX + "broken",))
    again = FollowStore(path, key=KEY)
    assert again.watched(ME, "sleeper", "1") == []
    assert again.count(ME) == 1
    again.close()
