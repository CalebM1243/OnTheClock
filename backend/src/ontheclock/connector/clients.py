"""Which apps may connect, and where each may be sent back to.

The list is fixed in code. A client's ``client_id`` may be an ``https://`` address (a
Client ID Metadata Document), but **it is never fetched**: nothing a caller sends is
used as an address to call. Each client may be sent back only to the return addresses
that belong to it, matched against the whole text (no parsing tricks: ``claude.ai.evil.com``,
user info, a second ``@`` or a fragment never match).

* Claude Code: ``https://claude.ai/oauth/claude-code-client-metadata``, back to
  ``http://localhost/callback`` or ``http://127.0.0.1/callback`` on any port.
* Claude's website, desktop and phone apps send an ``https://claude.ai/oauth/...`` (or
  ``claude.com``) address as their ``client_id`` and return to
  ``https://claude.ai/api/mcp/auth_callback`` (or the same path on ``claude.com``).
  Claude's documentation doesn't name that address, so any path under those two
  hosts is accepted **for those two return addresses only**, and the first time one
  connects its id is logged so it can be pinned (see ``docs/CONNECTOR.md``).
* :data:`OWN_CLIENT_ID`, for Claude's "use your own OAuth client" box, with the same
  return addresses as the apps.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

CLAUDE_CODE_CLIENT_ID = "https://claude.ai/oauth/claude-code-client-metadata"
OWN_CLIENT_ID = "handcuff-claude"
"""A client id of this server's own: enter it in Claude's advanced connector settings
if the apps' own id is ever refused."""

_HOSTED_CLIENT = re.compile(r"https://(claude\.ai|claude\.com)/oauth/[A-Za-z0-9._~/-]{1,100}")
HOSTED_RETURNS = frozenset(
    {"https://claude.ai/api/mcp/auth_callback", "https://claude.com/api/mcp/auth_callback"}
)
_LOOPBACK_RETURN = re.compile(r"http://(?:localhost|127\.0\.0\.1)(?::([1-9][0-9]{0,4}))?/callback")
MAX_CLIENT_ID = 200


@dataclass(frozen=True)
class Client:
    client_id: str
    label: str
    """What the consent page calls the app: always our own words, never text the app
    sent."""
    loopback: bool
    """Sent back to this computer (Claude Code) rather than to Claude's own site."""

    def allows_return(self, address: str) -> bool:
        """Whether ``address`` is one this client may be sent back to."""
        if len(address) > 200:
            return False
        if self.loopback:
            match = _LOOPBACK_RETURN.fullmatch(address)
            return match is not None and (match.group(1) is None or int(match.group(1)) <= 65535)
        return address in HOSTED_RETURNS


def find_client(client_id: str) -> Client | None:
    """The client with this id, or ``None``. Only looks the text up: no request is made."""
    if not client_id or len(client_id) > MAX_CLIENT_ID:
        return None
    if client_id == CLAUDE_CODE_CLIENT_ID:
        return Client(client_id, "Claude Code", loopback=True)
    if client_id == OWN_CLIENT_ID:
        return Client(client_id, "Claude (your own client)", loopback=False)
    if _HOSTED_CLIENT.fullmatch(client_id):
        return Client(client_id, "Claude", loopback=False)
    return None


def return_host(address: str) -> str:
    """The host (and port) a return address sends the browser to, for the consent page."""
    return urlsplit(address).netloc


def form_action_source(address: str) -> str:
    """The origin to put in the consent page's ``form-action`` (which also covers the
    redirect the form's answer makes): the checked return address's own origin."""
    parts = urlsplit(address)
    return f"{parts.scheme}://{parts.netloc}"
