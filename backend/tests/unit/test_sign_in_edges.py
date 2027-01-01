"""Accounts and sign-in when something is missing, too long or already gone: what no test
noticed when the code was broken on purpose."""

from __future__ import annotations

import base64
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from ontheclock.accounts import (
    BUSY_TIMEOUT_MS,
    SESSION_IDLE,
    AccountError,
    AccountNotFoundError,
    AccountStore,
    key_hash,
)
from ontheclock.signin import (
    FLOW_SECONDS,
    HANDOFF_SECONDS,
    MAX_PENDING,
    Flow,
    GoogleUser,
    SignIn,
    SignInError,
    pkce_challenge,
)
from tests.unit import test_signin as google_tests

FRIEND = "friend@example.com"


def _part(data: object) -> str:
    """One part of a JWT."""
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2027, 8, 1, 12, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(tmp_path: Path, clock: Clock) -> Iterator[AccountStore]:
    with AccountStore(tmp_path / "accounts.sqlite3", now=clock) as store:
        store.allow_email(FRIEND)
        yield store


def _sessions(store: AccountStore) -> int:
    with closing(sqlite3.connect(store.path)) as db:
        return int(db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0])


@pytest.mark.parametrize("subject", ["", "9" * 256])
def test_google_must_say_who_it_is(store: AccountStore, subject: str) -> None:
    # Two people Google sent no id for would otherwise share one account.
    with pytest.raises(AccountError, match="no usable user id"):
        store.account_for_google(subject, FRIEND)
    assert len(store) == 0
    assert store.account_for_google("9" * 255, FRIEND).email == FRIEND


def test_a_deleted_account_gets_no_new_session(store: AccountStore) -> None:
    account = store.account_for_google("sub-1", FRIEND)
    store.delete_own(account.id)
    with pytest.raises(AccountNotFoundError):
        store.start_session(account.id, "web")
    assert _sessions(store) == 0


def test_sessions_that_ended_are_cleared_out_at_the_next_sign_in(
    store: AccountStore, clock: Clock
) -> None:
    account = store.account_for_google("sub-1", FRIEND)
    _, old = store.start_session(account.id, "web")
    clock.now += SESSION_IDLE - timedelta(seconds=1)
    assert store.session_for(old) is not None
    clock.now += timedelta(seconds=1)
    assert store.session_for(old) is None
    store.start_session(account.id, "web")
    assert _sessions(store) == 1


def test_an_open_page_is_cut_off_by_an_account_turned_off_from_another_process(
    store: AccountStore, clock: Clock
) -> None:
    # `ontheclock admin accounts` writes to the same file while the server runs.
    _, key = store.create("one")
    assert store.still_valid(key_hash(key))
    with AccountStore(store.path, now=clock) as admin:
        admin.set_disabled("one", True)
    assert not store.still_valid(key_hash(key))


def test_noting_a_visit_does_not_leave_later_changes_in_a_hurry(store: AccountStore) -> None:
    # The note gives up at once when another process is writing; a real change waits.
    _, key = store.create("one")
    assert store.authenticate(key) is not None
    [waits] = store._db.execute("PRAGMA busy_timeout").fetchone()
    assert waits == BUSY_TIMEOUT_MS


# --------------------------------------------------------------- Google's answer, odd or short


@pytest.fixture
def times() -> google_tests.Clock:
    return google_tests.Clock()


@pytest.fixture
def google(times: google_tests.Clock) -> google_tests.FakeGoogle:
    return google_tests.FakeGoogle(times)


@pytest.fixture
def signin(tmp_path: Path, times: google_tests.Clock, google: google_tests.FakeGoogle) -> SignIn:
    return SignIn(
        google_tests.settings(tmp_path),
        monotonic=times.monotonic,
        wall_clock=times.wall,
        transport=google.transport,
    )


