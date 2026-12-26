"""The practice routes' guards: body sizes, query bounds, and what each refusal answers."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from starlette.requests import Request
from starlette.types import Message

from ontheclock.adapters.errors import PlatformUnavailableError
from ontheclock.api.practice import (
    MAX_BODY_BYTES,
    PracticePick,
    _body,
    _parse,
    _refused,
    get_practice,
)
from ontheclock.practice.drafts import (
    NotYourTurnError,
    PlayerUnavailableError,
    PracticeError,
    TooManyPracticeDraftsError,
)
from ontheclock.practice.league import PracticeSettings
from ontheclock.prediction.live import PredictionUnavailableError
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_practice import PRACTICE, practice_api, start


def request(chunks: Sequence[bytes], length: str | None = None, app: object = None) -> Request:
    headers = [] if length is None else [(b"content-length", length.encode())]
    messages: list[Message] = [
        {"type": "http.request", "body": chunk, "more_body": i < len(chunks) - 1}
        for i, chunk in enumerate(chunks)
    ] or [{"type": "http.request", "body": b"", "more_body": False}]

    async def receive() -> Message:
        return messages.pop(0)

    scope = {"type": "http", "method": "POST", "headers": headers, "app": app}
    return Request(scope, receive)


# --------------------------------------------------------------------- the body


async def test_a_body_of_the_most_bytes_is_read() -> None:
    full = b"x" * MAX_BODY_BYTES
    assert MAX_BODY_BYTES == 4096
    assert await _body(request([full], str(MAX_BODY_BYTES))) == full
    assert await _body(request([full[:1000], full[1000:]])) == full  # no length said
    assert await _body(request([b"{}"])) == b"{}"


@pytest.mark.parametrize(
    ("chunks", "length"),
    [
        ([b"x"], str(MAX_BODY_BYTES + 1)),  # said too long: refused before reading
        ([b"x"], "ten"),
        ([b"x"], "-1"),
        ([b"x" * 4000, b"x" * 97], None),  # too long as it comes
        ([b"x" * (MAX_BODY_BYTES + 1)], "10"),  # longer than it said
    ],
)
async def test_a_body_too_long_is_a_413(chunks: list[bytes], length: str | None) -> None:
    with pytest.raises(HTTPException) as refused:
        await _body(request(chunks, length))
    assert refused.value.status_code == 413
    assert refused.value.detail == "the body may be at most 4096 bytes"


async def test_an_unreadable_body_lists_at_most_five_problems() -> None:
    body = (
        b'{"teams": 99, "bench": 99, "flex": 9, "lineup": "x", "scoring": "x", "slot": 99,'
        b' "kicker": "maybe"}'
    )
    with pytest.raises(HTTPException) as refused:
        await _parse(request([body]), PracticeSettings)
    assert refused.value.status_code == 422
    detail = str(refused.value.detail)
    assert detail.startswith("unreadable request: teams less_than_equal; lineup literal_error")
    assert detail.count("; ") == 4
    with pytest.raises(HTTPException) as missing:
        await _parse(request([b"{}"]), PracticePick)
    assert missing.value.detail == "unreadable request: playerId missing"


# ---------------------------------------------------------------- the refusals


def test_a_server_without_practice_drafts_says_so() -> None:
    with pytest.raises(HTTPException) as refused:
        get_practice(request([], app=FastAPI()))
    assert refused.value.status_code == 503
    assert refused.value.detail == "practice drafts are not available here"


@pytest.mark.parametrize(
    ("error", "status", "retry"),
    [
        (TooManyPracticeDraftsError("full"), 503, "60"),
        (NotYourTurnError("wait"), 409, None),
        (PlayerUnavailableError("gone"), 409, None),
        (PredictionUnavailableError("no model"), 422, None),
        (PracticeError("bad"), 422, None),
    ],
)
def test_each_refusal_has_its_status(error: Exception, status: int, retry: str | None) -> None:
    answer = _refused(error)
    assert answer.status_code == status
    # A sentence for the page: a capital first, a full stop last.
    assert answer.detail == f"{str(error).capitalize()}."
    assert (answer.headers or {}).get("Retry-After") == retry


def test_a_size_the_models_lack_is_said_in_the_persons_words() -> None:
    error = PredictionUnavailableError("drafts with 17 teams are not predicted yet (...)")
    assert _refused(error).detail == "Practice takes leagues of 8 to 16 teams."


def test_sleeper_failing_is_a_503() -> None:
    answer = _refused(PlatformUnavailableError("down"))
    assert answer.status_code == 503
    assert answer.detail == "Sleeper is unavailable: down"


# --------------------------------------------------------------- the queries


def test_the_players_query_is_bounded(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with practice_api(tmp_path) as api:
        draft_id = start(api)["draftId"]
        players = f"{PRACTICE}/{draft_id}/players"
        assert len(api.get(players).json()["players"]) == 60
        assert len(api.get(players, params={"limit": 300}).json()["players"]) > 60
        assert api.get(players, params={"limit": 301}).status_code == 422
        assert api.get(players, params={"limit": 0}).status_code == 422
        assert api.get(players, params={"q": "x" * 40}).status_code == 200
        assert api.get(players, params={"q": "x" * 41}).status_code == 422
        pick = f"{PRACTICE}/{draft_id}/pick"
        # The longest id is read (and is nobody); one longer is not.
        assert api.post(pick, json={"playerId": "x" * 40}).status_code == 409
        assert api.post(pick, json={"playerId": "x" * 41}).status_code == 422
        assert api.post(pick, json={"playerId": ""}).status_code == 422
        assert api.post(pick, json={"playerId": "x"}).status_code == 409
