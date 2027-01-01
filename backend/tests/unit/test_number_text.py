"""Numbers read from platform text: a value int() can't read is no number, never an error.

``str.isdigit()`` is true for characters int() refuses (superscripts such as "²"), so a
check with it let one odd value through to a ValueError. That broke a whole payload:
one player in Sleeper's list, one projection row, one roster entry. The checks use
``isdecimal()`` (exactly what int() reads), at most one leading minus, and a length cap.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from ontheclock.adapters.espn import players as espn_players
from ontheclock.adapters.espn import schemas as espn_schemas
from ontheclock.adapters.espn import source as espn_source
from ontheclock.adapters.sleeper import seasons
from ontheclock.adapters.sleeper.projections import STAT_ROWS, rookie_season
from ontheclock.dynasty.drafts import rookie_seasons
from ontheclock.inseason.capture import NflState, check_state
from ontheclock.inseason.store import CaptureError
from ontheclock.prediction.priors import _age

ODD = ["²", "1²", "²⁰²⁷", "--5", "-", "", " ", "9" * 5000, "-" + "9" * 5000]
SRC = Path(__file__).resolve().parents[2] / "src" / "ontheclock"
KNOWN_ISDIGIT: set[str] = set()
"""Files still checking with ``isdigit()``: none left; this set only shrinks."""


@pytest.mark.parametrize("text", ODD)
def test_odd_text_is_no_number(text: str) -> None:
    assert seasons._int(text) is None
    assert espn_schemas._int_or_none(text) is None
    assert espn_source._int_or_none(text) is None
    assert espn_players._espn_id(text) is None
    assert NflState.from_info(f"2026 regular {text}") is None
    assert _age("2026", text) == 0  # a season it can't read counts as recent


@pytest.mark.parametrize(
    ("text", "number"), [("12", 12), (" 12 ", 12), ("-3", -3), ("٣", 3), ("0", 0)]
)
def test_plain_numbers_still_read(text: str, number: int) -> None:
    assert seasons._int(text) == number
    assert espn_schemas._int_or_none(text) == number


def test_season_numbers_read_as_before() -> None:
    assert (_age("2026", "2024"), _age("2026", "2025"), _age("2026", "2027")) == (1, 0, None)
    assert seasons._int("9" * 18) == int("9" * 18)
    assert seasons._int("9" * 19) is None
    assert espn_source._int_or_none("123456789012") == 123456789012
    assert espn_players._espn_id(" 4040 ") == 4040
    assert NflState.from_info("2026 regular 7") == NflState("2026", "regular", 7)


def _row(rookie_year: str) -> Any:
    player = {"position": "RB", "years_exp": 0, "metadata": {"rookie_year": rookie_year}}
    raw = {"player_id": "1", "stats": {}, "season": "2027", "player": player}
    return STAT_ROWS.validate_python([raw])[0]


@pytest.mark.parametrize("year", ["²", "²⁰²⁷", "-2027", "0"])
def test_an_odd_rookie_year_falls_back_to_years_in_the_league(year: str) -> None:
    assert rookie_season(_row(year)) == 2027  # 2027 less 0 seasons
    assert rookie_season(_row("2025")) == 2025


def test_the_saved_player_list_skips_an_odd_rookie_year() -> None:
    players: dict[str, Any] = {
        "1": {"metadata": {"rookie_year": "²"}, "years_exp": 2},
        "2": {"metadata": {"rookie_year": "9" * 5000}},
        "3": {"metadata": {"rookie_year": "2024"}},
    }
    assert rookie_seasons(players, 2026) == {"1": 2024, "3": 2024}


def test_sleepers_player_list_reads_past_an_odd_espn_id() -> None:
    payload: dict[object, object] = {
        "1": {"full_name": "A", "espn_id": "²"},
        "2": {"full_name": "B", "espn_id": 7},
    }
    ids = {p.player_id: p.espn_id for p in espn_players._sleeper_players(payload)}
    assert ids == {"1": None, "2": 7}


def test_a_season_of_odd_digits_is_no_nfl_state() -> None:
    with pytest.raises(CaptureError):
        check_state({"season": "²⁰²⁶", "season_type": "regular", "week": 3})


@pytest.mark.rule
def test_no_new_isdigit_checks() -> None:
    found = {
        path.relative_to(SRC).as_posix()
        for path in SRC.rglob("*.py")
        if re.search(r"\.isdigit\(\)", path.read_text(encoding="utf-8"))
    }
    assert found <= KNOWN_ISDIGIT, f"use isdecimal() (int() reads exactly those): {found}"
    assert found == KNOWN_ISDIGIT, "a file was fixed: take it out of KNOWN_ISDIGIT"
