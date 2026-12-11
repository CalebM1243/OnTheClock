"""The check of a researched board: what the findings changed, and whether they may
be used. Every row and finding here is made up."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from ontheclock import cli
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.research import cli as research_cli
from ontheclock.research.check import (
    EXTREME,
    FORMATS,
    GAMES_ALLOWANCE,
    LEAN_MOVE,
    MAX_EXTREME_SHARE,
    MAX_LISTED,
    MAX_NEWLY_FAR_SHARE,
    MAX_ONE_WAY_SHARE,
    MAX_POSITION_LEAN,
    MAX_TEAMS,
    MAX_TYPICAL_SPREAD,
    MAX_TYPICAL_UPSIDE,
    MIN_JUDGED_PLAYERS,
    BoardCheck,
    PositionChange,
    check_board,
    describe_check,
    standard_lineup,
)
from ontheclock.research.players import ADP_KEYS, players_from_rows
from ontheclock.research.store import ResearchStore
from ontheclock.valuation.checks import CheckSettings
from ontheclock.valuation.findings import Finding
from tests.research_helpers import SEASON, keep_findings
from tests.research_helpers import board_rows as board
from tests.research_helpers import made_up_finding as finding


def checked(
    rows: list[SleeperStatRow], findings: list[Finding], top: int = 150, **options: Any
) -> BoardCheck:
    return check_board(rows, players_from_rows(rows, top=top), findings, **options)


# ------------------------------------------------------------------ the verdict


def test_projections_that_agree_with_the_market_pass_with_nothing_to_refuse() -> None:
    check = checked(board(60), [])
    assert check.passed
    assert (check.players, check.findings, check.players_with_findings) == (60, 0, 0)
    assert check.researched.correlation == pytest.approx(1.0)
    assert check.projections_alone.correlation == pytest.approx(1.0)
    assert check.moved == ()
    assert check.researched.movers == ()
    assert (check.failures, check.notes) == ((), ())
    text = describe_check(check)
    assert "the top 60 players by adp_ppr, in a 12-team PPR league" in text
    assert "there are no findings in the cache about these players" in text
    assert "rank agreement with the market: 1.00 (projections alone: 1.00; the floor is 0.80)" in (
        text
    )
    assert "moved more than 24 spots by the findings: 0 of 60 (0%; at most 15% may be)" in text
    assert text.endswith("PASSED: there is nothing here to refuse")


def test_findings_that_nudge_players_pass_and_are_counted() -> None:
    findings = [
        finding(10, 0.02),
        finding(10, -0.01, criterion="age_arc"),
        finding(30, -0.02),
        finding(999, 0.2),  # about a player who is not on the list
    ]
    check = checked(board(60), findings)
    assert check.passed
    assert (check.findings, check.players_with_findings, check.findings_about_others) == (3, 2, 1)
    assert check.moved == ()
    correlation = check.researched.correlation
    assert correlation is not None
    assert 0.99 < correlation < 1.0  # a few players changed places
    text = describe_check(check)
    assert "findings in the cache: 3 about 2 of these players (58 have none)" in text
    assert "(1 more are about other players)" in text
    assert text.endswith("PASSED: the findings may be used")


def test_one_player_moved_far_is_shown_with_the_reason_and_passes() -> None:
    reason = "Lost the starting job in camp."
    check = checked(board(60), [finding(1, -0.10, summary=reason)])
    assert check.passed  # one in sixty is insight, not a broken prompt
    (moved,) = check.moved
    assert (moved.player_id, moved.rank_before, moved.rank_after) == ("sleeper:1", 1, 30)
    assert (moved.spots, moved.reasons) == (-29, (reason,))
    (mover,) = check.researched.movers
    assert mover.player_id == "sleeper:1"
    assert check.spots_before == {"sleeper:1": 0}  # he was where the market has him
    text = describe_check(check)
    assert "moved more than 24 spots by the findings: 1 of 60 (2%; at most 15% may be)" in text
    assert "   -29  RB  Player 1: 1 to 30" in text
    assert f"          {reason}" in text
    assert "more than 24 spots from the market: 1 of 60 (2%; projections alone: 0)" in text
    assert "Player 1: ours 30, market 1 (+0 before the findings)" in text


def test_one_player_moved_from_top_to_bottom_is_too_much_for_a_small_board() -> None:
    # The same player, sent from first to last of sixty: one mover, but the board's
    # agreement with the market falls by a tenth.
    check = checked(board(60), [finding(1, -0.25)])
    assert [moved.spots for moved in check.moved] == [-59]
    assert check.failures == (
        "agreement with the market fell from 1.00 to 0.90 with the findings; a fall of "
        "more than 0.05 is refused",
    )


def test_findings_that_move_too_many_players_far_are_refused() -> None:
    # The eight last players of forty jump to the top: a fifth of the board.
    findings = [finding(n, 0.25) for n in range(33, 41)]
    check = checked(board(40), findings)
    assert not check.passed
    assert {moved.player_id for moved in check.moved} == {f"sleeper:{n}" for n in range(33, 41)}
    assert check.moved_share == pytest.approx(0.2)
    assert check.failures[0] == (
        "the findings moved 8 of 40 players (20%) more than 24 spots on our board; "
        "at most 15% may be"
    )
    # They are also eight more players far from the market than the projections had.
    assert check.projections_alone.passed
    assert (
        "the findings put 8 more players more than 24 spots from the market (0 without "
        "them, 8 with them); at most 10% of the 40 players may be added"
    ) in check.failures
    text = describe_check(check)
    assert "FAILED: the findings moved 8 of 40 players (20%)" in text
    assert text.endswith("do not use these findings until the players above are understood")


def test_findings_that_lower_the_agreement_with_the_market_too_far_are_refused() -> None:
    # One player falls ten places: no "mover", but the board agrees a little less.
    findings = [finding(1, -0.034)]
    rows = board(60)
    mild = checked(rows, findings)
    assert mild.passed
    assert mild.moved == ()
    before, after = mild.projections_alone.correlation, mild.researched.correlation
    assert before is not None
    assert after is not None
    assert after < before
    strict = checked(rows, findings, max_agreement_drop=0.0)
    assert strict.failures == (
        f"agreement with the market fell from {before:.2f} to {after:.2f} with the "
        "findings; a fall of more than 0.00 is refused",
    )


def close_to_the_line() -> list[SleeperStatRow]:
    """Sixty players of whom eight sit 25 spots from the market on the projections
    alone: one more and the market check (at most 15%, nine of sixty) still passes,
    two more and it fails."""
    points: dict[int, float | None] = {}
    for early in (1, 2, 3, 4):
        points[early], points[early + 25] = 300.0 - (early + 25), 300.0 - early
    return board(60, points=points)


def test_findings_are_judged_on_what_they_change_not_on_which_side_of_a_line_they_end() -> None:
    # Measured on a real payload: projections alone can sit one player under the
    # market check's cap. Findings that add two players to those far from the market
    # then tip it over, and they are still two players' worth of change.
    rows = close_to_the_line()
    alone = checked(rows, [])
    assert alone.projections_alone.passed
    assert len(alone.projections_alone.movers) == 8
    check = checked(rows, [finding(59, 0.11), finding(60, 0.12)])
    assert len(check.researched.movers) == 10
    assert not check.researched.passed  # ten of sixty is over the cap...
    assert check.passed  # ...and the findings are not refused for it
    assert check.failures == ()
    (note,) = check.notes
    assert note == (
        "with the findings the board does not pass the market check (10 of 60 players "
        "(17%) are more than 24 spots from the consensus; at most 15% may be). The "
        "projections alone were close to that line already; what the findings changed is "
        "judged by the limits above."
    )
    text = describe_check(check)
    assert f"note: {note}" in text
    assert text.endswith("PASSED: the findings may be used")


def far_but_not_moved_far(findings: int) -> BoardCheck:
    """Sixteen players sit twenty spots below the market on the projections alone (not
    "far"). Findings take a little off the first ``findings`` of them: none moves 24
    spots on our board, and each ends up more than 24 from the market."""
    points: dict[int, float | None] = {}
    for early in range(1, 17):
        points[early], points[early + 20] = 300.0 - (early + 20), 300.0 - early
    rows = board(150, points=points)
    return checked(rows, [finding(n, -0.08) for n in range(1, findings + 1)])


def test_findings_that_put_too_many_more_players_far_from_the_market_are_refused() -> None:
    check = far_but_not_moved_far(16)
    assert check.moved == ()  # the rule about our own board sees nothing
    assert (len(check.projections_alone.movers), len(check.researched.movers)) == (0, 16)
    assert check.failures == (
        "the findings put 16 more players more than 24 spots from the market (0 without "
        "them, 16 with them); at most 10% of the 150 players may be added",
    )
    # Fifteen of a hundred and fifty is the most that may be added.
    assert far_but_not_moved_far(15).passed
    assert MAX_NEWLY_FAR_SHARE == 0.10


def test_findings_that_bring_players_back_towards_the_market_count_in_their_favour() -> None:
    # The count is net: the eight far players of this board are moved back by the
    # findings, so two others moved far away are not two more.
    rows = close_to_the_line()
    back = [finding(n, 0.09) for n in (1, 2, 3, 4)]
    check = checked(rows, [*back, finding(59, 0.11), finding(60, 0.12)])
    assert len(check.researched.movers) < 10
    assert check.passed


# ---------------------------------------------------------- a position that leans


def leans(check: BoardCheck) -> list[str]:
    """The failures that are about a position as a whole, without their explanations."""
    words = ("of the average", "the same way", "to miss", "says nothing about any one")
    return [f.split(";")[0] for f in check.failures if any(word in f for word in words)]


RBS = range(2, 61, 2)
"""In ``board(60, positions=("RB", "WR"))`` the thirty even numbers are the running
backs, best first."""


def test_a_whole_position_moved_one_way_is_refused() -> None:
    # Every running back a quarter up: within the position no rank changes, and on a
    # real payload this moved under 15% of the board far. It is a prompt that leans.
    rows = board(60, positions=("RB", "WR"))
    check = checked(rows, [finding(n, 0.25) for n in RBS])
    rb, wr = check.positions["RB"], check.positions["WR"]
    assert rb.points == pytest.approx(0.25)
    assert (rb.players, rb.raised, rb.lowered) == (30, 1.0, 0.0)
    assert wr == PositionChange(
        players=30, points=0.0, raised=0.0, lowered=0.0, games_missed=0.0, short=0.0,
        spread=0.0, upside=0.0,
    )  # fmt: skip
    assert not check.passed
    assert (
        "the findings change the points of the average RB by +25%; a whole position moved "
        "by more than 10% is a prompt that leans, not research about players"
    ) in check.failures
    assert (
        "the findings raise the points of 100% of the 30 RBs by more than 10%; at most 33% "
        "of a position may be moved the same way"
    ) in check.failures
    text = describe_check(check)
    assert (
        "what the findings do to a position's players on average (points; games missed; "
        "extra spread; upside):\n"
        "  RB  +25%; 0.0; 0%; 0%   (points up by more than 10%: 100% of 30, down: 0%, "
        "missing more than 2 games: 0%)\n"
        "  WR  +0%; 0.0; 0%; 0%   (points up by more than 10%: 0% of 30, down: 0%, "
        "missing more than 2 games: 0%)\n"
        "  at most 10% either way; 2 games; 35%; 75%; and 33% of a position moved one way"
    ) in text
    down = checked(rows, [finding(n, -0.25) for n in range(1, 61, 2)])
    assert leans(down) == [
        "the findings change the points of the average WR by -25%",
        "the findings lower the points of 100% of the 30 WRs by more than 10%",
    ]


def test_a_tenth_is_the_most_a_position_may_lean() -> None:
    rows = board(60, positions=("RB", "WR"))
    assert checked(rows, [finding(n, 0.10) for n in RBS]).passed
    over = checked(rows, [finding(n, 0.11) for n in RBS])
    assert [failure.split(";")[0] for failure in over.failures] == [
        "the findings change the points of the average RB by +11%",
        "the findings raise the points of 100% of the 30 RBs by more than 10%",
    ]
    assert (MAX_POSITION_LEAN, LEAN_MOVE) == (0.10, 0.10)


def test_just_under_half_of_a_position_moved_one_way_is_a_lean_too() -> None:
    # The typical (median) running back is unchanged here, which is how an earlier
    # rule let this through: the best fourteen of thirty, a quarter up.
    rows = board(60, positions=("RB", "WR"))
    best = checked(rows, [finding(n, 0.25) for n in list(RBS)[:14]])
    assert leans(best) == [
        "the findings change the points of the average RB by +12%",
        "the findings raise the points of 47% of the 30 RBs by more than 10%",
    ]
    worst = checked(rows, [finding(n, -0.25) for n in list(RBS)[-14:]])
    assert leans(worst) == [
        "the findings change the points of the average RB by -12%",
        "the findings lower the points of 47% of the 30 RBs by more than 10%",
    ]


def test_a_third_of_a_position_is_the_most_that_may_be_moved_the_same_way() -> None:
    rows = board(60, positions=("RB", "WR"))
    third = checked(rows, [finding(n, 0.25) for n in list(RBS)[:10]])
    assert third.positions["RB"].raised == pytest.approx(1 / 3)
    assert leans(third) == []
    # One more: the average (+9%) is within its limit, the share is not.
    more = checked(rows, [finding(n, 0.25) for n in list(RBS)[:11]])
    assert leans(more) == ["the findings raise the points of 37% of the 30 RBs by more than 10%"]
    # Players moved up and players moved down are counted apart: research that finds
    # as much against as for is not a lean.
    both = [finding(n, 0.25) for n in list(RBS)[:10]] + [finding(n, -0.25) for n in list(RBS)[20:]]
    mixed = checked(rows, both)
    assert mixed.positions["RB"].raised == pytest.approx(1 / 3)
    assert mixed.positions["RB"].lowered == pytest.approx(1 / 3)
    assert leans(mixed) == []
    assert pytest.approx(1 / 3) == MAX_ONE_WAY_SHARE


def test_a_position_may_be_expected_to_miss_a_game_or_two_and_no_more() -> None:
    rows = board(60, positions=("RB", "WR"))
    honest = checked(rows, [finding(n, None, games_expected=15.0) for n in RBS])
    assert honest.positions["RB"].games_missed == pytest.approx(2.0)
    assert (honest.positions["RB"].points, honest.positions["RB"].short) == (0.0, 0.0)
    assert leans(honest) == []
    # Every running back at twelve games is the position marked down by 29%.
    marked_down = checked(rows, [finding(n, None, games_expected=12.0) for n in RBS])
    assert leans(marked_down) == [
        "the findings expect the average RB to miss 5.0 games",
        "the findings expect 100% of the 30 RBs to miss more than 2 games",
    ]
    assert (
        "the findings expect the average RB to miss 5.0 games; more than 2 for a whole "
        "position is a prompt that leans"
    ) in marked_down.failures
    assert (
        "the findings expect 100% of the 30 RBs to miss more than 2 games; at most 33% of "
        "a position may"
    ) in marked_down.failures
    assert GAMES_ALLOWANCE == 2.0


def test_games_are_counted_as_they_are_applied_after_confidence() -> None:
    rows = board(60, positions=("RB", "WR"))
    # Seven games at a confidence of a fifth is fifteen games for the board.
    unsure = [finding(n, None, games_expected=7.0, confidence=0.2) for n in RBS]
    check = checked(rows, unsure)
    assert check.positions["RB"].games_missed == pytest.approx(2.0)
    assert leans(check) == []


def test_a_third_of_a_position_is_the_most_that_may_miss_much_of_the_season() -> None:
    rows = board(60, positions=("RB", "WR"))
    third = checked(rows, [finding(n, None, games_expected=12.0) for n in list(RBS)[:10]])
    assert leans(third) == []
    more = checked(rows, [finding(n, None, games_expected=12.0) for n in list(RBS)[:11]])
    assert more.positions["RB"].games_missed == pytest.approx(55 / 30)  # under two
    assert leans(more) == ["the findings expect 37% of the 30 RBs to miss more than 2 games"]


def test_a_position_given_nearly_the_largest_spread_and_upside_is_refused() -> None:
    # No finding is at the edge, so the rule about findings near the edge sees nothing.
    rows = board(60, positions=("RB", "WR"))
    findings = [finding(n, None, upside_pct=1.4, spread_pct=0.7) for n in range(1, 61)]
    check = checked(rows, findings)
    assert check.extreme == ()
    assert check.positions["RB"].spread == pytest.approx(0.7)
    assert check.positions["RB"].upside == pytest.approx(1.0)  # capped when combined
    assert [failure for failure in check.failures if "RB" in failure] == [
        "the findings give the average RB 70% of his points as extra spread; more than 35% "
        "for a whole position says nothing about any one player",
        "the findings give the average RB 100% of his points as upside; more than 75% for a "
        "whole position says nothing about any one player",
    ]
    assert len(leans(check)) == 4  # and the same of the receivers
    modest = checked(rows, [finding(n, None, upside_pct=0.7, spread_pct=0.3) for n in RBS])
    assert leans(modest) == []
    assert (MAX_TYPICAL_SPREAD, MAX_TYPICAL_UPSIDE) == (0.35, 0.75)


def test_a_position_with_a_handful_of_players_is_not_judged_as_one() -> None:
    rows = board(60, positions=("RB",) * 19 + ("QB",))  # three passers among sixty
    check = checked(rows, [finding(n, 0.12) for n in (20, 40, 60)])
    assert list(check.positions) == ["RB"]
    assert leans(check) == []
    # With no findings there is nothing to print about it.
    assert "on average" not in describe_check(checked(rows, []))


def test_projections_that_disagree_with_the_market_are_noted_not_blamed_on_research() -> None:
    # The market drafts these players in the reverse of their projected order.
    upside_down = {n: 200.0 + n for n in range(1, 41)}
    rows = board(40, points=upside_down)
    for findings in ([], [finding(5, 0.01)]):
        check = checked(rows, findings)
        assert check.projections_alone.correlation == pytest.approx(-1.0)
        assert not check.projections_alone.passed
        assert not check.researched.passed
        assert check.passed  # the findings changed nothing that matters
        assert check.failures == ()
        assert check.notes[0].startswith(
            "the projections alone do not pass the market check (rank correlation with "
            "the consensus is -1.00, below 0.80"
        )
        assert "The findings did not cause that" in check.notes[0]
        assert "note: the projections alone do not pass the market check" in describe_check(check)
    assert len(check.notes) == 1
    assert re.search(
        r"warning: \d+ far from the consensus with no finding behind it", describe_check(check)
    )


def test_players_pushed_down_by_others_are_said_to_have_no_finding_of_their_own() -> None:
    # Twenty-six players jump over the forty ahead of them.
    findings = [finding(n, 0.25) for n in range(41, 67)]
    check = checked(board(80), findings)
    assert not check.passed
    pushed = [moved for moved in check.moved if not moved.reasons]
    jumped = {f"sleeper:{n}" for n in range(41, 67)}
    assert {moved.player_id for moved in check.moved if moved.reasons} == jumped
    assert len(pushed) > 20
    assert not {moved.player_id for moved in pushed} & jumped
    assert "sleeper:20" in {moved.player_id for moved in pushed}
    assert all(-26 <= moved.spots < -24 for moved in pushed)
    # Long lists are cut in the printed check and say so.
    lines = describe_check(check).split("\n")
    start = next(i for i, line in enumerate(lines) if line.startswith("moved more than"))
    end = next(i for i, line in enumerate(lines) if line.startswith("more than 24 spots from"))
    assert end - start - 1 == MAX_LISTED + 1
    assert lines[end - 1].startswith("  ... and ")
    assert lines[end - 1].endswith(" more (see --json)")


def test_a_player_others_jumped_over_is_printed_as_such() -> None:
    # A small board and a short distance, so that the whole list is printed.
    near = CheckSettings(mover_spots=3)
    check = checked(board(12), [finding(n, 0.25) for n in range(9, 13)], settings=near)
    assert [moved.spots for moved in check.moved] == [8] * 4 + [-4] * 8
    text = describe_check(check, near)
    assert "moved more than 3 spots by the findings: 12 of 12 (100%; at most 15% may be)" in text
    assert (
        "    -4  RB  Player 1: 1 to 5\n          no finding of his own: others were moved" in text
    )
    assert "    +8  RB  Player 9: 9 to 1\n          Made-up reason 9." in text


def test_a_listed_player_with_no_projection_is_left_out_and_named() -> None:
    check = checked(board(31, points={7: None}), [finding(7, 0.1)])
    assert check.players == 31
    assert check.without_projection == ("Player 7",)
    assert check.researched.players == 30
    assert check.passed
    assert "left out, no projected points: 1 (Player 7)" in describe_check(check)
    many = checked(board(40, points=dict.fromkeys(range(1, 13))), [])
    assert "left out, no projected points: 12 (Player 1, " in describe_check(many)
    assert ", ...)" in describe_check(many)


def test_findings_are_not_judged_on_a_short_board() -> None:
    # The first paid pilot: one of three researched players had a sprained ankle. On
    # the top 10 that failed the agreement limit, on the top 30 it changed nothing.
    # Here the best player of twenty drops three places.
    rows, drop = board(60), [finding(1, -0.012)]
    short = checked(rows, drop, top=20)
    assert short.failures == (
        "the board has 20 players, and findings are judged on 30 or more: on a short list "
        "one player changing places moves every measure. Check them on the board they "
        "will be used on",
    )
    assert checked(rows, drop, top=30).passed
    # A short board without findings has nothing to refuse, and one too short to
    # compare with the market at all says that instead.
    assert checked(rows, [], top=20).passed
    assert MIN_JUDGED_PLAYERS == 30
    # Whatever else such findings break is not reported: it would measure the list.
    wild = checked(rows, [finding(n, 0.25) for n in range(11, 21)], top=20)
    assert len(wild.failures) == 1


def test_findings_on_a_board_too_small_to_compare_are_refused() -> None:
    # Findings that cannot be checked are not findings that passed.
    check = checked(board(5), [finding(1, 0.1)])
    assert check.researched.correlation is None
    assert check.failures == (
        "the findings cannot be checked against the market: only 5 players are on both "
        "lists; 10 are needed",
    )
    assert "only 5 players are on both lists" in check.notes[0]
    assert "rank agreement with the market: not measurable (projections alone: not measurable" in (
        describe_check(check)
    )
    # Without findings there is nothing to refuse, and the small board is a note.
    empty = checked(board(5), [])
    assert empty.passed
    assert len(empty.notes) == 1


def test_the_position_mix_at_the_top_is_shown_where_it_differs() -> None:
    # Every receiver is projected the same, so few of them stand out from the rest.
    points = {n: 250.0 - n * 0.01 for n in range(1, 61) if n % 2 == 0}
    check = checked(board(60, positions=("WR", "RB"), points=points), [])
    assert check.researched.position_mix == {Position.RB: (29, 25), Position.WR: (21, 25)}
    text = describe_check(check)
    assert "top 50 by position, RB: ours 29, market 25" in text
    assert "top 50 by position, WR: ours 21, market 25" in text
    assert "warning: 29 RB in our top 50, 25 in the consensus top 50" in text


# --------------------------------------------------------------- what is assumed


def test_every_list_of_draft_positions_has_its_league() -> None:
    assert set(FORMATS) == set(ADP_KEYS)
    assert [FORMATS[key].points_per_reception for key in ADP_KEYS] == [1.0, 0.5, 0.0, 1.0]
    assert [key for key in ADP_KEYS if FORMATS[key].superflex] == ["adp_2qb"]
    usual = standard_lineup()
    assert sum(usual.slots.values()) == 15
    assert RosterSlot.SUPER_FLEX not in usual.slots
    assert standard_lineup(superflex=True).slots[RosterSlot.SUPER_FLEX] == 1


def test_the_league_follows_the_list_of_draft_positions() -> None:
    rows = board(40, positions=("QB", "RB", "WR", "TE"))
    check = checked(rows, [], adp_key="adp_2qb", teams=10)
    assert (check.adp_key, check.scoring, check.teams) == ("adp_2qb", "PPR with a superflex", 10)
    assert "in a 10-team PPR with a superflex league" in describe_check(check)


def test_settings_that_make_no_sense_are_refused() -> None:
    rows = board(20)
    players = players_from_rows(rows, top=20)
    with pytest.raises(ValueError, match="adp_key"):
        check_board(rows, players, [], adp_key="adp_dynasty")
    for teams in (1, MAX_TEAMS + 1):
        with pytest.raises(ValueError, match="teams"):
            check_board(rows, players, [], teams=teams)
    for drop in (-0.1, 2.5):
        with pytest.raises(ValueError, match="max_agreement_drop"):
            check_board(rows, players, [], max_agreement_drop=drop)
    with pytest.raises(ValueError, match="names one twice"):
        check_board(rows, [*players, players[0]], [])


# ------------------------------------------------------- findings near the edge


@pytest.mark.parametrize(
    ("fields", "extreme"),
    [
        ({"points_pct": 0.5}, True),
        ({"points_pct": -0.5}, True),
        ({"points_pct": 0.49}, False),
        ({"points_pct": None, "spread_pct": 0.75}, True),
        ({"points_pct": None, "spread_pct": 0.74}, False),
        ({"points_pct": None, "upside_pct": 1.5}, True),
        ({"points_pct": None, "upside_pct": 1.49}, False),
        ({"points_pct": None, "games_expected": 4.0}, True),
        ({"points_pct": None, "games_expected": 4.5}, False),
        # After the finding's confidence, as it is applied: a finding nobody believes
        # changes nothing.
        ({"points_pct": -1.0, "confidence": 0.0}, False),
        ({"points_pct": 1.0, "confidence": 0.5}, True),
        ({"points_pct": 1.0, "confidence": 0.49}, False),
        ({"points_pct": None, "upside_pct": 2.0, "confidence": 0.7}, False),
        ({"points_pct": None, "upside_pct": 2.0, "confidence": 0.75}, True),
        ({"points_pct": None, "games_expected": 0.0, "confidence": 0.5}, False),
        ({"points_pct": None, "games_expected": 0.0, "confidence": 0.8}, True),
        # Spread is not shrunk by confidence when findings are combined, so not here.
        ({"points_pct": None, "spread_pct": 0.75, "confidence": 0.0}, True),
    ],
)
def test_what_counts_as_a_finding_near_the_edge(fields: dict[str, Any], extreme: bool) -> None:
    points = fields.pop("points_pct", 0.0)
    check = checked(board(60), [finding(5, points, **fields)])
    assert check.extreme == (("Player 5",) if extreme else ())
    assert EXTREME == {
        "points_pct": 0.5,
        "spread_pct": 0.75,
        "upside_pct": 1.5,
        "games_expected": 4.0,
    }


def test_a_few_findings_near_the_edge_pass_and_are_named() -> None:
    # Six of sixty is the most that may be: the rule is "more than a tenth".
    findings = [finding(n, 0.0, spread_pct=1.0) for n in range(55, 61)]
    check = checked(board(60), findings)
    assert check.passed
    assert check.extreme == tuple(f"Player {n}" for n in range(55, 61))
    text = describe_check(check)
    assert (
        "with a finding near the edge of its range: 6 of 60 players (at most 10% may): "
        "Player 55, Player 56, Player 57, Player 58, Player 59, Player 60"
    ) in text
    assert MAX_EXTREME_SHARE == 0.10


def test_a_pass_full_of_findings_near_the_edge_fails_though_no_rank_moved() -> None:
    # Every late player is given the largest upside and spread: the order of the board
    # is as it was, so only this rule can see that the pass went wrong.
    findings = [finding(n, 0.0, upside_pct=2.0, spread_pct=1.0) for n in range(40, 61)]
    check = checked(board(60), findings)
    assert check.moved == ()
    assert not check.passed
    assert check.failures == (
        "21 of 60 players (35%) have a finding near the edge of what a finding may say; "
        "at most 10% may",
    )
    text = describe_check(check)
    assert "Player 48, Player 49, ..." in text  # ten names, then no more
    assert "Player 50" not in text.split("near the edge of its range")[1].splitlines()[0]
    assert (
        "FAILED: 21 of 60 players (35%) have a finding near the edge of what a finding may "
        "say; at most 10% may"
    ) in text


def test_a_player_with_several_findings_near_the_edge_counts_once() -> None:
    findings = [
        finding(7, 0.0, upside_pct=2.0),
        finding(7, 0.0, criterion="age_arc", games_expected=2.0),
    ]
    assert checked(board(60), findings).extreme == ("Player 7",)


def test_findings_near_the_edge_about_other_players_are_not_counted() -> None:
    findings = [finding(n, 0.0, upside_pct=2.0) for n in range(100, 140)]
    check = checked(board(60), findings)
    assert check.passed
    assert (check.extreme, check.findings_about_others) == ((), 40)


# ------------------------------------------------------------- the command


def save(folder: Path, rows: list[SleeperStatRow]) -> Path:
    path = folder / "projections.json"
    path.write_text(json.dumps([row.model_dump(mode="json") for row in rows]))
    return path


def keep(store: ResearchStore, *findings: Finding) -> None:
    keep_findings(store, *findings)


def command(payload: Path, cache: Path, *more: str) -> list[str]:
    start = ["research", "check", "--projections", str(payload), "--season", SEASON]
    return [*start, "--dir", str(cache), *more]


def test_the_command_checks_the_findings_in_the_cache(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = save(tmp_path, board(60))
    cache = tmp_path / "cache"
    keep(ResearchStore(cache), finding(1, -0.10, summary="Lost the job."), finding(2, 0.01))
    keep(ResearchStore(cache), finding(3, 0.01, criterion="age_arc"))
    assert cli.main(command(payload, cache)) == 0
    out = capsys.readouterr().out
    assert "findings in the cache: 3 about 3 of these players (57 have none)" in out
    assert "   -29  RB  Player 1: 1 to 30" in out
    assert "          Lost the job." in out
    assert out.rstrip().endswith("PASSED: the findings may be used")
    # Another season's findings are not this season's.
    assert cli.main([*command(payload, cache)[:5], "2026", "--dir", str(cache)]) == 0
    assert "there are no findings in the cache" in capsys.readouterr().out


def test_the_command_fails_a_board_the_findings_broke(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = save(tmp_path, board(40))
    cache = tmp_path / "cache"
    keep(ResearchStore(cache), *(finding(n, 0.25) for n in range(33, 41)))
    assert cli.main(command(payload, cache)) == research_cli.EXIT_CHECK_FAILED == 1
    assert "FAILED: the findings moved 8 of 40 players (20%)" in capsys.readouterr().out
    # A smaller list leaves the broken part out, and passes.
    assert cli.main(command(payload, cache, "--top", "30")) == 0
    capsys.readouterr()


def test_the_command_prints_the_whole_check_as_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = save(tmp_path, board(60, positions=("WR", "RB")))
    cache = tmp_path / "cache"
    keep(ResearchStore(cache), finding(1, -0.10))
    assert cli.main(command(payload, cache, "--json", "--adp", "adp_std", "--teams", "10")) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["passed"] is True
    assert (printed["adp_key"], printed["scoring"], printed["teams"]) == ("adp_std", "standard", 10)
    assert printed["findings"] == 1
    assert [moved["player_id"] for moved in printed["moved"]] == ["sleeper:1"]
    assert printed["researched"]["players"] == 60
    assert printed["failures"] == []


def test_the_command_refuses_what_it_cannot_check(tmp_path: Path) -> None:
    payload = save(tmp_path, board(20))
    cache = tmp_path / "cache"
    for teams in ("1", str(MAX_TEAMS + 1)):
        with pytest.raises(SystemExit, match="--teams must be between 2 and 32"):
            cli.main(command(payload, cache, "--teams", teams))
    with pytest.raises(SystemExit, match="cannot check research"):
        cli.main([*command(payload, cache)[:4], "--season", "next year", "--dir", str(cache)])
    with pytest.raises(SystemExit, match="--top must be between 1 and"):
        cli.main(command(payload, cache, "--top", "0"))
    not_a_payload = tmp_path / "notes.json"
    not_a_payload.write_text("these are not rows")
    with pytest.raises(SystemExit, match="it is not a projections payload"):
        cli.main(command(not_a_payload, cache))


def test_the_command_refuses_rows_of_one_week(tmp_path: Path) -> None:
    rows = [row.model_copy(update={"week": 3}) for row in board(20)]
    payload = save(tmp_path, rows)
    with pytest.raises(
        SystemExit, match=r"cannot check .*projections\.json: these are weekly rows"
    ):
        cli.main(command(payload, tmp_path / "cache"))


def test_checking_calls_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_client() -> None:
        raise AssertionError("no client may be built here: nothing is to be called")

    monkeypatch.setattr(research_cli, "_sdk", no_client)
    payload = save(tmp_path, board(20))
    assert cli.main(command(payload, tmp_path / "cache")) == 0
    assert not (tmp_path / "cache").exists()  # and it writes nothing
    capsys.readouterr()


def test_the_command_leaves_stale_findings_out_and_says_how_many(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = save(tmp_path, board(40))
    cache = tmp_path / "cache"
    store = ResearchStore(cache)
    # What broke the board in the test above, but judged with an older prompt...
    keep_findings(store, *(finding(n, 0.25) for n in range(33, 40)), version="0")
    # ...and one judged from notes that have been gathered again since.
    keep(store, finding(40, 0.25), finding(2, 0.01))
    pack = store.pack(SEASON, "sleeper:40")
    assert pack is not None
    store.save_pack(pack.model_copy(update={"text": pack.text + " And something new."}))
    assert cli.main(command(payload, cache)) == 0
    out = capsys.readouterr().out
    assert "findings in the cache: 1 about 1 of these players (39 have none)" in out
    assert (
        "(8 stale findings were left out: judged from older notes or with an older prompt)"
    ) in out
    assert cli.main(command(payload, cache, "--json")) == 0
    printed = json.loads(capsys.readouterr().out)
    assert (printed["findings"], printed["stale_left_out"], printed["extreme"]) == (1, 8, [])


def test_the_command_leaves_out_findings_a_checker_objected_to(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = save(tmp_path, board(40))
    cache = tmp_path / "cache"
    store = ResearchStore(cache)
    # What broke the board above, but objected to and never given again.
    keep_findings(store, *(finding(n, 0.25) for n in range(33, 40)), disputed=True)
    keep(store, finding(2, 0.01))
    assert cli.main(command(payload, cache)) == 0
    out = capsys.readouterr().out
    assert "findings in the cache: 1 about 1 of these players (39 have none)" in out
    assert (
        "(7 findings were left out: a checker objected to them and they were not given "
        "again; the next run checks them once more)"
    ) in out
    assert "stale findings" not in out
    assert cli.main(command(payload, cache, "--json")) == 0
    printed = json.loads(capsys.readouterr().out)
    assert (printed["findings"], printed["disputed_left_out"]) == (1, 7)


def test_each_player_carries_where_he_is_drafted_and_what_is_projected() -> None:
    # What a judge is shown as the consensus he adjusts.
    rows = [
        row.model_copy(update={"stats": {**row.stats, "pts_ppr": 400.0 - 10 * int(row.player_id)}})
        for row in board(6, positions=("RB", "WR"))
    ]
    rows[3] = rows[3].model_copy(
        update={"stats": {k: v for k, v in rows[3].stats.items() if k != "pts_ppr"}}
    )
    players = players_from_rows(rows, top=5)
    assert [
        (p.player_id, p.position.value, p.drafted, p.position_drafted, p.projected_points)
        for p in players
    ] == [
        ("sleeper:1", "WR", 1, 1, 390.0),
        ("sleeper:2", "RB", 2, 1, 380.0),
        ("sleeper:3", "WR", 3, 2, 370.0),
        ("sleeper:4", "RB", 4, 2, None),
        ("sleeper:5", "WR", 5, 3, 350.0),
    ]
    # The place is the place on the list asked for.
    by_standard = [
        row.model_copy(update={"stats": {**row.stats, "adp_std": 7.0 - int(row.player_id)}})
        for row in rows
    ]
    assert [
        (p.player_id, p.drafted) for p in players_from_rows(by_standard, top=2, adp_key="adp_std")
    ] == [
        ("sleeper:6", 1),
        ("sleeper:5", 2),
    ]
