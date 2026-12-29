"""Keeps the tests off the internet: a connection to anything but this machine is refused.

A server started by a test has real clients for whatever the test did not replace. 23 tests
asked the real Sleeper that way, and a real connection still open when its event loop closed
failed whichever test was running when it was collected ("unclosed socket", 24 December).
Refused, the server sees what it sees when the source is down.
"""

from __future__ import annotations

import ipaddress
import os
from typing import Any
from urllib.parse import urlsplit
from urllib.request import getproxies

import httpcore
from httpcore._backends.auto import AutoBackend
from httpcore._backends.sync import SyncBackend

LIVE = "ONTHECLOCK_LIVE_TESTS"
"""``1`` for the tests that are meant to reach the real Sleeper (tests/live)."""


def _proxies() -> set[tuple[str | None, int | None]]:
    """Local proxies: a connection to one is a connection to the outside."""
    found = (urlsplit(url) for name, url in getproxies().items() if name != "no")
    return {(url.hostname, url.port) for url in found}


def outside(host: str, port: int) -> bool:
    if (host, port) in _proxies():
        return True
    if host == "localhost":
        return False
    try:
        return not ipaddress.ip_address(host).is_loopback
    except ValueError:
        return True


def no_outside_connections() -> None:
    if os.environ.get(LIVE) == "1":
        return
    real_async, real_sync = AutoBackend.connect_tcp, SyncBackend.connect_tcp

    async def connect_async(self: Any, host: str, port: int, *args: Any, **kwargs: Any) -> Any:
        if outside(host, port):
            raise httpcore.ConnectError(f"tests don't connect to {host}")
        return await real_async(self, host, port, *args, **kwargs)

    def connect_sync(self: Any, host: str, port: int, *args: Any, **kwargs: Any) -> Any:
        if outside(host, port):
            raise httpcore.ConnectError(f"tests don't connect to {host}")
        return real_sync(self, host, port, *args, **kwargs)

    setattr(AutoBackend, "connect_tcp", connect_async)  # noqa: B010
    setattr(SyncBackend, "connect_tcp", connect_sync)  # noqa: B010
