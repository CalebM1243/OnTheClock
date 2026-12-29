"""Who has the ball, and near the goal line, from the scores feed (issue #2874)."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

from ontheclock.api.lineup import _near, drive_of, game_out
from ontheclock.domain.enums import Position
from ontheclock.lineups.game_clock import parse_clocks
from ontheclock.lineups.league import LineupWeek
from ontheclock.waivers.live import LivePlayer

AT = datetime(2027, 11, 14, 19, 0, tzinfo=UTC)


def row(**more: Any) -> dict[str, Any]:
    game = {
        "away_team": "GB",
        "home_team": "CHI",
        "away_score": 7,
        "home_score": 3,
        "is_in_progress": True,
        "quarter": "2",
        "quarter_num": 2,
        "time_remaining": "00:51",
        "possession": "GB",
        "red_zone": "GB",
    }
    return {"metadata": {**game, **more}}


def sides(**more: Any) -> list[tuple[bool, bool]]:
    clocks = parse_clocks([row(**more)], AT)
    return [(clocks[club].ball, clocks[club].red_zone) for club in ("GB", "CHI")]


def test_the_club_with_the_ball_inside_the_20() -> None:
    assert sides() == [(True, True), (False, False)]
    assert sides(red_zone=None) == [(True, False), (False, False)]
    assert sides(possession="CHI", red_zone="CHI") == [(False, False), (True, True)]


def test_odd_values_are_not_known() -> None:
    assert sides(possession=True, red_zone="yes") == [(False, False), (False, False)]
    # A red zone for the club without the ball says nothing.
    assert sides(red_zone="CHI") == [(True, False), (False, False)]


def test_nobody_has_it_at_the_half_or_once_over() -> None:
    assert sides(time_remaining="00:00") == [(False, False), (False, False)]
    assert sides(is_over=True) == [(False, False), (False, False)]


def test_only_those_who_score_are_on_the_field() -> None:
    clocks = parse_clocks([row()], AT)
    found = drive_of("RB", "GB", clocks)
    assert found is not None
    assert (found.red_zone, found.as_of) == (True, AT)
    for position, team in (("DEF", "GB"), ("LB", "GB"), (None, "GB"), ("RB", "CHI"), ("RB", None)):
        assert drive_of(position, team, clocks) is None
    assert drive_of("RB", "GB", None) is None
    # Ruled out: he is not on the field.
    assert drive_of("RB", "GB", clocks, "Out") is None
    assert drive_of("RB", "GB", clocks, "Questionable") is not None


def test_the_score_beside_his_name_says_nothing_of_the_ball() -> None:
    out = game_out(parse_clocks([row()], AT)["GB"], started=True)
    assert out is not None
    assert (out.points, out.against, out.opponent) == (7, 3, "CHI")


def test_a_team_on_the_tv_names_its_starter_near_the_goal_line() -> None:
    clocks = parse_clocks([row()], AT)
    players = {
        pid: LivePlayer(
            player_id=pid,
            name=pid,
            position=Position.RB,
            team=team,
            injury=injury,
            this_week=10.0,
            per_game=10.0,
        )
        for pid, team, injury in (("away", "CHI", None), ("hurt", "GB", "Out"), ("in", "GB", None))
    }
    week = cast("LineupWeek", SimpleNamespace(players=players))
    found = _near(week, ("unknown", "away", "hurt", "in"), clocks)
    assert found is not None
    assert (found.name, found.drive is not None and found.drive.red_zone) == ("in", True)
    assert _near(week, ("away", "hurt"), clocks) is None
    assert _near(week, ("in",), {}) is None
