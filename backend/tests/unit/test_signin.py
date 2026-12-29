"""Sign in with Google: sessions and the allowlist in the store, the OAuth steps, the
routes (browser and extension), the cookie's guards, and the admin page."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import secrets
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocket, WebSocketDisconnect

from ontheclock.accounts import (
    MAX_SESSIONS_PER_ACCOUNT,
    SESSION_IDLE,
    SESSION_MAX,
    AccountError,
    AccountNotFoundError,
    AccountStore,
    key_hash,
    looks_like_session,
    name_from_email,
    normal_email,
)
from ontheclock.api.auth import form_token
from ontheclock.api.security import Gate, websocket_session
from ontheclock.config import PINNED_EXTENSION_ID, Settings
from ontheclock.main import create_app
from ontheclock.sealing import DataKey
from ontheclock.signin import (
    FLOW_COOKIE,
    GOOGLE_AUTH_URL,
    GOOGLE_TOKEN_URL,
    MAX_PENDING,
    PENDING_PER_ADDRESS,
    SESSION_COOKIE,
    SignIn,
    SignInError,
    pkce_challenge,
    safe_next,
)
from tests.conftest import FakeSleeperAPI

CLIENT_ID = "1234-test.apps.googleusercontent.com"
SECRET = "GOCSPX-test-secret"
ORIGIN = "https://testserver"
ADMIN_EMAIL = "boss@example.com"
FRIEND = "friend@example.com"
EXT_REDIRECT = f"https://{PINNED_EXTENSION_ID}.chromiumapp.org/signin"
CONTEXT = "/api/v1/sleeper/drafts/1180000000000000101/context"
MANIFEST = Path(__file__).resolve().parents[3] / "clients" / "src" / "extension" / "manifest.json"


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2027, 8, 1, 12, 0, tzinfo=UTC)
        self.mono = 1000.0

    def __call__(self) -> datetime:
        return self.now

    def monotonic(self) -> float:
        return self.mono

    def wall(self) -> float:
        return self.now.timestamp()

    def advance(self, delta: timedelta) -> None:
        self.now += delta
        self.mono += delta.total_seconds()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture(params=["plain", "sealed"])
def store(request: pytest.FixtureRequest, tmp_path: Path, clock: Clock) -> Iterator[AccountStore]:
    """Every store test runs twice: emails kept plain, and sealed with a data key."""
    key = DataKey("k" * 43) if request.param == "sealed" else None
    with AccountStore(
        tmp_path / "accounts.sqlite3",
        now=clock,
        always_allowed=frozenset({ADMIN_EMAIL}),
        key=key,
    ) as store:
        yield store


def signed_in(store: AccountStore, email: str = FRIEND, subject: str = "sub-1") -> str:
    if email != ADMIN_EMAIL:
        store.allow_email(email)
    account = store.account_for_google(subject, email)
    return store.start_session(account.id, "web")[1]


# ------------------------------------------------------------------ the store


def test_emails_are_checked_and_kept_in_lower_case() -> None:
    assert normal_email("  Jake.M@Gmail.COM ") == "jake.m@gmail.com"
    for bad in ("", "nobody", "a@b", "two@@x.com", "a b@x.com", "x" * 300 + "@x.com"):
        with pytest.raises(AccountError):
            normal_email(bad)


def test_names_from_emails_are_valid_account_names() -> None:
    assert name_from_email("jake.m@gmail.com") == "jake.m"
    assert name_from_email("__x+tag@gmail.com") == "xtag"
    assert name_from_email("+++@gmail.com") == "user"


def test_only_allowed_emails_and_the_operators_may_sign_in(store: AccountStore) -> None:
    assert store.may_sign_in(ADMIN_EMAIL)
    assert store.may_sign_in(ADMIN_EMAIL.upper())
    assert not store.may_sign_in(FRIEND)
    store.allow_email(" Friend@Example.com ")
    assert store.may_sign_in(FRIEND)
    assert [entry.email for entry in store.allowed_emails()] == [FRIEND]
    store.allow_email(FRIEND)  # twice is once
    assert len(store.allowed_emails()) == 1
    store.disallow_email(FRIEND)
    assert not store.may_sign_in(FRIEND)
    with pytest.raises(AccountNotFoundError):
        store.disallow_email(FRIEND)


def test_a_google_user_gets_one_account_found_again_by_their_google_id(
    store: AccountStore,
) -> None:
    first = store.account_for_google("sub-1", "Jake@example.com")
    assert (first.name, first.email, first.key_hint) == ("jake", "jake@example.com", "google")
    again = store.account_for_google("sub-1", "jake.new@example.com")  # changed at Google
    assert again.id == first.id
    assert again.email == "jake.new@example.com"
    other = store.account_for_google("sub-2", "jake@other.com")
    assert other.id != first.id
    assert other.name == "jake 2"  # names never clash (they are compared without case)
    assert len(store) == 2


def test_an_email_moved_to_another_google_account_follows_the_new_one(
    store: AccountStore,
) -> None:
    old = store.account_for_google("sub-1", FRIEND)
    new = store.account_for_google("sub-2", FRIEND)
    assert new.id != old.id
    assert store.account_by_id(old.id).email is None  # type: ignore[union-attr]
    assert store.account_by_id(new.id).email == FRIEND  # type: ignore[union-attr]


def test_a_session_lets_its_account_in_and_its_token_is_never_stored(
    store: AccountStore, tmp_path: Path
) -> None:
    token = signed_in(store)
    assert looks_like_session(token)
    account = store.authenticate(token)
    assert account is not None
    assert account.email == FRIEND
    assert store.authenticate(token[:-1] + ("A" if token[-1] != "A" else "B")) is None
    with closing(sqlite3.connect(tmp_path / "accounts.sqlite3")) as db:
        dump = "\n".join(db.iterdump())
    assert token not in dump
    assert key_hash(token) in dump


def test_a_session_renews_itself_while_used_and_ends_when_left_alone(
    store: AccountStore, clock: Clock
) -> None:
    token = signed_in(store)
    for _ in range(8):  # used every 20 days: far past the idle limit in all
        clock.advance(timedelta(days=20))
        assert store.authenticate(token) is not None
    assert len(store.sessions_of(store.authenticate(token).id)) == 1  # type: ignore[union-attr]
    unused = signed_in(store, "other@example.com", "sub-2")
    clock.advance(SESSION_IDLE + timedelta(seconds=1))
    assert store.authenticate(unused) is None


def test_no_session_outlives_its_maximum_age(store: AccountStore, clock: Clock) -> None:
    token = signed_in(store)
    used = timedelta()
    while used < SESSION_MAX - timedelta(days=2):
        clock.advance(timedelta(days=1))
        used += timedelta(days=1)
        assert store.authenticate(token) is not None
    clock.advance(timedelta(days=3))
    assert store.authenticate(token) is None


def test_renewal_survives_a_restart(tmp_path: Path, clock: Clock) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path, now=clock) as store:
        token = signed_in(store)
        clock.advance(timedelta(days=25))
        assert store.authenticate(token) is not None
    clock.advance(timedelta(days=25))  # 50 days after sign-in, 25 after its last use
    with AccountStore(path, now=clock) as store:
        assert store.authenticate(token) is not None


def test_an_extension_sign_in_is_remembered_after_it_ends(
    store: AccountStore, clock: Clock
) -> None:
    web = signed_in(store)
    session = store.session_for(web)
    assert session is not None
    account = session.account_id
    assert not store.used_extension(account)
    store.start_session(account, "extension")
    clock.now += timedelta(days=400)
    store.start_session(account, "web")  # clears the sessions that have ended
    assert [s.kind for s in store.sessions_of(account)] == ["web"]
    assert store.used_extension(account)
    store.delete_own(account)
    assert not store.used_extension(account)


def test_taking_an_email_off_the_list_ends_its_sessions_at_once(store: AccountStore) -> None:
    token = signed_in(store)
    digest = key_hash(token)
    assert store.still_valid(digest)
    assert store.disallow_email(FRIEND) == 1
    assert store.authenticate(token) is None
    assert not store.still_valid(digest)
    store.allow_email(FRIEND)  # adding it back doesn't bring the session back
    assert store.authenticate(token) is None


def test_the_operators_own_email_stays_signed_in_off_the_list(store: AccountStore) -> None:
    token = signed_in(store, ADMIN_EMAIL)
    store.allow_email(ADMIN_EMAIL)
    assert store.disallow_email(ADMIN_EMAIL) == 0
    assert store.authenticate(token) is not None


def test_disabling_or_deleting_an_account_ends_its_sessions(store: AccountStore) -> None:
    token = signed_in(store)
    name = store.authenticate(token).name  # type: ignore[union-attr]
    store.set_disabled(name, True)
    assert store.authenticate(token) is None
    store.set_disabled(name, False)
    assert store.authenticate(token) is None  # signed out, not just paused
    token = store.start_session(store.get(name).id, "web")[1]
    store.delete(name)
    assert store.authenticate(token) is None
    with closing(sqlite3.connect(store.path)) as db:
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone() == (0,)


def test_signing_out_ends_one_session_or_all(store: AccountStore) -> None:
    first = signed_in(store)
    account = store.authenticate(first)
    assert account is not None
    second = store.start_session(account.id, "extension")[1]
    assert store.end_session(first)
    assert not store.end_session(first)
    assert store.authenticate(first) is None
    assert store.authenticate(second) is not None
    third = store.start_session(account.id, "web")[1]
    assert store.end_sessions(account.name) == 2
    assert store.authenticate(second) is None
    assert store.authenticate(third) is None


def test_an_account_keeps_at_most_its_newest_sessions(store: AccountStore) -> None:
    tokens = [signed_in(store)]
    account = store.authenticate(tokens[0])
    assert account is not None
    tokens += [store.start_session(account.id, "web")[1] for _ in range(MAX_SESSIONS_PER_ACCOUNT)]
    assert store.authenticate(tokens[0]) is None
    assert all(store.authenticate(token) is not None for token in tokens[1:])
    assert len(store.sessions_of(account.id)) == MAX_SESSIONS_PER_ACCOUNT


def test_a_change_by_another_process_reaches_open_sessions(tmp_path: Path, clock: Clock) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path, now=clock) as server, AccountStore(path, now=clock) as other:
        token = signed_in(server)
        assert server.authenticate(token) is not None
        other.disallow_email(FRIEND)
        assert server.authenticate(token) is None


def test_an_old_accounts_file_is_upgraded_and_keeps_its_accounts(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        db.executescript(
            """
            CREATE TABLE accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                key_hash TEXT NOT NULL UNIQUE,
                key_hint TEXT NOT NULL,
                created_at TEXT NOT NULL,
                disabled_at TEXT,
                last_seen_at TEXT
            );
            PRAGMA user_version=1;
            """
        )
        key = "otc_" + "a" * 43
        db.execute(
            "INSERT INTO accounts (name, key_hash, key_hint, created_at) VALUES (?, ?, ?, ?)",
            ("caleb", key_hash(key), key[:8], "2026-12-11T00:00:00+00:00"),
        )
        db.commit()
    with AccountStore(path) as store:
        account = store.authenticate(key)
        assert account is not None
        assert (account.name, account.email) == ("caleb", None)
        signed_in(store)
    with AccountStore(path) as store:  # opening it again changes nothing
        assert len(store) == 2
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (2,)


def test_a_session_counts_against_its_accounts_limits(store: AccountStore) -> None:
    token = signed_in(store)
    gate = Gate(Settings(environment="test"), store)
    caller = gate.check(token, "1.2.3.4")
    account = store.authenticate(token)
    assert account is not None
    assert caller == gate.check(token, "5.6.7.8")
    assert getattr(caller, "key", None) == f"account:{account.id}"
    assert gate.still_valid(caller)  # type: ignore[arg-type]
    store.end_session(token)
    assert not gate.still_valid(caller)  # type: ignore[arg-type]


# --------------------------------------------------------------- the OAuth steps


def settings(tmp_path: Path, **values: object) -> Settings:
    base: dict[str, object] = {
        "environment": "test",
        "accounts_db": tmp_path / "accounts.sqlite3",
        "google_client_id": CLIENT_ID,
        "google_client_secret": SECRET,
        "public_url": ORIGIN,
        "admin_emails": f"{ADMIN_EMAIL}, ",
        "api_requests_per_minute": 100_000,
        "sleeper_retry_backoff_seconds": 0,
        **values,
    }
    return Settings(**base)  # type: ignore[arg-type]


def id_token(claims: dict[str, Any]) -> str:
    def part(data: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'RS256'})}.{part(claims)}.c2lnbmF0dXJl"


class FakeGoogle:
    """Google's token endpoint: answers with an ID token for ``email``, with the nonce
    of the sign-in it was asked about (read from the authorization URL)."""

    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.email = FRIEND
        self.subject = "google-sub-1"
        self.verified = True
        self.status = 200
        self.extra: dict[str, Any] = {}
        self.nonces: dict[str, str] = {}
        self.requests: list[dict[str, list[str]]] = []

    def authorize(self, url: str) -> tuple[str, str]:
        """What Google does at its sign-in page: returns (state, code)."""
        assert url.startswith(GOOGLE_AUTH_URL + "?")
        query = parse_qs(urlsplit(url).query)
        code = "4/" + secrets.token_urlsafe(16)
        self.nonces[code] = query["nonce"][0]
        return query["state"][0], code

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url) == GOOGLE_TOKEN_URL
        form = parse_qs(request.content.decode())
        self.requests.append(form)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": "invalid_grant"})
        now = int(self.clock.wall())
        claims = {
            "iss": "https://accounts.google.com",
            "aud": CLIENT_ID,
            "sub": self.subject,
            "email": self.email,
            "email_verified": self.verified,
            "iat": now,
            "exp": now + 3600,
            "nonce": self.nonces.get(form["code"][0], "?"),
            **self.extra,
        }
        return httpx.Response(200, json={"id_token": id_token(claims), "access_token": "x"})

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)


@pytest.fixture
def google(clock: Clock) -> FakeGoogle:
    return FakeGoogle(clock)


@pytest.fixture
def signin(tmp_path: Path, clock: Clock, google: FakeGoogle) -> SignIn:
    return SignIn(
        settings(tmp_path),
        monotonic=clock.monotonic,
        wall_clock=clock.wall,
        transport=google.transport,
    )


def test_sign_in_needs_google_accounts_and_an_address(tmp_path: Path) -> None:
    assert settings(tmp_path).signin_problem is None
    assert "GOOGLE_CLIENT" in (settings(tmp_path, google_client_secret=" ").signin_problem or "")
    assert "ACCOUNTS_DB" in (settings(tmp_path, accounts_db=None).signin_problem or "")
    assert "PUBLIC_URL" in (
        settings(tmp_path, public_url="http://example.com").signin_problem or ""
    )
    with pytest.raises(ValueError, match="not set up"):
        SignIn(settings(tmp_path, google_client_id=""))


def test_the_public_address_is_only_ever_an_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert settings(tmp_path, public_url="https://Example.com/app/").public_origin == (
        "https://example.com"
    )
    assert settings(tmp_path, public_url="http://localhost:8000").public_origin == (
        "http://localhost:8000"
    )
    for bad in ("http://example.com", "ftp://x.com", "https://a@b.com", "example.com"):
        assert settings(tmp_path, public_url=bad).public_origin is None, bad
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "ontheclock-production.up.railway.app")
    assert settings(tmp_path, public_url=None).public_origin == (
        "https://ontheclock-production.up.railway.app"
    )
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "evil.com/x?")
    assert settings(tmp_path, public_url=None).public_origin is None


def test_admin_emails_and_extension_ids_are_read_from_lists(tmp_path: Path) -> None:
    read = settings(
        tmp_path, admin_emails=" A@x.com ,b@y.com,,junk", extension_ids="x, " + "a" * 32
    )
    assert read.admin_email_set == frozenset({"a@x.com", "b@y.com"})
    assert read.extension_id_set == frozenset({"a" * 32})
    assert settings(tmp_path).extension_id_set == frozenset({PINNED_EXTENSION_ID})


def test_the_extension_id_is_the_one_its_manifest_key_gives() -> None:
    key = json.loads(MANIFEST.read_text())["key"]
    digest = hashlib.sha256(base64.b64decode(key)).hexdigest()[:32]
    assert "".join(chr(ord("a") + int(c, 16)) for c in digest) == PINNED_EXTENSION_ID


async def test_a_browser_sign_in_asks_google_with_state_nonce_and_pkce(
    signin: SignIn, google: FakeGoogle
) -> None:
    url, binding = signin.start_web("/app/?draft=1")
    query = parse_qs(urlsplit(url).query)
    assert query["client_id"] == [CLIENT_ID]
    assert query["redirect_uri"] == [f"{ORIGIN}/auth/google/callback"]
    assert query["scope"] == ["openid email"]
    assert query["code_challenge_method"] == ["S256"]
    assert len(query["state"][0]) >= 43
    assert len(query["nonce"][0]) >= 32
    state, code = google.authorize(url)
    flow = signin.take_flow(state, binding)
    assert flow.next_path == "/app/?draft=1"
    user = await signin.google_user(code, flow)
    assert (user.email, user.subject) == (FRIEND, "google-sub-1")
    sent = google.requests[0]
    assert sent["client_secret"] == [SECRET]
    assert pkce_challenge(sent["code_verifier"][0]) == query["code_challenge"][0]


def test_a_sign_in_can_be_finished_once_in_the_browser_that_started_it(
    signin: SignIn, google: FakeGoogle, clock: Clock
) -> None:
    url, binding = signin.start_web(None)
    state, _ = google.authorize(url)
    with pytest.raises(SignInError, match="another browser"):
        signin.take_flow(state, "someone-elses-cookie")
    url, binding = signin.start_web(None)
    state, _ = google.authorize(url)
    with pytest.raises(SignInError, match="another browser"):
        signin.take_flow(state, None)
    url, binding = signin.start_web(None)
    state, _ = google.authorize(url)
    signin.take_flow(state, binding)
    with pytest.raises(SignInError, match="expired or was already used"):
        signin.take_flow(state, binding)
    url, binding = signin.start_web(None)
    state, _ = google.authorize(url)
    clock.advance(timedelta(minutes=11))
    with pytest.raises(SignInError, match="expired"):
        signin.take_flow(state, binding)
    for bad in (None, "", "x" * 200):
        with pytest.raises(SignInError):
            signin.take_flow(bad, binding)


def test_only_pages_of_this_server_are_where_a_sign_in_goes_next() -> None:
    assert safe_next("/app/") == "/app/"
    assert safe_next("/admin") == "/admin"
    assert safe_next("/app/?draft=123&slot=2") == "/app/?draft=123&slot=2"
    for bad in (None, "", "https://evil.com", "//evil.com", "/app//evil.com", "/api/v1/x",
                "/app/\\evil", "/app/<script>"):  # fmt: skip
        assert safe_next(bad) == "/app/", bad


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"aud": "someone-else"}, "did not check out"),
        ({"iss": "https://evil.example"}, "did not check out"),
        ({"exp": 1}, "did not check out"),
        ({"nonce": "replayed"}, "did not check out"),
        ({"sub": ""}, "did not check out"),
        ({"iat": 9_999_999_999}, "did not check out"),
        ({"email_verified": "true"}, "no verified email"),
        ({"email": None}, "no verified email"),
    ],
)
async def test_an_id_token_that_does_not_check_out_is_refused(
    signin: SignIn, google: FakeGoogle, change: dict[str, Any], problem: str
) -> None:
    google.extra = change
    url, binding = signin.start_web(None)
    state, code = google.authorize(url)
    with pytest.raises(SignInError, match=problem):
        await signin.google_user(code, signin.take_flow(state, binding))


async def test_google_refusing_or_failing_is_a_sign_in_error(
    tmp_path: Path, signin: SignIn, google: FakeGoogle, clock: Clock
) -> None:
    google.status = 400
    url, binding = signin.start_web(None)
    state, code = google.authorize(url)
    with pytest.raises(SignInError, match="did not accept"):
        await signin.google_user(code, signin.take_flow(state, binding))

    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow", request=request)

    def garbage(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id_token": "not.a-jwt"})

    for handler, problem in ((broken, "could not be reached"), (garbage, "could not be read")):
        other = SignIn(
            settings(tmp_path), monotonic=clock.monotonic, transport=httpx.MockTransport(handler)
        )
        url, binding = other.start_web(None)
        state, code = google.authorize(url)
        with pytest.raises(SignInError, match=problem):
            await other.google_user(code, other.take_flow(state, binding))
    with pytest.raises(SignInError, match="no sign-in code"):
        await signin.google_user("", signin.take_flow(*_started(signin, google)))


def _started(signin: SignIn, google: FakeGoogle) -> tuple[str, str]:
    url, binding = signin.start_web(None)
    return google.authorize(url)[0], binding


def test_only_the_allowed_extension_may_start_a_sign_in(signin: SignIn) -> None:
    challenge = pkce_challenge("v" * 50)
    assert signin.start_extension(EXT_REDIRECT, challenge, "s" * 20).startswith(GOOGLE_AUTH_URL)
    for redirect in (
        f"https://{'b' * 32}.chromiumapp.org/",
        "https://evil.com/",
        f"https://{PINNED_EXTENSION_ID}.chromiumapp.org.evil.com/",
        f"http://{PINNED_EXTENSION_ID}.chromiumapp.org/",
    ):
        with pytest.raises(SignInError, match="not allowed"):
            signin.start_extension(redirect, challenge, "s" * 20)
    for bad_challenge, bad_state in ((challenge[:-1], "s" * 20), (challenge, "short")):
        with pytest.raises(SignInError, match="malformed"):
            signin.start_extension(EXT_REDIRECT, bad_challenge, bad_state)


def test_the_extensions_code_needs_its_verifier_and_works_once(
    signin: SignIn, google: FakeGoogle, clock: Clock
) -> None:
    verifier = secrets.token_urlsafe(48)
    url = signin.start_extension(EXT_REDIRECT, pkce_challenge(verifier), "s" * 20)
    flow = signin.take_flow(google.authorize(url)[0], None)  # no cookie needed
    code = signin.handoff(7, flow)
    assert signin.redeem(code, secrets.token_urlsafe(48)) is None  # wrong verifier...
    assert signin.redeem(code, verifier) is None  # ...used it up
    code = signin.handoff(7, flow)
    assert signin.redeem(code, verifier) == 7
    assert signin.redeem(code, verifier) is None
    code = signin.handoff(7, flow)
    clock.advance(timedelta(minutes=3))
    assert signin.redeem(code, verifier) is None
    assert signin.redeem("", verifier) is None
    assert signin.redeem(code, "short") is None


def test_pending_sign_ins_are_bounded(signin: SignIn) -> None:
    for _ in range(MAX_PENDING + 50):
        signin.start_web(None)
    assert len(signin) == MAX_PENDING


def test_sign_ins_are_counted_by_place(signin: SignIn, google: FakeGoogle) -> None:
    url, binding = signin.start_web(None, "198.51.100.7")
    for _ in range(PENDING_PER_ADDRESS * 3):
        signin.start_web(None, "203.0.113.9")
    assert len(signin) == PENDING_PER_ADDRESS + 1
    assert signin.take_flow(google.authorize(url)[0], binding) is not None


def test_a_place_keeps_its_newest_sign_ins_only(signin: SignIn, google: FakeGoogle) -> None:
    first = signin.start_web(None, "203.0.113.9")
    for _ in range(PENDING_PER_ADDRESS):
        signin.start_web(None, "203.0.113.9")
    assert len(signin) == PENDING_PER_ADDRESS
    with pytest.raises(SignInError, match="expired"):
        signin.take_flow(google.authorize(first[0])[0], first[1])


def test_a_place_may_start_up_to_its_limit(signin: SignIn) -> None:
    for _ in range(PENDING_PER_ADDRESS - 1):
        signin.start_web(None, "192.0.2.50")
    assert len(signin) == PENDING_PER_ADDRESS - 1


def test_the_total_limit_is_kept_by_place(
    signin: SignIn, google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ontheclock import signin as module

    monkeypatch.setattr(module, "MAX_PENDING", 30)
    monkeypatch.setattr(module, "PENDING_PER_ADDRESS", 20)
    person = signin.start_web(None, "198.51.100.1")
    for n in range(20):
        signin.start_web(None, f"203.0.113.{n}")
    for _ in range(20):
        signin.start_web(None, "203.0.113.200")
    assert len(signin) <= 30
    state, _ = google.authorize(person[0])
    assert signin.take_flow(state, person[1]) is not None


def test_finished_sign_ins_free_their_place(signin: SignIn, google: FakeGoogle) -> None:
    for _ in range(PENDING_PER_ADDRESS):
        url, binding = signin.start_web(None, "192.0.2.77")
        signin.take_flow(google.authorize(url)[0], binding)
    assert len(signin) == 0
    url, binding = signin.start_web(None, "192.0.2.77")
    assert signin.take_flow(google.authorize(url)[0], binding) is not None


# --------------------------------------------------------------- through the API


@pytest.fixture
def api(
    tmp_path: Path, google: FakeGoogle, clock: Clock, fake_sleeper: FakeSleeperAPI
) -> Iterator[TestClient]:
    fake_sleeper.load_scenario("league_snake_3rr")
    app = create_app(settings(tmp_path))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        app.state.signin = SignIn(
            settings(tmp_path),
            monotonic=clock.monotonic,
            wall_clock=clock.wall,
            transport=google.transport,
        )
        yield client


def accounts(api: TestClient) -> AccountStore:
    store: AccountStore = api.app.state.accounts  # type: ignore[attr-defined]
    return store


def browser_sign_in(api: TestClient, google: FakeGoogle, next_path: str = "/app/") -> Any:
    started = api.get("/auth/google/start", params={"next": next_path})
    assert started.status_code == 302
    state, code = google.authorize(started.headers["location"])
    return api.get("/auth/google/callback", params={"state": state, "code": code})


SAME_SITE = {"Origin": ORIGIN}


def test_an_invited_browser_signs_in_and_uses_the_api_with_its_cookie(
    api: TestClient, google: FakeGoogle
) -> None:
    assert api.get(CONTEXT).status_code == 401
    assert api.get("/auth/me").json() == {
        "signedIn": False,
        "google": True,
        "email": None,
        "name": None,
        "admin": False,
        "extension": False,
        "signup": "invite",
        "features": [],
        "frontResults": False,
        "statsPublic": False,
    }
    accounts(api).allow_email(FRIEND)
    done = browser_sign_in(api, google, "/app/?draft=1180000000000000101")
    assert done.status_code == 303
    assert done.headers["location"] == "/app/?draft=1180000000000000101"
    cookies = [line for line in done.headers.get_list("set-cookie")]
    session = next(line for line in cookies if line.startswith(SESSION_COOKIE))
    for attribute in ("Secure", "HttpOnly", "SameSite=lax", "Path=/"):
        assert attribute in session
    assert "Domain" not in session
    assert any(line.startswith(f"{FLOW_COOKIE}=") and "Max-Age=0" in line for line in cookies)
    assert api.get(CONTEXT).status_code == 200
    me = api.get("/auth/me").json()
    assert (me["signedIn"], me["email"], me["admin"]) == (True, FRIEND, False)
    assert me["extension"] is False


def test_someone_not_invited_gets_the_invite_only_page_and_no_account(
    api: TestClient, google: FakeGoogle
) -> None:
    google.email = "stranger@example.com"
    done = browser_sign_in(api, google)
    assert done.status_code == 403
    assert "invite only" in done.text
    assert "stranger@example.com" in done.text
    assert SESSION_COOKIE not in done.headers.get("set-cookie", "")
    assert len(accounts(api)) == 0
    assert "default-src 'none'" in done.headers["content-security-policy"]


def test_a_sign_in_finished_in_another_browser_or_twice_is_refused(
    api: TestClient, google: FakeGoogle
) -> None:
    accounts(api).allow_email(FRIEND)
    started = api.get("/auth/google/start")
    state, code = google.authorize(started.headers["location"])
    api.cookies.clear()  # an attacker's browser: no flow cookie
    refused = api.get("/auth/google/callback", params={"state": state, "code": code})
    assert refused.status_code == 400
    assert google.requests == []  # Google was never asked
    assert api.get("/auth/google/callback", params={"state": "made-up"}).status_code == 400


def test_a_sign_in_that_came_back_without_its_cookie_says_what_an_iphone_does(
    api: TestClient, google: FakeGoogle
) -> None:
    start = api.get("/auth/google/start")
    state, code = google.authorize(start.headers["location"])
    api.cookies.clear()  # an iPhone's sign-in sheet has its own, empty, cookies
    refused = api.get("/auth/google/callback", params={"state": state, "code": code})
    assert refused.status_code == 400
    assert SESSION_COOKIE not in api.cookies
    assert "started in another browser" in refused.text
    assert (
        "On an iPhone: close this page, then sign in in Safari, remove the app from your "
        "Home Screen and add it again."
    ) in refused.text


def test_another_failed_sign_in_keeps_to_its_own_words(api: TestClient, google: FakeGoogle) -> None:
    """The iPhone sentence is only for a missing cookie: not for a wrong one, nor for a
    link that is used up while the browser still has its cookie."""
    start = api.get("/auth/google/start")
    state, code = google.authorize(start.headers["location"])
    api.cookies.clear()
    api.cookies.set(FLOW_COOKIE, "someone-elses-cookie")
    wrong = api.get("/auth/google/callback", params={"state": state, "code": code})
    api.cookies.set(FLOW_COOKIE, "someone-elses-cookie")
    used = api.get("/auth/google/callback", params={"state": "made-up", "code": code})
    for answer in (wrong, used):
        assert answer.status_code == 400
        assert "On an iPhone" not in answer.text


def test_no_cookie_a_browser_sends_reaches_the_log(
    api: TestClient, google: FakeGoogle, caplog: pytest.LogCaptureFixture
) -> None:
    """The League page's carry cookie holds a league and a username, and comes with every
    request for that page's files; the sign-in cookies are secrets."""
    caplog.set_level(logging.DEBUG)
    carried = "lineup%2Fsleeper%2F1179000000000000001%2FSomeManager42"
    headers = {"Cookie": f"otc_carry={carried}; {SESSION_COOKIE}=secret-session-value"}
    api.get("/app/league/", headers=headers)
    api.get("/auth/google/callback", params={"state": "made-up"}, headers=headers)
    api.get("/auth/me", headers=headers)
    for value in (carried, "SomeManager42", "secret-session-value"):
        assert value not in caplog.text


