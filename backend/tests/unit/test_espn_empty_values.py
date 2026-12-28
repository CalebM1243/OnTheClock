"""One empty value from ESPN doesn't lose the league (#2427). Made-up leagues, and the
recorded one."""

from __future__ import annotations

import copy
import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.espn.mapping import build_context
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.api.espn import StartFeed
from ontheclock.api.scouting import EspnScoutingSnapshot
from ontheclock.practice.espn import EspnPracticeSnapshot
from tests.espn_helpers import espn_league

SNAPSHOTS = Path(__file__).parent.parent / "fixtures" / "espn" / "league" / "snapshots"
MISSING = object()
Where = tuple[str | int, ...]

TABLE: list[Where] = [
    ("draftDetail",),
    ("draftDetail", "picks"),
    ("draftDetail", "inProgress"),
    ("draftDetail", "drafted"),
    ("draftDetail", "picks", 0, "keeper"),
    ("draftDetail", "picks", 0, "reservedForKeeper"),
    ("settings", "draftSettings", "pickOrder"),
    ("settings", "scheduleSettings"),
    ("settings", "scoringSettings"),
    ("settings", "scoringSettings", "scoringItems"),
    ("settings", "scoringSettings", "scoringItems", 0, "pointsOverrides"),
    ("settings", "scoringSettings", "scoringItems", 0, "pointsOverrides", "6"),
]
"""Every line of the issue's table but the two below."""


def _league() -> dict[str, Any]:
    pick = {"overallPickNumber": 1, "roundId": 1, "teamId": 1, "playerId": -1}
    league = espn_league(picks=[pick])
    league["settings"]["scheduleSettings"] = {"matchupPeriodCount": 14}
    league["settings"]["scoringSettings"]["scoringItems"][0]["pointsOverrides"] = {"6": 1.5}
    return league


def _changed(path: Where, value: Any) -> dict[str, Any]:
    league = copy.deepcopy(_league())
    at: Any = league
    for key in path[:-1]:
        at = at[key]
    if value is MISSING:
        at.pop(path[-1], None)
    else:
        at[path[-1]] = value
    return league


def _live(league: dict[str, Any]) -> object:
    body = {"leagueId": "424242", "season": "2027", "league": league}
    start = StartFeed.model_validate(body)
    return build_context(start.league, draft_id="espn-x", league_id="424242", season="2027")


def _practice(league: dict[str, Any]) -> object:
    snapshot = EspnPracticeSnapshot.model_validate({"season": 2027, "teamId": 1, "league": league})
    return build_context(snapshot.league, draft_id="p", league_id="424242", season="2027")


def _scouting(league: dict[str, Any]) -> object:
    body = {"season": 2027, "teams": [], "seasons": [{"season": "2026", "league": league}]}
    snapshot = EspnScoutingSnapshot.model_validate(body)
    assert snapshot.unread == []
    return snapshot.seasons[0].league


READERS = [_live, _practice, _scouting]


@pytest.mark.parametrize("read", READERS)
@pytest.mark.parametrize("path", TABLE, ids=str)
@pytest.mark.parametrize("value", [None, "odd", {}])
def test_an_empty_or_odd_value_means_the_same_as_a_missing_one(
    read: Callable[[dict[str, Any]], object], path: Where, value: Any
) -> None:
    assert read(_changed(path, value)) == read(_changed(path, MISSING))


@pytest.mark.parametrize("read", READERS)
@pytest.mark.parametrize("value", [None, "x", True, 2.5])
def test_one_odd_team_in_the_pick_order_is_no_order(
    read: Callable[[dict[str, Any]], object], value: Any
) -> None:
    path: Where = ("settings", "draftSettings", "pickOrder")
    order = list(_league()["settings"]["draftSettings"]["pickOrder"])
    order[3] = value
    assert read(_changed(path, order)) == read(_changed(path, MISSING))


