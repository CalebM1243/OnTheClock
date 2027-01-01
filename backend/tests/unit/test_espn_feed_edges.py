"""The edges of starting and feeding a live ESPN draft (issue #2437): whose draft list is
kept, a batch that brings no pick, and a message of exactly the largest size. Made-up
league."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import HTTPException, Request

from ontheclock.api import espn as route
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import sleeper_players_payload
from tests.unit.test_api_espn import (
    FEEDS,
    account_headers,
    espn_api,
    owner_line,
    start,
    start_body,
)


@pytest.fixture(autouse=True)
def players(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()


@pytest.mark.parametrize(
    ("signed_in", "with_players", "kept"),
    [(True, True, 1), (True, False, 0), (False, True, 0)],
    ids=["an account with a list", "an account with none", "no account"],
)
def test_the_draft_list_is_kept_only_for_an_account_that_sent_one(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    signed_in: bool,
    with_players: bool,
    kept: int,
) -> None:
    saved: list[object] = []

    async def keep(*given: object) -> None:
        saved.append(given)

    monkeypatch.setattr(route, "_keep_draft_list", keep)
    path = tmp_path / "accounts.sqlite3"
    (account,) = account_headers(path, "ann")
    shared = {"Authorization": f"Bearer {'t' * 40}"}
    body = start_body() if with_players else {**start_body(), "players": []}
    with espn_api(accounts_db=path, api_token="t" * 40) as api:
        answer = api.post(FEEDS, json=body, headers=account if signed_in else shared)
        assert answer.status_code == 201, answer.text
    assert len(saved) == kept


def test_a_batch_that_brings_no_pick_notes_no_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    noted: list[int] = []

    def note(request: Any, background: Any, platform: str, key: str, picks: int, **_: Any) -> None:
        noted.append(picks)

    monkeypatch.setattr(route, "note_draft_reading", note)
    with espn_api() as api:
        started = start(api)

        def push(*lines: str) -> None:
            body = {"writeKey": started["writeKey"], "lines": list(lines)}
            answer = api.post(f"{FEEDS}/{started['feedId']}/frames", json=body)
            assert answer.status_code == 200, answer.text

        push("PING 1")  # words from the room, but no pick yet
        assert noted == []
        push(owner_line(started["context"], 1, 4429795))
        assert noted == [1]
        push()  # nothing new, though the feed has a pick
        assert noted == [1]


class _Sent:
    """A request with these headers, sending this body."""

    def __init__(self, body: bytes, headers: dict[str, str]) -> None:
        self.headers, self._body = headers, body

    async def stream(self) -> AsyncIterator[bytes]:
        yield self._body


def _read(body: bytes, headers: dict[str, str]) -> bytes:
    return asyncio.run(route._body(cast("Request", _Sent(body, headers)), 10))


@pytest.mark.parametrize("declared", [True, False], ids=["declared", "undeclared"])
def test_a_message_of_exactly_the_largest_size_is_read(declared: bool) -> None:
    def headers(size: int) -> dict[str, str]:
        return {"content-length": str(size)} if declared else {}

    assert _read(b"x" * 10, headers(10)) == b"x" * 10
    with pytest.raises(HTTPException) as said:
        _read(b"x" * 11, headers(11))
    assert said.value.status_code == 413
