"""What counts as one place for a limit by address: an IPv4 address, or an IPv6 /64."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from starlette.requests import Request

from ontheclock.addresses import address_block
from ontheclock.api.security import request_address
from ontheclock.config import Settings


@pytest.mark.parametrize(
    ("sent", "block"),
    [
        ("203.0.113.9", "203.0.113.9"),
        ("2001:db8:1:2:aaaa:bbbb:cccc:dddd", "2001:db8:1:2::/64"),
        ("2001:db8:1:2::1", "2001:db8:1:2::/64"),
        ("2001:db8:1:3::1", "2001:db8:1:3::/64"),
        ("::ffff:203.0.113.9", "203.0.113.9"),  # an IPv4 address inside IPv6
        ("fe80::1%eth0", "fe80::/64"),
        ("not an address", "not an address"),
    ],
)
def test_one_place_is_one_ipv4_address_or_one_ipv6_block(sent: str, block: str) -> None:
    assert address_block(sent) == block


def test_every_address_of_one_home_is_the_same_place() -> None:
    homes = {address_block(f"2001:db8:5:6:{n:x}::{n:x}") for n in range(1, 500)}
    assert homes == {"2001:db8:5:6::/64"}


def _request(host: str, headers: dict[str, str] | None = None) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
            "client": (host, 1234),
            "app": SimpleNamespace(state=SimpleNamespace(settings=Settings(environment="test"))),
        }
    )


def test_a_request_is_counted_by_its_ipv6_block() -> None:
    assert request_address(_request("2001:db8:7:8::5")) == "2001:db8:7:8::/64"
    assert request_address(_request("2001:db8:7:8::6")) == "2001:db8:7:8::/64"
    assert request_address(_request("198.51.100.4")) == "198.51.100.4"
