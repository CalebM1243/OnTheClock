"""Edges of the limits on requests: how fast one client may ask, how many drafts one
account may follow, whose address a request counts against, and how large a body may be."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any, cast

import pytest
from starlette.requests import HTTPConnection

from ontheclock.api import body_limit
from ontheclock.api.body_limit import (
    DEFAULT_LIMIT,
    SMALLER,
    UNKNOWN_LIMIT,
    BodyLimit,
    Message,
    limit_for,
)
from ontheclock.api.security import (
    MAX_ADDRESS_LENGTH,
    ClientRateLimit,
    DraftAllowance,
    request_address,
)

# -------------------------------------------------------------- how often


class Time:
    now = 100.0

    def __call__(self) -> float:
        return self.now


def test_a_burst_of_a_minutes_worth_then_the_wait_for_the_next() -> None:
    time = Time()
    limit = ClientRateLimit(30, monotonic=time)  # one every two seconds
    assert [limit.retry_after("a") for _ in range(30)] == [None] * 30
    assert limit.retry_after("a") == pytest.approx(2.0)
    time.now += 0.5
    assert limit.retry_after("a") == pytest.approx(1.5)
    time.now += 1.5
    assert limit.retry_after("a") is None
    assert limit.retry_after("b") is None


def test_a_long_rest_saves_up_no_more_than_a_burst() -> None:
    time = Time()
    limit = ClientRateLimit(3, monotonic=time)
    limit.retry_after("a")
    time.now += 3600
    assert [limit.retry_after("a") is None for _ in range(4)] == [True, True, True, False]


def test_only_so_many_clients_are_remembered_the_quietest_forgotten() -> None:
    limit = ClientRateLimit(1, max_clients=2, monotonic=Time())
    assert limit.retry_after("a") is None
    assert limit.retry_after("b") is None
    assert limit.retry_after("a") is not None  # both still held; "a" is now the newer
    assert limit.retry_after("c") is None
    assert len(limit) == 2
    assert limit.retry_after("a") is not None
    assert limit.retry_after("b") is None  # forgotten, so it starts afresh


def test_the_smallest_limits_work_and_less_than_one_is_refused() -> None:
    assert ClientRateLimit(1, max_clients=1).retry_after("a") is None
    assert DraftAllowance(1, 0.5).per_account == 1
    for per_minute, clients in ((0, 1), (1, 0)):
        with pytest.raises(ValueError, match=">= 1"):
            ClientRateLimit(per_minute, max_clients=clients)
    for per_account, idle in ((0, 1.0), (1, 0.0)):
        with pytest.raises(ValueError, match="per_account"):
            DraftAllowance(per_account, idle)


# ------------------------------------------------------------- whose address


def connection(header: str | None, sent: str | None, peer: str | None) -> HTTPConnection:
    headers = [] if sent is None else [(b"x-real-ip", sent.encode())]
    settings = SimpleNamespace(client_ip_header=header)
    scope: dict[str, Any] = {
        "type": "http",
        "headers": headers,
        "client": None if peer is None else (peer, 1),
        "app": SimpleNamespace(state=SimpleNamespace(settings=settings)),
    }
    return HTTPConnection(scope)


@pytest.mark.parametrize(
    ("header", "sent", "peer", "address"),
    [
        ("x-real-ip", "203.0.113.7", "10.0.0.1", "203.0.113.7"),
        ("x-real-ip", " 203.0.113.7 ", "10.0.0.1", "203.0.113.7"),
        ("x-real-ip", None, "10.0.0.1", "10.0.0.1"),
        ("x-real-ip", "", "10.0.0.1", "10.0.0.1"),
        ("x-real-ip", "203.0.113.7, 198.51.100.1", "10.0.0.1", "10.0.0.1"),
        ("x-real-ip", "a" * (MAX_ADDRESS_LENGTH + 1), "10.0.0.1", "10.0.0.1"),
        (None, "203.0.113.7", "10.0.0.1", "10.0.0.1"),
        (None, None, None, "unknown"),
    ],
)
def test_the_proxys_header_is_believed_only_when_it_is_one_address(
    header: str | None, sent: str | None, peer: str | None, address: str
) -> None:
    assert request_address(connection(header, sent, peer)) == address


# --------------------------------------------------------------- how large


@pytest.mark.parametrize(("prefix", "limit"), SMALLER)
def test_a_smaller_ceiling_covers_the_route_and_what_is_under_it_only(
    prefix: str, limit: int
) -> None:
    assert limit_for(prefix) == limit
    assert limit_for(prefix + "/x") == limit
    assert limit_for(prefix + "x") == DEFAULT_LIMIT


def test_a_larger_ceiling_covers_the_route_and_what_is_under_it_only() -> None:
    for prefix, limit in body_limit.LARGER:
        assert limit_for(prefix) == limit_for(prefix + "/x") == limit
        assert limit_for(prefix + "x") == DEFAULT_LIMIT


def _without_a_key(bodies: list[int]) -> tuple[list[int], list[bytes]]:
    """Pieces of these sizes sent without a right key; what was answered, and the headers
    ``www-authenticate`` of the answers."""
    left = [b"x" * size for size in bodies]
    sent: list[Message] = []

    async def receive() -> Message:
        body = left.pop(0)
        return {"type": "http.request", "body": body, "more_body": bool(left)}

    async def send(message: Message) -> None:
        sent.append(message)

    async def app(_: Any, receive_: Any, send_: Any) -> None:
        while True:
            message = await receive_()
            if message["type"] == "http.disconnect" or not message.get("more_body"):
                break
        await send_({"type": "http.response.start", "status": 200, "headers": []})
        await send_({"type": "http.response.body", "body": b"ok"})

    guard = BodyLimit(app, known=lambda _: False)
    asyncio.run(guard({"type": "http", "path": "/x", "headers": []}, receive, send))
    starts = [m for m in sent if m["type"] == "http.response.start"]
    challenge = [v for m in starts for n, v in m["headers"] if n == b"www-authenticate"]
    return [cast(int, m["status"]) for m in starts], challenge


@pytest.mark.parametrize(
    ("bodies", "status"),
    [
        ([UNKNOWN_LIMIT], 200),
        ([UNKNOWN_LIMIT + 1], 401),
        ([UNKNOWN_LIMIT + 1, DEFAULT_LIMIT - UNKNOWN_LIMIT - 1], 401),
        ([UNKNOWN_LIMIT + 1, DEFAULT_LIMIT - UNKNOWN_LIMIT], 413),
    ],
)
def test_without_a_right_key_only_a_small_body_gets_through(bodies: list[int], status: int) -> None:
    statuses, challenge = _without_a_key(bodies)
    assert statuses == [status]
    assert challenge == ([b"Bearer"] if status == 401 else [])


def test_the_live_channel_is_not_touched() -> None:
    reached: list[str] = []

    async def app(scope: Any, *_: Any) -> None:
        reached.append(scope["type"])

    async def nothing() -> Message:
        return {}

    asyncio.run(BodyLimit(app)({"type": "websocket"}, nothing, cast(Any, None)))
    assert reached == ["websocket"]
