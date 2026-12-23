"""Pins found by mutation testing waivers/live.py and the lineup size guard."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.enums import Position
from ontheclock.waivers import live
from ontheclock.waivers.live import LiveKnowledge, LivePlayer, live_players, trending_adds
from ontheclock.waivers.service import _lineup


def _player(pid: str = "1", injury: str | None = None) -> LivePlayer:
    return LivePlayer(pid, f"P{pid}", Position.RB, "KC", injury, this_week=20.0, per_game=10.0)


def test_the_shown_and_allowed_sizes_are_the_documented_ones() -> None:
    assert live.MOVES_SHOWN == 5
    assert live.TRENDING_SHOWN == 5
    assert live.MAX_SEATS == 40


def test_a_lineup_of_forty_seats_is_allowed_and_forty_one_is_not() -> None:
    assert _lineup({"roster_positions": ["QB"] * 40}) == ["QB"] * 40
    with pytest.raises(UnexpectedPayloadError, match="more than 40"):
        _lineup({"roster_positions": ["QB"] * 41})


@pytest.mark.parametrize(
    ("stamp", "expected"),
    [
        (None, None),
        (-1, None),
        (0, None),
        (1, datetime(1970, 1, 1, 0, 0, 0, 1000, tzinfo=UTC)),
        (1_700_000_000_000, datetime(2023, 11, 14, 22, 13, 20, tzinfo=UTC)),
        (live.LATEST_STAMP_MS - 1, datetime.fromtimestamp((live.LATEST_STAMP_MS - 1) / 1000, UTC)),
        (live.LATEST_STAMP_MS, None),
        (live.LATEST_STAMP_MS + 1, None),
    ],
)
def test_an_updated_stamp_is_a_time_only_inside_its_range(
    stamp: int | None, expected: datetime | None
) -> None:
    assert live._updated(stamp) == expected


def test_the_latest_stamp_is_the_year_three_thousand() -> None:
    assert datetime.fromtimestamp(live.LATEST_STAMP_MS / 1000, UTC).year == 3000


@pytest.mark.parametrize(
    ("count", "kept"), [(0, True), (1, True), (-1, False), (True, False), (2.0, False)]
)
def test_trending_counts_must_be_whole_and_not_negative(count: object, kept: bool) -> None:
    assert trending_adds([{"player_id": "1", "count": count}]) == ({"1": count} if kept else {})


def test_this_weeks_outlook_is_the_expected_points_not_a_recovery_estimate() -> None:
    knowledge = LiveKnowledge(10, {"1": _player(injury="Questionable")})
    assert knowledge.outlook("1", 10, 10) == knowledge.expected("1", 10) == 20.0
    assert knowledge.outlook("1", 9, 10) == 20.0  # a week already played reads the same
    assert knowledge.outlook("1", 11, 10) < 10.0  # next week: a chance times per-game


def test_a_player_the_projections_dont_list_stands_in_with_nothing() -> None:
    kept = _player("1")
    assert live._known({"1": kept}, "1") is kept
    stand_in = live._known({"1": kept}, "9")
    assert (stand_in.player_id, stand_in.name) == ("9", "9")
    assert stand_in.position is None
    assert stand_in.team is None
    assert (stand_in.this_week, stand_in.per_game) == (0.0, 0.0)


def test_a_player_listed_twice_keeps_his_first_row_and_a_row_without_one_is_skipped() -> None:
    def row(pid: str, pts: float, with_player: bool = True) -> dict[str, object]:
        out: dict[str, object] = {"player_id": pid, "week": 3, "stats": {"pts_std": pts}}
        if with_player:
            out["player"] = {"first_name": "A", "last_name": pid, "position": "RB", "team": "KC"}
        return out

    rows = STAT_ROWS.validate_python([row("1", 5.0), row("1", 9.0), row("2", 4.0, False)])
    players = live_players(rows, None, [], league_scoring(0.0))
    assert set(players) == {"1"}
    assert players["1"].this_week == 5.0


def test_a_defence_is_the_team_in_its_id_not_the_team_field() -> None:
    rows = STAT_ROWS.validate_python(
        [
            {"player_id": "KC", "week": 3, "stats": {"pts_std": 7.0},
             "player": {"position": "DEF", "last_name": "Chiefs"}},
            {"player_id": "1", "week": 3, "stats": {"pts_std": 5.0},
             "player": {"position": "RB", "team": "BUF", "last_name": "A"}},
        ]
    )  # fmt: skip
    players = live_players(rows, None, [], league_scoring(0.0))
    assert players["KC"].team == "KC"
    assert players["1"].team == "BUF"
