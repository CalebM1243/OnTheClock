"""Keep ids and emails out of the server's own log lines (data audit, December 2026).

The server runs without an access log (the Dockerfile's ``--no-access-log``) so the
host's logs don't keep which drafts and leagues people follow, and the privacy notice
says so. Its own lines still named them: "draft 1180…: Sleeper returned no picks",
"league 9876…: season settings make no season", an exception whose text holds a URL.
A line written later could do the same. So rather than trust every call site, the
server's log handlers rewrite each line, with its traceback, before it is written:

* digit runs of six or more (Sleeper user, league and draft ids; ESPN league and
  member ids) become ``<id>``, and whatever follows ``/user/`` in a path (a Sleeper
  username or id) does too (as :func:`ontheclock.adapters.sleeper.client.redact_ids` does for
  Sleeper's own request lines);
* ESPN account ids (SWIDs, ``{GUID}``) become ``<swid>``;
* email addresses become ``<email>``.

Short numbers (counts, pick numbers, seconds, a player id) stay. Random ids the server
makes itself (ESPN feeds, practice drafts) are hex, not digit runs, and stay too: they
name no league or person.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable

_SWID = re.compile(
    r"\{?[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}?"
)
_LONG_ID = re.compile(r"(?<![0-9A-Za-z])\d{6,}(?![0-9A-Za-z])")
"""Not inside a longer word: the hex ids the server makes itself keep their digits."""
_ACCOUNT = re.compile(r"/user/[^/\s?#\"']+")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_FORMATTER = logging.Formatter()


def redact(text: str) -> str:
    """``text`` without ids or emails (see the module's docstring)."""
    text = _ACCOUNT.sub("/user/<id>", _EMAIL.sub("<email>", _SWID.sub("<swid>", text)))
    return _LONG_ID.sub("<id>", text)


class RedactLogLines(logging.Formatter):
    """Wraps a handler's formatter: the line it writes, traceback included, goes
    through :func:`redact`. The record itself is left alone, so other handlers (the
    error counter of :mod:`ontheclock.monitor`) see it as it was logged.

    On the handler, not a logger: a logger's filter sees only that logger's own lines,
    while a handler writes every line that reaches it, whoever logged it."""

    def __init__(self, inner: logging.Formatter | None) -> None:
        super().__init__()
        self.inner = inner or _FORMATTER

    def format(self, record: logging.LogRecord) -> str:
        return redact(self.inner.format(record))


SERVER_LOGGERS = ("", "uvicorn", "uvicorn.error", "uvicorn.access")
"""The loggers whose handlers write the server's lines: the root (the app's own, via
``logging.basicConfig``) and uvicorn's, which don't pass theirs to the root."""


def redact_server_logs(loggers: Iterable[str] = SERVER_LOGGERS) -> int:
    """Wrap the formatter of every handler of these loggers (once each).
    Returns how many handlers have it now. Call after logging is set up; handlers added
    later (uvicorn adds its own when it starts) are covered by calling it again."""
    covered = 0
    for name in loggers:
        for handler in logging.getLogger(name).handlers:
            if not isinstance(handler.formatter, RedactLogLines):
                handler.setFormatter(RedactLogLines(handler.formatter))
            covered += 1
    return covered