def test_a_cancelled_sign_in_changes_nothing(api: TestClient, google: FakeGoogle) -> None:
    started = api.get("/auth/google/start")
    state, _ = google.authorize(started.headers["location"])
    done = api.get("/auth/google/callback", params={"state": state, "error": "access_denied"})
    assert done.status_code == 400
    assert "cancelled" in done.text
    assert google.requests == []


def test_a_turned_off_account_cannot_sign_in(api: TestClient, google: FakeGoogle) -> None:
    store = accounts(api)
    store.allow_email(FRIEND)
    account = store.account_for_google(google.subject, FRIEND)
    store.set_disabled(account.name, True)
    done = browser_sign_in(api, google)
    assert done.status_code == 403
    assert api.get(CONTEXT).status_code == 401


def test_the_cookie_is_refused_on_a_change_from_another_site(
    api: TestClient, google: FakeGoogle
) -> None:
    accounts(api).allow_email(FRIEND)
    browser_sign_in(api, google)
    assert api.post("/auth/signout", headers={"Origin": "https://evil.example"}).status_code == 403
    assert api.post("/auth/signout").status_code == 403  # no Origin, no Sec-Fetch-Site
    assert api.get(CONTEXT).status_code == 200  # still signed in
    assert api.post("/auth/signout", headers=SAME_SITE).status_code == 204
    assert api.get(CONTEXT).status_code == 401


