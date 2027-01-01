"""No league, draft or account id, username or email in the server's log lines
(:mod:`ontheclock.log_privacy`, data audit December 2026). The ids below are made up."""

from __future__ import annotations

import io
import logging
import time
from collections.abc import Iterator

import pytest

from ontheclock.config import Settings
from ontheclock.log_privacy import RedactLogLines, redact, redact_server_logs
from ontheclock.main import create_app

pytestmark = pytest.mark.rule

SLEEPER_DRAFT = "1180123456789012345"
SLEEPER_LEAGUE = "1179000000000000001"
ESPN_LEAGUE = "24681357"
SWID = "{1A2B3C4D-1111-2222-3333-444455556666}"
EMAIL = "someone.else+ff@example.com"
USERNAME = "SomeManager42"
SECRETS = (SLEEPER_DRAFT, SLEEPER_LEAGUE, ESPN_LEAGUE, SWID, EMAIL, USERNAME)


@pytest.fixture
def written() -> Iterator[tuple[logging.Logger, io.StringIO]]:
    """A logger whose one handler writes to a string, with the redaction installed the
    way the server installs it (on the handler)."""
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    logger = logging.getLogger("ontheclock.test_log_privacy")
    logger.handlers = [handler]
    logger.propagate = False
    logger.setLevel(logging.DEBUG)
    assert redact_server_logs(["ontheclock.test_log_privacy"]) == 1
    try:
        yield logger, out
    finally:
        logger.handlers = []
        logger.propagate = True


def test_ids_names_and_emails_never_reach_a_line(
    written: tuple[logging.Logger, io.StringIO],
) -> None:
    logger, out = written
    logger.warning("draft %s: Sleeper returned no picks (%d were on the board)", SLEEPER_DRAFT, 12)
    logger.warning("league %s: season settings make no season", SLEEPER_LEAGUE)
    logger.info("ESPN league %s read for %s", ESPN_LEAGUE, SWID)
    logger.info("signed in as %s", EMAIL)
    logger.warning("Sleeper GET /user/%s/leagues/nfl/2026 failed", USERNAME)
    text = out.getvalue()
    for secret in SECRETS:
        assert secret not in text
    # What the line is about is still there, and short numbers stay.
    assert "draft <id>: Sleeper returned no picks (12 were on the board)" in text
    assert "<swid>" in text
    assert "<email>" in text
    assert "/user/<id>/leagues/nfl/2026" in text


def test_a_traceback_is_redacted_too(written: tuple[logging.Logger, io.StringIO]) -> None:
    logger, out = written
    try:
        raise RuntimeError(f"GET https://api.sleeper.app/v1/draft/{SLEEPER_DRAFT}/picks: 500")
    except RuntimeError:
        logger.exception("the feed crashed for league %s", ESPN_LEAGUE)
    text = out.getvalue()
    assert "RuntimeError" in text
    assert "Traceback" in text
    for secret in SECRETS:
        assert secret not in text


def test_installing_twice_wraps_once(
    written: tuple[logging.Logger, io.StringIO],
) -> None:
    logger, out = written
    (handler,) = [h for h in logger.handlers if getattr(h, "stream", None) is out]
    redact_server_logs(["ontheclock.test_log_privacy"])
    assert isinstance(handler.formatter, RedactLogLines)
    assert not isinstance(handler.formatter.inner, RedactLogLines)


@pytest.mark.parametrize(
    ("line", "written_as"),
    [
        # Ids: long anywhere, any length after "league", glued to a word or encoded.
        ("league 12345 read", "league <id> read"),
        ("GET /leagues/4321?view=mTeam", "GET /leagues/<id>?view=mTeam"),
        ("leagueId=777", "leagueId=<id>"),
        ("league_id%3D1234567", "league_id%3D<id>"),
        ("next%3D1234567", "next%3D<id>"),
        ("league1234567", "league<id>"),
        ("draft1234567 is over", "draft<id> is over"),
        ("player 4242335 is out", "player <id> is out"),
        # Usernames outside a /user/ path.
        ("GET /report?user=SomeManager42&week=3", "GET /report?user=<name>&week=3"),
        ("username SomeManager42 not found", "username <name> not found"),
        ("user=someone@example.com", "user=<name>"),
        # Addresses.
        ('203.0.113.9:51234 - "WebSocket /x" [accepted]', '<ip>:51234 - "WebSocket /x" [accepted]'),
        ("from 2001:db8::7", "from <ip>"),
        ("from 2001:db8:1:2:3:4:5:6:51234", "from <ip>"),
    ],
)
def test_what_is_redacted(line: str, written_as: str) -> None:
    assert redact(line) == written_as


@pytest.mark.parametrize(
    "line",
    [
        "pick 105 in 2.31 s, 3 of 12 teams",
        "took 120000 ms, 1048576 bytes read, bytes=1048576, ms=1234567",
        "draft session: 12 teams, 15 rounds",
        "ESPN league size 12 but 10 teams listed",
        "Uvicorn running on http://0.0.0.0:8000 and 127.0.0.1, ::1",
        "2026-12-22 14:26:21 started",
        # The server's own random ids name nobody and stay readable in the log.
        "ESPN feed espn-0123456789abcdef0123456789abcdef started",
    ],
)
def test_what_stays_readable(line: str) -> None:
    assert redact(line) == line


def test_a_handler_without_a_formatter_is_redacted_too() -> None:
    record = logging.LogRecord("x", logging.INFO, "f", 1, "league %s", (ESPN_LEAGUE,), None)
    assert RedactLogLines(None).format(record) == "league <id>"


def test_the_server_redacts_its_root_handlers() -> None:
    """``create_app`` wraps the formatters of the root's handlers (``basicConfig``), which
    write every line the app logs."""
    root = logging.getLogger()
    added = logging.StreamHandler(io.StringIO())
    root.addHandler(added)
    try:
        create_app(Settings(environment="test"))
        assert isinstance(added.formatter, RedactLogLines)
    finally:
        root.removeHandler(added)


@pytest.mark.parametrize("level", ["DEBUG", "INFO", "ERROR"])
def test_the_server_never_writes_the_web_clients_request_lines(level: str) -> None:
    """httpx logs each request's full address at INFO, and a phone alert's address is the
    phone's secret: whatever the server's log level, these stay at WARNING or above."""
    names = ("httpx", "httpcore", "httpx2", "httpcore2")
    before = {name: logging.getLogger(name).level for name in ("", *names)}
    try:
        logging.getLogger().setLevel(level)  # pytest has set logging up: basicConfig won't
        for name in names:
            logging.getLogger(name).setLevel(logging.DEBUG)
        create_app(Settings(environment="test", log_level=level))
        assert all(logging.getLogger(name).level >= logging.WARNING for name in names)
    finally:
        for name, was in before.items():
            logging.getLogger(name).setLevel(was)


@pytest.mark.parametrize("unit", ["a", "1", "a.", "1.", "a:", "a@", "00000000-", "%31", "user="])
def test_a_very_long_line_is_cleaned_quickly(unit: str) -> None:
    """Lines are cleaned on the event loop, so the time must grow with the length only
    (about 10 ms here)."""
    line = (unit * 100_000)[:100_000]
    started = time.perf_counter()
    redact(line)
    assert time.perf_counter() - started < 1.0


def test_emails_next_to_other_text_are_still_found() -> None:
    assert redact("x@y@example.com") == "x@<email>"
    assert redact("a@example.com+b@example.org") == "<email><email>"
    assert redact("no address: a@b, @example.com") == "no address: a@b, @example.com"
