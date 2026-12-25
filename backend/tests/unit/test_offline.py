"""Tests can't reach the internet (tests/offline.py)."""

from __future__ import annotations

import asyncio
import os

import httpx
import pytest

from tests.offline import LIVE, outside


@pytest.mark.skipif(os.environ.get(LIVE) == "1", reason="live tests may connect")
async def test_a_real_client_is_refused_at_once() -> None:
    async with httpx.AsyncClient(trust_env=False) as client:
        with pytest.raises(httpx.ConnectError, match="tests don't connect"):
            await client.get("https://api.sleeper.app/v1/state/nfl")


@pytest.mark.skipif(os.environ.get(LIVE) == "1", reason="live tests may connect")
def test_a_real_blocking_client_is_refused_at_once() -> None:
    with (
        httpx.Client(trust_env=False) as client,
        pytest.raises(httpx.ConnectError, match="tests don't connect"),
    ):
        client.get("https://api.sleeper.app/v1/state/nfl")


async def test_this_machine_can_be_reached() -> None:
    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 204 No Content\r\nconnection: close\r\n\r\n")
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(answer, "127.0.0.1", 0)
    async with server, httpx.AsyncClient(trust_env=False) as client:
        port = server.sockets[0].getsockname()[1]
        assert (await client.get(f"http://127.0.0.1:{port}/")).status_code == 204


def test_a_local_proxy_counts_as_outside(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("https_proxy", "http://127.0.0.1:3128")
    assert outside("127.0.0.1", 3128)
    assert not outside("127.0.0.1", 3129)
    assert not outside("::1", 80)
    assert outside("10.0.0.1", 80)
