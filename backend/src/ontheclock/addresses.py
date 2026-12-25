"""What counts as one place for a limit."""

from __future__ import annotations

import ipaddress


def address_block(address: str) -> str:
    """An IPv4 address, or the /64 block of an IPv6 one (one home holds billions of
    addresses, but one /64)."""
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return address
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return str(ip)