def test_the_extension_signs_in_with_its_own_code_and_verifier(
    api: TestClient, google: FakeGoogle
) -> None:
    accounts(api).allow_email(FRIEND)
    verifier = secrets.token_urlsafe(48)
    started = api.get(
        "/auth/google/start",
        params={
            "client": "extension",
            "redirect_uri": EXT_REDIRECT,
            "code_challenge": pkce_challenge(verifier),
            "state": "extension-state-123",
        },
    )
    assert started.status_code == 302
    assert FLOW_COOKIE not in started.headers.get("set-cookie", "")
    state, code = google.authorize(started.headers["location"])
    api.cookies.clear()  # the extension's sign-in window shares nothing with it
    back = api.get("/auth/google/callback", params={"state": state, "code": code})
    assert back.status_code == 302
    sent_back = urlsplit(back.headers["location"])
    assert f"{sent_back.scheme}://{sent_back.netloc}{sent_back.path}" == EXT_REDIRECT
    query = parse_qs(sent_back.query)
    assert query["state"] == ["extension-state-123"]
    assert SESSION_COOKIE not in back.headers.get("set-cookie", "")
    wrong = api.post(
        "/auth/extension/token",
        json={"code": query["code"][0], "verifier": secrets.token_urlsafe(48)},
    )
    assert wrong.status_code == 401
    # The wrong verifier used the code up: the extension must start again.
    again = api.post("/auth/extension/token", json={"code": query["code"][0], "verifier": verifier})
    assert again.status_code == 401


