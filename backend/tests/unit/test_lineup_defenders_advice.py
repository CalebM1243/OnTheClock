"""Defender seats in Sleeper leagues: players we don't rate are not holes, and what they
score counts once games have started (issue #1226)."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api.lineup import LineupLiveOut, lineup_out, matchup_out, player_out
from ontheclock.api.listed import with_names
from ontheclock.domain.enums import RosterSlot
from ontheclock.lineups.advice import UNRATED_NOTE, advise, set_lineup_points
from ontheclock.lineups.live import live_week
from ontheclock.waivers.defenders import Defender
from tests.unit.test_lineup_live import AFTER, GAMES, SUNDAY_NIGHT, _player, _week

SEATS = (RosterSlot.WR, RosterSlot.LB, RosterSlot.DL)


def _league(**extra: object):  # type: ignore[no-untyped-def]
    players = [_player("m1", "THU", 10.0), _player("o1", "THU", 8.0)]
    return _week(
        players,
        ("m1", "dm", "0"),
        ("o1", "do1", "do2"),
        seats=SEATS,
        **extra,  # type: ignore[arg-type]
    )


def test_a_defender_we_dont_rate_is_not_a_hole_but_an_empty_seat_is() -> None:
    advice = advise(_league())
    assert [(h.slot, h.player) for h in advice.holes] == [("DL", None)]
    assert UNRATED_NOTE in advice.notes


def test_playoff_odds_see_no_gap_from_a_set_defender() -> None:
    assert set_lineup_points(_league()).holes == ("no DL set",)


def test_no_note_without_defender_seats() -> None:
    week = _week([_player("m1", "THU", 10.0)], ("m1",), ("m1",))
    assert UNRATED_NOTE not in advise(week).notes


def test_a_defenders_points_count_for_both_teams_once_games_have_started() -> None:
    week = _league(scored={"m1": 10.0, "dm": 6.0, "do1": 3.0, "do2": 1.0, "o1": 8.0})
    live = live_week(week, GAMES, AFTER)
    advice = advise(live)
    assert advice.points_set == 16.0
    assert advice.opponent_points == 12.0


def test_side_by_side_names_no_defender_by_his_number_and_shows_his_points() -> None:
    week = _league(scored={"m1": 10.0, "dm": 6.0, "do1": 3.0, "do2": 0.0, "o1": 8.0})
    both = matchup_out(live_week(week, GAMES, AFTER))
    assert both is not None
    _, linebackers, linemen = both.seats
    assert linebackers.mine is not None
    assert linebackers.theirs is not None
    assert (linebackers.mine.name, linebackers.mine.scored) == ("Defender", 6.0)
    assert (linebackers.theirs.name, linebackers.theirs.scored) == ("Defender", 3.0)
    assert linemen.mine is None  # an empty seat stays one
    # No points yet may mean his game is still to come: no score is shown.
    assert linemen.theirs is not None
    assert (linemen.theirs.name, linemen.theirs.scored) == ("Defender", None)
    for side, seats in (
        (both.mine, [s.mine for s in both.seats]),
        (both.theirs, [s.theirs for s in both.seats]),
    ):
        assert side.scored == sum(p.scored or 0.0 for p in seats if p is not None)


def test_only_a_defender_seat_makes_an_unknown_man_a_defender() -> None:
    week = _league()
    started = live_week(week, GAMES, AFTER)  # from then on he stays in his seat
    seats = {seat.slot: seat.player for seat in lineup_out(started).best}
    assert (seats["LB"] and seats["LB"].name) == "Defender"
    receiver = replace(week, players={k: v for k, v in week.players.items() if k != "o1"})
    both = matchup_out(receiver)
    assert both is not None
    assert [s.theirs and s.theirs.name for s in both.seats] == ["o1", "Defender", "Defender"]


def test_a_set_defender_adds_no_line_to_the_saturday_alert() -> None:
    from ontheclock.alerts_push.decide import saturday_lines
    from ontheclock.waivers.replay import lineup_seats
    from tests.unit.test_alerts_loop import both_sunday, player, week

    squad = [player("A", "BUF", 10.0), player("B", "MIA", 13.0)]
    base = week(squad, ["A"])
    found = replace(
        base,
        seats=lineup_seats([RosterSlot.RB, RosterSlot.LB]),
        mine=replace(
            base.mine, active=("A", "B", "9001"), starters=("A", "9001"), in_slot_order=True
        ),
    )
    lines = saturday_lines(found, advise(found), both_sunday().kickoffs)
    assert lines == ["Start Player B over Player A (+3.0)."]


def test_an_unrated_defender_answers_what_he_scored_for_both_teams() -> None:
    week = live_week(_league(scored={"dm": 6.0, "do1": 3.0, "do2": 1.0}), GAMES, AFTER)
    out = matchup_out(week)
    assert out is not None
    seats = {s.slot: (s.mine, s.theirs) for s in out.seats}
    mine, theirs = seats["LB"]
    assert mine is not None
    assert theirs is not None
    assert (mine.unrated, mine.scored, mine.projected) == (True, 6.0, 6.0)
    assert (theirs.unrated, theirs.scored) == (True, 3.0)
    named = with_names(out, {"dm": SleeperPlayer("dm", "Roquan Smith", None, "BAL")})
    first = next(s.mine for s in named.seats if s.slot == "LB")
    assert first is not None
    assert (first.name, first.team) == ("Roquan Smith", "BAL")


def test_an_unrated_defender_before_his_game_has_no_number() -> None:
    out = player_out(_league(), "dm")
    assert out is not None
    assert out.unrated
    assert out.scored is None
    assert "scored" not in out.model_dump()


def test_a_player_left_out_of_a_league_without_defender_spots_reads_as_before() -> None:
    week = _week([_player("m1", "THU", 10.0)], ("m1",), ("m1",), seats=(RosterSlot.WR,))
    out = player_out(week, "gone")
    assert out is not None
    assert not out.unrated
    assert "unrated" not in out.model_dump()


def _monday(dm: Defender, do1: Defender) -> LineupLiveOut:
    """Late on Sunday: everyone we rate is done, and the linebackers' games are ``dm``'s and
    ``do1``'s clubs'."""
    scored = {"m1": 10.0, "dm": 0.0, "do1": 3.0, "do2": 1.0, "o1": 8.0}
    week = replace(_league(scored=scored), defenders={"dm": dm, "do1": do1})
    live = lineup_out(live_week(week, GAMES, SUNDAY_NIGHT + timedelta(hours=5))).live
    assert live is not None
    return live


def test_a_defender_still_to_play_keeps_the_matchup_open() -> None:
    dm = Defender("Roquan Smith", "LB", "MNF", None)
    live = _monday(dm, Defender("Bobby Okereke", "LB", "EAR", None))
    assert (live.left, live.opponent_left) == (1, 0)
    assert [(p.name, p.position) for p in live.left_names or ()] == [("Roquan Smith", "LB")]
    other = _monday(Defender("Bobby Okereke", "LB", "EAR", None), dm)
    assert (other.left, other.opponent_left) == (0, 1)


def test_a_defender_who_cant_play_isnt_waited_for() -> None:
    over = Defender("Bobby Okereke", "LB", "EAR", None)
    for dm in (
        Defender("Roquan Smith", "LB", "MNF", "Out"),
        Defender("Roquan Smith", "LB", "BYE", None),
        Defender("Roquan Smith", "LB", None, None),
    ):
        assert (_monday(dm, over).left, _monday(over, dm).opponent_left) == (0, 0)
