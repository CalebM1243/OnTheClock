"""The sign-in pages and the extension's code exchange, where no test noticed a break:
who is turned away between the two steps, the limits on tries, what the admin page lists."""

from __future__ import annotations

import secrets
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from ontheclock.signin import pkce_challenge
from tests.unit.test_signin import (
    EXT_REDIRECT,
    FRIEND,
    FakeGoogle,
    accounts,
    admin_signed_in,
    api,
    browser_sign_in,
    clock,
    google,
)

__all__ = ["api", "clock", "google"]
"""Fixtures of ``test_signin``, used here."""


def _code(client: TestClient, asked: FakeGoogle) -> dict[str, str]:
    """What the extension holds after Google sent the person back: its one-use code."""
    verifier = secrets.token_urlsafe(48)
    started = client.get(
        "/auth/google/start",
        params={"client": "extension", "redirect_uri": EXT_REDIRECT,
                "code_challenge": pkce_challenge(verifier), "state": "extension-state-123"},
    )  # fmt: skip
    state, code = asked.authorize(started.headers["location"])
    back = client.get("/auth/google/callback", params={"state": state, "code": code})
    return {
        "code": parse_qs(urlsplit(back.headers["location"]).query)["code"][0],
        "verifier": verifier,
    }


def _exchange(client: TestClient, held: dict[str, str]) -> Any:
    return client.post("/auth/extension/token", json=held)


@pytest.mark.parametrize("gone", ["disabled", "deleted", "no email"])
def test_the_extensions_code_lets_in_no_account_that_was_turned_away_since(
    api: TestClient,
    google: FakeGoogle,
    gone: str,
) -> None:
    store = accounts(api)
    store.allow_email(FRIEND)
    held = _code(api, google)
    [account] = store.accounts()
    if gone == "disabled":
        store.set_disabled(account.name, True)
    elif gone == "deleted":
        store.delete_own(account.id)
    else:  # his address moved to another Google account
        store.account_for_google("another-sub", FRIEND)
    answer = _exchange(api, held)
    assert answer.status_code == 401
    assert "Sign in again" in answer.json()["detail"]
    assert store.sessions_of(account.id) == []


def test_guessing_codes_or_asking_who_is_signed_in_is_limited(api: TestClient) -> None:
    guess = {"code": "guess", "verifier": "v" * 43}
    answers = [_exchange(api, guess).status_code for _ in range(40)]
    assert (answers[0], answers[-1]) == (401, 429)
    assert api.get("/auth/me").status_code == 429


def test_only_the_operator_is_told_they_run_the_server(
    api: TestClient,
    google: FakeGoogle,
) -> None:
    admin_signed_in(api, google)
    assert api.get("/auth/me").json()["admin"] is True


def test_the_admin_page_lists_accounts_and_offers_what_can_be_done(
    api: TestClient,
    google: FakeGoogle,
) -> None:
    store = accounts(api)
    store.allow_email(FRIEND)
    friend = store.account_for_google("friend-sub", FRIEND)
    admin_signed_in(api, google)
    row = _row(api, friend.name)
    assert "never" in row
    assert "Turn off" in row
    assert "Sign out" not in row  # signed in nowhere
    store.start_session(friend.id, "extension")
    assert "Sign out" in _row(api, friend.name)
    store.set_disabled(friend.name, True)
    assert "Turn on" in _row(api, friend.name)
    assert "No accounts yet" not in api.get("/admin").text


def _row(client: TestClient, name: str) -> str:
    [row] = [r for r in client.get("/admin").text.split("<tr>") if f"<td>{name}</td>" in r]
    return row


def test_a_refused_browser_sign_in_offers_another_try_and_a_missing_setup_does_not(
    api: TestClient,
    google: FakeGoogle,
) -> None:
    google.email = "stranger@example.com"
    assert "Use another account" in browser_sign_in(api, google).text
    api.app.state.signin = None  # type: ignore[attr-defined]
    page = api.get("/auth/google/start")
    assert page.status_code == 404
    assert "Sign in again" not in page.text
    assert "Use another account" not in page.text


def test_only_the_operators_account_is_told_it_may_open_the_admin_page(
    api: TestClient, google: FakeGoogle
) -> None:
    accounts(api).allow_email(FRIEND)
    browser_sign_in(api, google)
    friend = api.get("/auth/me").json()
    assert (friend["signedIn"], friend["admin"]) == (True, False)
    api.cookies.clear()
    admin_signed_in(api, google)
    assert api.get("/auth/me").json()["admin"] is True