def extension_session(api: TestClient, google: FakeGoogle) -> str:
    verifier = secrets.token_urlsafe(48)
    started = api.get(
        "/auth/google/start",
        params={"client": "extension", "redirect_uri": EXT_REDIRECT,
                "code_challenge": pkce_challenge(verifier), "state": "extension-state-123"},
    )  # fmt: skip
    state, code = google.authorize(started.headers["location"])
    back = api.get("/auth/google/callback", params={"state": state, "code": code})
    code = parse_qs(urlsplit(back.headers["location"]).query)["code"][0]
    answer = api.post("/auth/extension/token", json={"code": code, "verifier": verifier})
    assert answer.status_code == 200
    body = answer.json()
    assert (body["email"], body["expiresInDays"]) == (FRIEND, 30)
    token: str = body["token"]
    return token


def test_the_extensions_session_is_a_bearer_token_that_signs_out(
    api: TestClient, google: FakeGoogle
) -> None:
    accounts(api).allow_email(FRIEND)
    token = extension_session(api, google)
    api.cookies.clear()
    bearer = {"Authorization": f"Bearer {token}"}
    assert api.get(CONTEXT, headers=bearer).status_code == 200
    assert api.get("/auth/me", headers=bearer).json()["email"] == FRIEND
    assert api.post("/auth/signout", headers=bearer).status_code == 204
    assert api.get(CONTEXT, headers=bearer).status_code == 401


