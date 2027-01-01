"""Everything the server keeps per account is named in the privacy notice and in the data
map (data audit, December 2026).

A new per-account store registers as an account-data holder (``main.py``,
:mod:`ontheclock.account_data`), so deleting an account drops it. This test makes the
same change also say so to people: every holder needs an entry below, with words that
must appear in the public notice (``clients/src/dashboard/privacy/index.html``), and a
row in ``docs/DATA_MAP.md``. When it fails for a holder you added, add a line to the
notice saying what is kept, where, for how long and that deleting the account removes
it; a row to the data map; and the holder here.
"""

from __future__ import annotations

import re
from pathlib import Path

from ontheclock.config import Settings
from ontheclock.main import create_app

ROOT = Path(__file__).resolve().parents[3]
NOTICE = ROOT / "clients" / "src" / "dashboard" / "privacy" / "index.html"
DATA_MAP = ROOT / "docs" / "DATA_MAP.md"

SAID_IN_NOTICE: dict[str, tuple[str, ...]] = {
    "game-picks": ("the winners you pick are kept on the server's disk",),
    "autopick-marks": ("you mark a team in a draft as on autopick", "nobody else's"),
    "advice-record": ("the server keeps that advice on its disk",),
    "chance-lines": ("your chance to win as it went during your games",),
    "called-picks": ("how many of the other teams' picks it had named beforehand",),
    "pickup-record": ("the server keeps the first three on its disk",),
    "board-notes": ("Notes and tags you put on players on the prep board",),
    "draft-rewinds": ("When you rewind one of your past drafts",),
    "draft-reading": (
        "the server notes when the extension last read a draft room",
        "It is deleted after 400 days and with your account",
    ),
    "career": ("Your career page keeps your past Sleeper leagues",),
    "claude-connector": ("the server keeps a list of the apps connected to the account",),
    "espn-champions": ("Who won an ESPN league's title",),
    "espn-last-season": (
        "a copy of your ESPN league as its season ended",
        "for up to 400 days",
        "delete a league's copy by itself",
    ),
    "espn-league-copies": ("So that a server restart does not empty your League page",),
    "espn-lineups": ("lineup tab also keeps each team's starters and who plays whom this week",),
    "followed-players": ("Players you follow in a league",),
    "espn-live-drafts": ("In an ESPN draft room it sends", "while the draft is followed"),
    "espn-playoff-odds": ("playoff odds tab keeps each team's odds",),
    "espn-power-rankings": ("power rankings keep each team's points per week",),
    "espn-season-numbers": ("one copy a week of the player numbers",),
    "espn-rivalries": ("The rivalries tab", "head-to-head record"),
    "espn-score-changes": ("ESPN's score of each matchup", "corrects a finished week"),
    "espn-scouting": ("the scouting report reads", "drafting habits"),
    "espn-trades": ("league read is kept in the server's memory for up to seven days",),
    "espn-transactions": ("trades and pickups report card", "up to seven days"),
    "espn-waivers": ("sends them for waiver advice", "up to a week"),
    "league-imports": (
        'presses "Share past drafts"',
        "Deleting your account deletes the league drafts it shared",
    ),
    "monday-mocks": (
        "If you switch on the Monday mock for a league",
        "at most 40 weeks",
        "Switching it off deletes them",
    ),
    "phone-alerts": ("phone alerts", "push address"),
    "practice-drafts": ("A practice draft started from an ESPN league page",),
    "practice-espn-leagues": ("up to 14 days",),
    "lineup-orders": ("lineup changes you make from the Lineup page", "which players moved"),
    "prizes": ("who has paid, as you typed them on the Prizes page",),
    "season-previews": ("the last season preview made for each league",),
    "past-years": ("the last twenty past years you drafted",),
    "problem-reports": (
        'If you press "Report a problem"',
        "A report is deleted 30 days after it is done",
    ),
    "saved-league": ("the server keeps the league you follow on the League page",),
    "shared-recaps": ("A week recap you make a link to", "Anyone with the link can read it"),
    "trade-offers": ("Trade ideas you mark as offered",),
    "week-recaps": ("AI-written week recaps", "a code in place of every team and player name"),
    "yahoo-live-drafts": ("In a Yahoo draft room it sends", "while the draft is followed"),
    "usage-days": (
        "which parts of it your account used on which day",
        "deleted after 35 days and with your account",
        "No outside analytics service is used",
    ),
    "yahoo-sign-in": ("If you connect your Yahoo account", "never Yahoo's password"),
}
"""Holder name -> phrases the notice must contain (whitespace-insensitive)."""


def _text(path: Path) -> str:
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))


def _holders() -> tuple[str, ...]:
    app = create_app(Settings(environment="test"))
    names: tuple[str, ...] = app.state.account_data.names
    return names


def test_every_holder_is_in_the_notice() -> None:
    notice = _text(NOTICE)
    for name in _holders():
        assert name in SAID_IN_NOTICE, (
            f"account-data holder {name!r} is not in the privacy notice: add a line to "
            f"{NOTICE.relative_to(ROOT)} and the words it uses to SAID_IN_NOTICE here"
        )
        for phrase in SAID_IN_NOTICE[name]:
            assert re.sub(r"\s+", " ", phrase) in notice, (name, phrase)


def test_every_holder_is_in_the_data_map() -> None:
    data_map = DATA_MAP.read_text(encoding="utf-8")
    for name in _holders():
        assert f"`{name}`" in data_map, f"holder {name!r} has no row in docs/DATA_MAP.md"


def test_no_stale_entries() -> None:
    """A holder that was removed takes its entry here with it."""
    assert set(SAID_IN_NOTICE) == set(_holders())
