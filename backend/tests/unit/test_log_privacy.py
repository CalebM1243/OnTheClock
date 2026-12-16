"""No league, draft or account id, username or email in the server's log lines
(:mod:`ontheclock.log_privacy`, data audit December 2026). The ids below are made up."""

from __future__ import annotations

import io
import logging
from collections.abc import Iterator

import pytest

from ontheclock.config import Settings
from ontheclock.log_privacy import RedactLogLines, redact, redact_server_logs
from ontheclock.main import create_app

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


def test_what_is_kept_short() -> None:
    assert redact("pick 105 in 2.31 s, 3 of 12 teams") == "pick 105 in 2.31 s, 3 of 12 teams"
    # The server's own random ids name nobody and stay readable in the log.
    feed = "espn-" + "0123456789abcdef" * 2
    assert redact(f"ESPN feed {feed} started") == f"ESPN feed {feed} started"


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