def test_an_extension_not_invited_is_told_why_at_its_own_address(
    api: TestClient, google: FakeGoogle
) -> None:
    verifier = secrets.token_urlsafe(48)
    started = api.get(
        "/auth/google/start",
        params={"client": "extension", "redirect_uri": EXT_REDIRECT,
                "code_challenge": pkce_challenge(verifier), "state": "extension-state-123"},
    )  # fmt: skip
    state, code = google.authorize(started.headers["location"])
    back = api.get("/auth/google/callback", params={"state": state, "code": code})
    assert back.status_code == 302
    query = parse_qs(urlsplit(back.headers["location"]).query)
    assert query == {"error": ["not_invited"], "state": ["extension-state-123"]}


def test_another_extension_is_refused_before_google(api: TestClient) -> None:
    started = api.get(
        "/auth/google/start",
        params={"client": "extension", "redirect_uri": f"https://{'c' * 32}.chromiumapp.org/",
                "code_challenge": pkce_challenge("v" * 50), "state": "s" * 20},
    )  # fmt: skip
    assert started.status_code == 400


def test_sign_in_steps_are_rate_limited_per_address(api: TestClient) -> None:
    answers = [api.get("/auth/google/start").status_code for _ in range(40)]
    assert answers.count(302) == 30
    assert answers[-1] == 429


