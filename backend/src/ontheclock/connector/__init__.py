"""Handcuff as a Claude connector (a read-only MCP server), for the server's owner.

* :mod:`~ontheclock.connector.clients`: which apps may connect, and where they may be
  sent back to (a fixed list in code; an address a caller names is never fetched);
* :mod:`~ontheclock.connector.store`: connections and their tokens (hashes only);
* :mod:`~ontheclock.connector.oauth`: the authorization-code flow with PKCE, with no web
  framework in it;
* :mod:`~ontheclock.connector.server`: the ``/mcp`` endpoint and its tools;
* :mod:`~ontheclock.connector.inproc`: how a tool asks the app's own API as the account.

The routes are in :mod:`ontheclock.api.connector`. ``ONTHECLOCK_CONNECTOR=off`` turns
the whole thing off; see ``docs/CONNECTOR.md``.
"""