async def _user(signin: SignIn, google: google_tests.FakeGoogle) -> GoogleUser:
    url, binding = signin.start_web(None)
    state, code = google.authorize(url)
    return await signin.google_user(code, signin.take_flow(state, binding))


@pytest.mark.parametrize(
    "change",
    [{"nonce": None}, {"nonce": 5}, {"sub": None}, {"sub": 12345}, {"exp": None}, {"aud": []}],
)
async def test_an_answer_without_what_it_must_say_is_refused(
    signin: SignIn, google: google_tests.FakeGoogle, change: dict[str, Any]
) -> None:
    google.extra = change
    with pytest.raises(SignInError, match="did not check out"):
        await _user(signin, google)


async def test_an_answer_for_several_apps_is_read(
    signin: SignIn, google: google_tests.FakeGoogle
) -> None:
    google.extra = {"aud": ["another-app", google_tests.CLIENT_ID]}
    assert (await _user(signin, google)).subject == google.subject


@pytest.mark.parametrize(
    "token",
    [None, 7, "a.b", f"{_part({})}.{_part([])}.x", f"{_part({})}.{_part({})}.x.y",
     f"{_part({})}.{_part({'pad': 'x' * 16_384})}.x"],
)  # fmt: skip
async def test_a_token_that_is_not_one_is_a_sign_in_error(
    tmp_path: Path, times: google_tests.Clock, google: google_tests.FakeGoogle, token: object
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id_token": token})

    odd = SignIn(
        google_tests.settings(tmp_path),
        monotonic=times.monotonic,
        wall_clock=times.wall,
        transport=httpx.MockTransport(answer),
    )
    with pytest.raises(SignInError, match="could not be read"):
        await _user(odd, google)


def test_when_too_many_sign_ins_wait_the_newest_still_works(
    signin: SignIn, google: google_tests.FakeGoogle
) -> None:
    started = [signin.start_web(None) for _ in range(MAX_PENDING + 1)]
    (first_url, first), (last_url, last) = started[0], started[-1]
    assert signin.take_flow(google.authorize(last_url)[0], last).nonce
    with pytest.raises(SignInError, match="expired"):
        signin.take_flow(google.authorize(first_url)[0], first)


def test_sign_ins_nobody_finished_are_let_go(signin: SignIn, times: google_tests.Clock) -> None:
    signin.start_web(None)
    times.advance(timedelta(seconds=FLOW_SECONDS))
    signin.start_web(None)
    assert len(signin) == 1


def _extension_code(signin: SignIn, account: int, verifier: str) -> str:
    """The one-use code of an extension that started with ``verifier``."""
    return signin.handoff(account, Flow("v", "nonce", 0.0, challenge=pkce_challenge(verifier)))


def test_an_abandoned_extension_sign_in_does_not_end_a_newer_one(
    signin: SignIn, times: google_tests.Clock
) -> None:
    old, new = "a" * 43, "b" * 43
    abandoned = _extension_code(signin, 1, old)
    times.advance(timedelta(seconds=HANDOFF_SECONDS - 1))
    code = _extension_code(signin, 2, new)
    times.advance(timedelta(seconds=1))
    assert signin.redeem(code, new) == 2
    assert signin.redeem(abandoned, old) is None


def test_when_too_many_extension_codes_wait_the_newest_still_works(signin: SignIn) -> None:
    verifier = "a" * 43
    codes = [_extension_code(signin, n, verifier) for n in range(MAX_PENDING + 1)]
    assert signin.redeem(codes[-1], verifier) == MAX_PENDING
    assert signin.redeem(codes[0], verifier) is None


def test_an_abandoned_sign_in_does_not_end_a_newer_one(
    signin: SignIn, google: google_tests.FakeGoogle, times: google_tests.Clock
) -> None:
    signin.start_web(None)
    times.advance(timedelta(seconds=FLOW_SECONDS - 1))
    url, binding = signin.start_web(None)
    times.advance(timedelta(seconds=1))
    assert signin.take_flow(google.authorize(url)[0], binding).nonce