def test_the_front_page_results_switch_is_off_unless_the_server_turns_it_on(
    tmp_path: Path,
) -> None:
    for value, expected in ((None, False), (True, True)):
        extra = {} if value is None else {"front_results": value}
        app = create_app(settings(tmp_path, **extra))
        with TestClient(app, base_url=ORIGIN, follow_redirects=False) as api:
            assert api.get("/auth/me").json()["frontResults"] is expected


def test_a_server_without_google_says_so(tmp_path: Path) -> None:
    app = create_app(settings(tmp_path, google_client_id=None))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as api:
        assert api.get("/auth/me").json()["google"] is False
        assert api.get("/auth/google/start").status_code == 404
        assert api.get("/auth/google/callback").status_code == 404
        assert (
            api.post("/auth/extension/token", json={"code": "x", "verifier": "v" * 43}).status_code
            == 404
        )


# ------------------------------------------------------------- the websocket


def socket_with(headers: dict[str, str], cookie: str | None, app: Any) -> WebSocket:
    raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    if cookie is not None:
        raw.append((b"cookie", f"{SESSION_COOKIE}={cookie}".encode()))
    scope = {"type": "websocket", "path": "/x", "headers": raw, "scheme": "wss",
             "server": ("testserver", 443), "query_string": b"", "app": app}  # fmt: skip

    async def nothing() -> dict[str, Any]:
        return {}

    async def ignore(message: Any) -> None:
        return None

    return WebSocket(scope, nothing, ignore)


