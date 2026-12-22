"""The body ceiling's exact edges (``api/body_limit.py``), driven straight through the
middleware: the ceiling's size, a declared length's digits, the streamed count, and an
answer the app already began."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator

import pytest

from ontheclock.api.body_limit import BodyLimit, Message, Receive, Scope, Send


def _run(
    headers: list[tuple[bytes, bytes]],
    bodies: list[bytes],
    *,
    respond_first: bool = False,
) -> tuple[list[Message], list[str]]:
    """Send ``bodies`` through the middleware to an app that reads them all and then
    answers 200 (or answers before reading, with ``respond_first``). Returns what went
    to the client and what the app read."""
    parts: Iterator[bytes] = iter(bodies)
    sent: list[Message] = []
    read: list[str] = []

    async def receive() -> Message:
        body = next(parts, None)
        if body is None:
            return {"type": "http.disconnect"}
        return {"type": "http.request", "body": body, "more_body": True}

    async def send(message: Message) -> None:
        sent.append(message)

    async def app(scope: Scope, receive_: Receive, send_: Send) -> None:
        if respond_first:
            await send_({"type": "http.response.start", "status": 200, "headers": []})
        for _ in bodies:
            message = await receive_()
            read.append(str(message["type"]))
            if message["type"] == "http.disconnect":
                break
        if not respond_first:
            await send_({"type": "http.response.start", "status": 200, "headers": []})
        await send_({"type": "http.response.body", "body": b"ok"})

    asyncio.run(BodyLimit(app)({"type": "http", "path": "/x", "headers": headers}, receive, send))
    return sent, read


def _statuses(sent: list[Message]) -> list[int]:
    return [int(m["status"]) for m in sent if m["type"] == "http.response.start"]


def test_the_ceiling_is_two_million_bytes_declared() -> None:
    sent, _ = _run([(b"content-length", b"2000000")], [b""])
    assert _statuses(sent) == [200]
    sent, read = _run([(b"Content-Length", b"2000001")], [b""])
    assert _statuses(sent) == [413]
    assert read == []  # the app never ran


def test_the_ceiling_is_two_million_bytes_streamed() -> None:
    sent, read = _run([], [b"x" * 1_000_000, b"x" * 1_000_000])
    assert _statuses(sent) == [200]
    assert read == ["http.request", "http.request"]
    sent, read = _run([], [b"x" * 1_000_000, b"x" * 1_000_000, b"x"])
    assert _statuses(sent) == [413]
    assert read == ["http.request", "http.request", "http.disconnect"]
    assert sent[-1]["body"] == b'{"detail": "the body may be at most 2000000 bytes"}'


def test_a_declared_length_may_have_eighteen_digits_but_not_nineteen() -> None:
    sent, _ = _run([(b"content-length", b"0" * 17 + b"5")], [b"12345"])
    assert _statuses(sent) == [200]
    sent, _ = _run([(b"content-length", b"0" * 18 + b"5")], [b"12345"])
    assert _statuses(sent) == [413]
    sent, _ = _run([(b"content-length", b" 12 ")], [b"x" * 12])
    assert _statuses(sent) == [200]


def test_an_answer_already_begun_is_not_followed_by_a_refusal() -> None:
    sent, read = _run([], [b"x" * 2_000_000, b"x"], respond_first=True)
    # The app had started its 200: no 413 may follow it, and nothing after the cut.
    assert _statuses(sent) == [200]
    assert [m["type"] for m in sent] == ["http.response.start"]
    assert read == ["http.request", "http.disconnect"]


@pytest.mark.parametrize("respond_first", [False, True])
def test_a_body_under_the_ceiling_reaches_the_app_whole(respond_first: bool) -> None:
    sent, read = _run([], [b"a", b"b"], respond_first=respond_first)
    assert _statuses(sent) == [200]
    assert sent[-1] == {"type": "http.response.body", "body": b"ok"}
    assert read == ["http.request", "http.request"]