@pytest.mark.parametrize("read", READERS)
def test_an_empty_points_value_scores_as_none_at_all_and_says_so(
    read: Callable[[dict[str, Any]], object], caplog: pytest.LogCaptureFixture
) -> None:
    path: Where = ("settings", "scoringSettings", "scoringItems", 0, "points")
    with caplog.at_level(logging.WARNING):
        assert read(_changed(path, None)) == read(_changed(path, MISSING))
    assert "empty value: points" in caplog.text


@pytest.mark.parametrize("value", [1, "true", True])
def test_the_spellings_of_yes_are_still_yes(value: Any) -> None:
    league = EspnLeague.model_validate(_changed(("draftDetail", "picks", 0, "keeper"), value))
    assert league.draft_detail.picks[0].keeper is True


def _no_team_id(league: dict[str, Any]) -> None:
    del league["teams"][0]["id"]


def _two_teams_of_one_id(league: dict[str, Any]) -> None:
    league["teams"][1]["id"] = league["teams"][0]["id"]


def _text_for_points(league: dict[str, Any]) -> None:
    league["settings"]["scoringSettings"]["scoringItems"][0]["points"] = "lots"


@pytest.mark.parametrize("read", [_live, _practice])
@pytest.mark.parametrize("fault", [_no_team_id, _two_teams_of_one_id, _text_for_points])
def test_a_league_we_cannot_read_is_still_refused(
    read: Callable[[dict[str, Any]], object], fault: Callable[[dict[str, Any]], None]
) -> None:
    league = _league()
    fault(league)
    with pytest.raises((ValidationError, UnexpectedPayloadError)):
        read(league)


def test_one_past_season_that_cannot_be_read_leaves_the_others() -> None:
    broken = _league()
    _no_team_id(broken)
    body = {
        "season": 2027,
        "teams": [],
        "seasons": [
            {"season": "2025", "league": broken},
            {"season": "2026", "league": _league()},
            "nonsense",
        ],
        "unread": ["not ours"],
    }
    snapshot = EspnScoutingSnapshot.model_validate(body)
    assert [s.season for s in snapshot.seasons] == ["2026"]
    assert snapshot.unread == ["2025: couldn't be read", "A past season: couldn't be read"]


def test_the_recorded_league_reads_with_its_values_unchanged() -> None:
    recorded = json.loads((SNAPSHOTS / "scouting.json").read_text(encoding="utf-8"))
    snapshot = EspnScoutingSnapshot.model_validate(recorded)
    assert snapshot.unread == []
    assert len(snapshot.seasons) == len(recorded["seasons"])
    for season, raw in zip(snapshot.seasons, recorded["seasons"], strict=True):
        settings, was = season.league.settings, raw["league"]["settings"]
        assert settings.draft_settings.pick_order == was["draftSettings"].get("pickOrder", [])
        for item, old in zip(
            settings.scoring_settings.scoring_items,
            was["scoringSettings"]["scoringItems"],
            strict=True,
        ):
            assert item.points == old.get("points", 0)
            assert item.points_overrides == old.get("pointsOverrides", {})
        picks = raw["league"]["draftDetail"]["picks"]
        assert [p.keeper for p in season.league.draft_detail.picks] == [
            p.get("keeper", False) for p in picks
        ]


@pytest.mark.parametrize("read", [_live, _practice])
@pytest.mark.parametrize("part", [("settings",), ("settings", "rosterSettings")])
def test_an_empty_part_with_the_lineup_in_it_is_refused_as_a_missing_one_is(
    read: Callable[[dict[str, Any]], object], part: Where
) -> None:
    for value in (None, MISSING):
        with pytest.raises(UnexpectedPayloadError):
            read(_changed(part, value))


def test_an_empty_entry_in_a_list_is_left_out() -> None:
    league = _league()
    league["draftDetail"]["picks"].append(None)
    league["settings"]["scoringSettings"]["scoringItems"].append(None)
    assert _live(league) == _live(_league())