def test_a_websocket_uses_the_cookie_only_from_this_servers_pages(tmp_path: Path) -> None:
    app = create_app(settings(tmp_path))
    token = "ots_" + "a" * 43
    assert websocket_session(socket_with({"Origin": ORIGIN}, token, app)) == token
    assert websocket_session(socket_with({"Origin": "https://evil.example"}, token, app)) is None
    assert websocket_session(socket_with({}, token, app)) is None
    assert websocket_session(socket_with({"Origin": ORIGIN}, "otc_nope", app)) is None
    local = create_app(settings(tmp_path, public_url=None))
    assert websocket_session(socket_with({"Origin": "https://testserver"}, token, local)) == token


def test_the_channel_lets_in_a_signed_in_browser_without_a_token(
    api: TestClient, google: FakeGoogle
) -> None:
    accounts(api).allow_email(FRIEND)
    browser_sign_in(api, google)
    # The test client speaks ws://, so it won't send the Secure cookie by itself.
    cookie = f"{SESSION_COOKIE}={api.cookies[SESSION_COOKIE]}"
    channel = "/api/v1/sleeper/drafts/1180000000000000101/channel"
    with api.websocket_connect(channel, headers={"Origin": ORIGIN, "Cookie": cookie}) as socket:
        socket.send_json({})
        assert socket.receive_json()["type"] == "live"
    evil = {"Origin": "https://evil.example", "Cookie": cookie}
    with api.websocket_connect(channel, headers=evil) as socket:
        socket.send_json({})
        with pytest.raises(WebSocketDisconnect) as refused:
            socket.receive_json()
        assert refused.value.code == 4401


