"""Keep ids, names and addresses out of the server's own log lines (data audit, December 2026).

The server runs without an access log (the Dockerfile's ``--no-access-log``) so the
host's logs don't keep which drafts and leagues people follow, and the privacy notice
says so. Its own lines still named them: "draft 1180…: Sleeper returned no picks",
"league 9876…: season settings make no season", an exception whose text holds a URL.
A line written later could do the same. So rather than trust every call site, the
server's log handlers rewrite each line, with its traceback, before it is written:

* digit runs of six or more (Sleeper user, league and draft ids; ESPN league and
  member ids; ESPN player ids, which look the same) become ``<id>``, also straight after
  a word such as ``league`` or a percent-encoded character. After ``league`` a number of
  any length does (old ESPN leagues have short ids);
* what follows ``/user/`` in a path, ``user=`` or ``username`` (a Sleeper username or id)
  becomes ``<id>`` or ``<name>``;
* ESPN account ids (SWIDs, ``{GUID}``) become ``<swid>``;
* email addresses become ``<email>``;
* IP addresses become ``<ip>``, except this machine's own (uvicorn names the client of
  every websocket it opens, access log or not).

Short numbers (counts, pick numbers, seconds) stay, and so do long ones that name their
unit (``bytes=1048576``, ``1048576 bytes``, ``120000 ms``). A long number without a unit
is taken for an id: write the unit. Random ids the server makes itself (ESPN feeds,
practice drafts) are hex, not digit runs, and stay too: they name no league or person.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from ipaddress import ip_address

_SWID = re.compile(
    r"\{?[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}?"
)
_UNIT = r"(?:bytes|ms|us|ns|kB|B)"
_LONG_ID = re.compile(
    r"(?<!\bbytes=)(?<!\bms=)"  # names its unit: not an id
    r"(?:(?<![0-9A-Za-z])|(?<=%[0-9A-Fa-f]{2}))"
    r"\d{6,}(?![0-9A-Za-z])"
    rf"(?! ?{_UNIT}\b)"
)
"""Not inside a longer word: the hex ids the server makes itself keep their digits."""
_NAMED_ID = re.compile(r"(?i)((?:draft|user|member|owner|account)(?:_?ids?)?)\d{6,}")
_LEAGUE_ID = re.compile(r"(?i)(leagues?(?:_?ids?)?(?:%[0-9a-f]{2}|[\s:=/\"']){0,3})\d+")
_ACCOUNT = re.compile(r"/user/[^/\s?#\"']+")
_USERNAME = re.compile(r"(?i)\b(user(?:name)?(?:=|%3D)|username:? )[^\s&,;)\"']+")
_EMAIL = re.compile(r"[\w.+-]++(@[\w-]+(?:\.[\w-]+)+)?")
"""Every word, with the group set if it is an email address. Taking whole words keeps the
time in step with the line's length: lines are cleaned on the server's event loop."""
_IP = re.compile(
    r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w.]*\w)"
    r"|(?<![\w:])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,5}){2,8}(?![\w:])"
)
"""Shaped like an IPv4 or IPv6 address, the latter perhaps with ``:port`` after it."""
_FORMATTER = logging.Formatter()


def _ip(match: re.Match[str]) -> str:
    found = match[0]
    for text in (found, found.rpartition(":")[0]):
        try:
            address = ip_address(text)
        except ValueError:
            continue  # a time of day, say
        return found if address.is_loopback or address.is_unspecified else "<ip>"
    return found


def _email(match: re.Match[str]) -> str:
    return match[0] if match[1] is None else "<email>"


def redact(text: str) -> str:
    """``text`` without ids, usernames, emails or IP addresses (see the module's
    docstring)."""
    text = _ACCOUNT.sub("/user/<id>", _EMAIL.sub(_email, _SWID.sub("<swid>", text)))
    text = _USERNAME.sub(r"\1<name>", _IP.sub(_ip, text))
    text = _LEAGUE_ID.sub(r"\1<id>", _NAMED_ID.sub(r"\1<id>", text))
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
