"""Minutes of play left for each side of a matchup, from the real game clocks. Made-up
feeds only."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from ontheclock.api.lineup import LineupPlayerOut, side_minutes
from ontheclock.lineups.game_clock import Clock, GameClock, minutes_left
from tests.conftest import FakeSleeperAPI
from tests.unit.test_game_clock import ON
from tests.unit.test_lineup_api import _api, _matchups, league
from tests.unit.test_lineup_live import THURSDAY, _games, _Lines
from tests.unit.test_trades_api import LEAGUE, ROUTE

__all__ = ["league"]  # the Sleeper fixture, used by name

AT = datetime(2026, 11, 8, 19, 0, tzinfo=UTC)


def _clock(time: str | None, state: str = "on") -> Clock:
    return Clock("TB", 17, 10, state, time, AT)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("time", "left"),
    [
        ("Q1 15:00", 60.0),
        ("Q1 0:00", 45.0),
        ("Q2 0:31", 30.0 + 31 / 60),
        ("Half", 30.0),
        ("Q3 4:12", 19.2),
        ("Q4 0:00", 0.0),
        ("OT 6:20", 6.0 + 20 / 60),
    ],
)
def test_minutes_left_at_each_stage(time: str, left: float) -> None:
    assert minutes_left(_clock(time)) == pytest.approx(left)


def test_a_finished_game_has_none_left() -> None:
    assert minutes_left(_clock(None, "over")) == 0.0


@pytest.mark.parametrize(
    "time", [None, "", "Q5 4:00", "Q3", "Q3 4", "Q3 a:12", "3rd 4:12", "Q0 1:00"]
)
def test_a_time_not_understood_is_not_guessed(time: str | None) -> None:
    assert minutes_left(_clock(time)) is None


def _player(team: str | None, kickoff: datetime | None = None) -> LineupPlayerOut:
    return LineupPlayerOut(
        player_id="p", name="P", position="RB", team=team, injury=None,
        projected=1.0, low=0.0, high=2.0, kickoff=kickoff,
    )  # fmt: skip


def test_a_side_adds_up_what_each_player_has_left() -> None:
    clocks = {"PHI": _clock("Q3 4:12"), "KC": _clock("Half"), "SF": _clock(None, "over")}
    side = [_player("PHI"), _player("KC"), _player("SF"), _player("DAL", kickoff=AT)]
    assert side_minutes(side, clocks) == round(19.2 + 30 + 0 + 60)
    assert side_minutes([], clocks) == 0


def test_a_game_still_to_start_is_a_whole_game_whatever_the_clocks_say() -> None:
    assert side_minutes([_player("PHI", kickoff=AT)], {"PHI": _clock("Q3 4:12")}) == 60
    assert side_minutes([_player("DAL", kickoff=AT)], {}) == 60


@pytest.mark.parametrize(
    "side",
    [
        [_player("PHI"), _player("MIA")],  # MIA's game is on and has no clock
        [_player("PHI"), None],  # a player the answer couldn't name
        [_player("PHI"), _player(None)],  # no club
        [_player("BUF")],  # a clock whose time can't be read
    ],
)
def test_a_side_with_an_unknown_player_has_no_total(side: list[LineupPlayerOut | None]) -> None:
    clocks = {"PHI": _clock("Q3 4:12"), "BUF": _clock("Q9 1:00")}
    assert side_minutes(side, clocks) is None


def _feed_of(time: dict[str, object]) -> GameClock:
    async def all_games(season: int, week: int) -> object:
        clubs = ("KC", "BUF", "SF", "DAL", "PHI", "MIA")
        return [
            {"metadata": {**ON, **time, "away_team": away, "home_team": home}}
            for away, home in zip(clubs[::2], clubs[1::2], strict=True)
        ]

    return GameClock(all_games)


CLUBS = ("KC", "BUF", "SF", "DAL", "PHI", "MIA")
DURING = THURSDAY + timedelta(hours=2)


def _live(league: FakeSleeperAPI, clock: GameClock) -> dict[str, Any]:
    """The answer two hours into Thursday's games."""
    teams = dict.fromkeys(CLUBS, THURSDAY)
    matchups = _matchups(["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"])
    matchups[0]["players_points"] = {"q1": 21.5, "r1": 3.0, "w1": 7.0}
    matchups[1]["players_points"] = {"q2": 10.0, "r2": 1.0}
    league.responses[f"/league/{LEAGUE}/matchups/9"] = matchups
    with _api() as api:
        api.app.state.game_lines = _Lines(_games(**teams), DURING)  # type: ignore[attr-defined]
        api.app.state.game_clock = clock  # type: ignore[attr-defined]
        response = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_the_lineup_says_the_minutes_left_for_both_sides(league: FakeSleeperAPI) -> None:
    live = _live(league, _feed_of({}))["live"]
    # Every game stands at Q3 4:12: 19.2 minutes for each player still playing.
    assert live["left"] > 0
    assert live["opponentLeft"] > 0
    assert live["minutesLeft"] == round(19.2 * live["left"])
    assert live["opponentMinutesLeft"] == round(19.2 * live["opponentLeft"])


def test_no_minutes_when_the_clocks_cannot_be_read(league: FakeSleeperAPI) -> None:
    async def down(season: int, week: int) -> object:
        raise OSError("down")

    live = _live(league, GameClock(down))["live"]
    assert live["left"] > 0
    assert "minutesLeft" not in live
    assert "opponentMinutesLeft" not in live