# ---------------------------------------------------------------- the admin page


def admin_signed_in(api: TestClient, google: FakeGoogle) -> str:
    google.email, google.subject = ADMIN_EMAIL, "admin-sub"
    assert browser_sign_in(api, google).status_code == 303
    token: str = api.cookies[SESSION_COOKIE]
    return form_token(token)


def test_the_admin_page_is_only_for_the_operator(api: TestClient, google: FakeGoogle) -> None:
    assert api.get("/admin").headers["location"] == "/auth/google/start?next=/admin"
    accounts(api).allow_email(FRIEND)
    browser_sign_in(api, google)
    assert api.get("/admin").status_code == 403
    api.cookies.clear()
    admin_signed_in(api, google)
    page = api.get("/admin")
    assert page.status_code == 200
    assert FRIEND in page.text
    assert "form-action 'self'" in page.headers["content-security-policy"]


def test_the_operator_adds_and_removes_people_and_signs_them_out(
    api: TestClient, google: FakeGoogle
) -> None:
    csrf = admin_signed_in(api, google)
    form = {"email": FRIEND, "csrf": csrf}
    added = api.post("/admin/allow", data=form, headers=SAME_SITE)
    assert added.status_code == 303
    assert accounts(api).may_sign_in(FRIEND)
    assert "Added" in api.get(added.headers["location"]).text
    friend = accounts(api).account_for_google("friend-sub", FRIEND)
    token = accounts(api).start_session(friend.id, "extension")[1]
    removed = api.post("/admin/disallow", data=form, headers=SAME_SITE)
    assert removed.status_code == 303
    assert accounts(api).authenticate(token) is None
    accounts(api).allow_email(FRIEND)
    token = accounts(api).start_session(friend.id, "extension")[1]
    api.post("/admin/signout", data={"name": friend.name, "csrf": csrf}, headers=SAME_SITE)
    assert accounts(api).authenticate(token) is None
    api.post("/admin/disable", data={"name": friend.name, "csrf": csrf}, headers=SAME_SITE)
    assert accounts(api).get(friend.name).disabled
    api.post("/admin/enable", data={"name": friend.name, "csrf": csrf}, headers=SAME_SITE)
    assert not accounts(api).get(friend.name).disabled
    bad = api.post("/admin/allow", data={"email": "nope", "csrf": csrf}, headers=SAME_SITE)
    assert "not an email" in api.get(bad.headers["location"]).text


@pytest.mark.parametrize(
    ("headers", "form"),
    [
        ({"Origin": "https://evil.example"}, lambda csrf: {"email": FRIEND, "csrf": csrf}),
        ({}, lambda csrf: {"email": FRIEND, "csrf": csrf}),
        (SAME_SITE, lambda csrf: {"email": FRIEND}),
        # One character changed (a token that ends in "0" must not be "forged" into itself).
        (
            SAME_SITE,
            lambda csrf: {"email": FRIEND, "csrf": csrf[:-1] + ("1" if csrf[-1] == "0" else "0")},
        ),
    ],
)
def test_a_forged_admin_form_changes_nothing(
    api: TestClient,
    google: FakeGoogle,
    headers: dict[str, str],
    form: Callable[[str], dict[str, str]],
) -> None:
    csrf = admin_signed_in(api, google)
    answer = api.post("/admin/allow", data=form(csrf), headers=headers)
    assert answer.status_code == 403
    assert not accounts(api).may_sign_in(FRIEND)


def test_page_text_is_escaped(api: TestClient, google: FakeGoogle) -> None:
    admin_signed_in(api, google)
    page = api.get("/admin", params={"note": "<script>alert(1)</script>"})
    assert "<script>" not in page.text
    assert re.search(r"&lt;script&gt;", page.text)


def test_a_cancelled_sign_in_offers_one_way_back_to_where_it_was_going(
    api: TestClient, google: FakeGoogle
) -> None:
    start = api.get("/auth/google/start", params={"next": "/app/league/"})
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    done = api.get("/auth/google/callback", params={"state": state, "error": "access_denied"})
    assert done.text.count('class="button primary"') == 1
    assert 'href="/auth/google/start?next=%2Fapp%2Fleague%2F">Try again</a>' in done.text


def test_a_blocked_cookie_says_what_to_allow_and_leaves_iphones_out_of_it_elsewhere(
    api: TestClient, google: FakeGoogle
) -> None:
    for agent, iphone_line in (("Mozilla/5.0 (Windows NT 10.0)", False), ("iPhone", True)):
        start = api.get("/auth/google/start")
        state, code = google.authorize(start.headers["location"])
        api.cookies.clear()
        refused = api.get(
            "/auth/google/callback",
            params={"state": state, "code": code},
            headers={"user-agent": agent},
        )
        assert "Allow cookies for this site, then try again." in refused.text
        assert ("On an iPhone" in refused.text) is iphone_line
