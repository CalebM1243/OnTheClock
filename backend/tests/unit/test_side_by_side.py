"""Both lineups of a matchup, seat by seat (lineups/side_by_side.py)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.lineups.advice import advise
from ontheclock.lineups.league import Knockout, LineupWeek, WeekGames, WeekTeam
from ontheclock.lineups.live import live_week
from ontheclock.lineups.side_by_side import of_team, side_by_side
from tests.unit.test_lineup_live import GAMES, SUNDAY_1
from tests.unit.test_lineups import pl, week

QB, RB, WR = Position.QB, Position.RB, Position.WR
SEATS = (RosterSlot.QB, RosterSlot.WR, RosterSlot.FLEX)


def matchup(mine: list[str] | None, theirs: list[str] | None = None) -> LineupWeek:
    return week(
        SEATS,
        [pl("q1", QB, 20), pl("w1", WR, 10), pl("w3", WR, 4), pl("r1", RB, 12)],
        mine,
        [pl("q2", QB, 18), pl("w2", WR, 9), pl("r2", RB, 11), pl("r4", RB, 7)],
        theirs or ["q2", "w2", "r4"],
    )


def test_each_team_in_its_own_seats_with_the_card_s_totals() -> None:
    played = matchup(["q1", "0", "w1"])
    sides = side_by_side(played)
    assert sides is not None
    assert sides.slots == ("QB", "WR", "FLEX")
    assert sides.mine.seats == ("q1", None, "w1")  # an empty seat stays empty
    assert sides.mine.bench == ("r1", "w3")  # most points first
    assert sides.theirs.seats == ("q2", "w2", "r4")  # the set one, not the best one
    assert sides.theirs.bench == ("r2",)
    assert (sides.mine.shown, sides.theirs.shown) == ("set", "set")
    advice = advise(played)
    assert sides.mine.projected == pytest.approx(advice.points_set)
    assert sides.theirs.projected == pytest.approx(advice.opponent_points)
    assert sides.mine.scored is None


def test_a_lineup_that_was_not_sent_is_the_best_and_says_so() -> None:
    played = matchup(None)
    sides = side_by_side(played)
    assert sides is not None
    assert (sides.mine.shown, sides.mine.seats) == ("assumed", ("q1", "w1", "r1"))
    assert played.opponent is not None
    unsent = replace(matchup(["q1", "w1", "r1"]), opponent=replace(played.opponent, starters=None))
    theirs = side_by_side(unsent)
    assert theirs is not None
    assert (theirs.theirs.shown, theirs.theirs.seats) == ("assumed", ("q2", "w2", "r2"))


def test_scores_once_games_have_started() -> None:
    played = matchup(["q1", "w1", "r1"])
    teams = {"q1": "EAR", "q2": "EAR", "w1": "LAT"}
    players = {p: replace(x, team=teams.get(p, "MNF")) for p, x in played.players.items()}
    before = replace(played, players=players, scored={"q1": 7.5, "q2": 3.0, "r1": 0.0})
    now = live_week(before, GAMES, SUNDAY_1.replace(hour=14))
    sides, advice = side_by_side(now), advise(now)
    assert sides is not None
    assert advice.scoreboard is not None
    assert (sides.mine.scored, sides.theirs.scored) == (7.5, 3.0)
    assert advice.scoreboard.points == 7.5
    assert sides.mine.projected == pytest.approx(advice.points_set)


def test_nobody_to_compare_with() -> None:
    played = matchup(["q1", "w1", "r1"])
    assert played.opponent is not None
    assert side_by_side(replace(played, opponent=None)) is None
    assert side_by_side(replace(played, out=True)) is None
    knockout = Knockout((played.opponent,))
    assert side_by_side(replace(played, opponent=None, knockout=knockout)) is None


def test_a_starter_in_a_seat_his_position_does_not_fit_is_not_lost() -> None:
    """ESPN sends the other team's starters without their seats. One it lets play two
    positions may sit where his listed one doesn't fit; his points are in the total."""
    sent = matchup(["q1", "w1", "r1"], ["q2", "r2", "r4"])  # two backs: one is in the WR seat
    assert sent.opponent is not None
    unordered = replace(sent, opponent=replace(sent.opponent, in_slot_order=False))
    sides = side_by_side(unordered)
    assert sides is not None
    assert sides.theirs.seats == ("q2", "r4", "r2")
    assert sides.theirs.bench == ("w2",)
    assert sides.theirs.projected == pytest.approx(18 + 11 + 7)


def test_any_team_of_the_league_can_be_read_as_its_own_game() -> None:
    played = matchup(["q1", "w1", "r1"])
    assert played.opponent is not None
    mine, theirs = played.mine, played.opponent
    third = replace(mine, team_id="7", label="Seventh", starters=("q1",))
    fourth = replace(theirs, team_id="8", label="Eighth", starters=("q2",))
    idle = replace(theirs, team_id="9", label="Ninth")
    games = WeekGames(
        games=(
            (_seat(mine.team_id), _seat(theirs.team_id)),
            (_seat("7"), _seat("8")),
        ),
        idle=(_seat("9"),),
    )
    league = replace(played, teams=(mine, theirs, third, fourth, idle), around=games)

    assert of_team(league, mine.team_id) is league  # my own game is as it was
    for team, rival in (("7", "8"), ("8", "7"), (theirs.team_id, mine.team_id)):
        found = of_team(league, team)
        assert found is not None
        assert found.opponent is not None
        assert (found.mine.team_id, found.opponent.team_id) == (team, rival)
    alone = of_team(league, "9")
    assert alone is not None
    assert side_by_side(alone) is None
    assert of_team(league, "99") is None


def _seat(team_id: str) -> WeekTeam:
    return WeekTeam(team_id, team_id, None, None)
