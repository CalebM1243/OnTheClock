"""Ranking the options at a pick, worked by hand.

The league in most of these tests starts one RB and one kicker and has one bench spot.
Replacement levels: RB 100, K 120. Waiver levels: RB 70, K 118. The team has a
150-point running back; on the board are a 130-point kicker (10 over replacement as a
starter) and a 120-point running back (a backup: 50 over the waiver level, needed
with chance 1 - exp(-0.15)).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.recommend import picks as picks_module
from ontheclock.recommend.picks import (
    MAX_AHEAD,
    MAX_LOOK_AHEAD_WORK,
    MAX_TOO_CLOSE,
    Advice,
    AdviceSettings,
    Candidate,
    _cases,
    _expected_best,
    _hold_to_the_better,
    _picks_ahead,
    _Strengths,
    _taken,
    _urgency,
    _with_ties_settled,
    advise,
)
from ontheclock.recommend.team import Asset, Role, TeamModel
from ontheclock.valuation.replacement import ReplacementLevels

QB, RB, K = Position.QB, Position.RB, Position.K
LINEUP = RosterRequirements.from_slot_list([RosterSlot.RB, RosterSlot.K, RosterSlot.BENCH])
LEVELS = ReplacementLevels(points={RB: 100.0, K: 120.0}, starters={}, waiver={RB: 70.0, K: 118.0})
BACKUP = 1 - math.exp(-0.15)
AS_BACKUP = BACKUP * 50.0  # what the 120-point back adds from the bench


def asset(player_id: str, position: Position | None, points: float) -> Asset:
    return Asset(player_id, player_id.upper(), position, points)


MINE = [asset("rb1", RB, 150.0)]
KICKER = asset("k1", K, 130.0)
BACK = asset("rb2", RB, 120.0)


@pytest.fixture
def model() -> TeamModel:
    return TeamModel(LINEUP, LEVELS)


def by_id(advice: Advice) -> dict[str, float]:
    return {option.player_id: option.score for option in advice.options}


# ------------------------------------------------------------------- the pieces


def test_the_expected_best_of_what_may_be_left() -> None:
    assert _expected_best([]) == (0.0, None)
    assert _expected_best([(10.0, 1.0), (8.0, 1.0)]) == (10.0, 0)
    # The second counts only when the first is gone.
    expected, likeliest = _expected_best([(8.0, 0.5), (10.0, 0.5)])
    assert (expected, likeliest) == (10 * 0.5 + 8 * 0.5 * 0.5, 1)
    # Nothing is taken that adds nothing, and nothing after a sure thing matters.
    assert _expected_best([(10.0, 0.5), (-3.0, 1.0)]) == (5.0, 0)
    assert _expected_best([(10.0, 1.0), (9.0, 1.0), (8.0, 0.3)]) == (10.0, 0)
    # The one that carries most of the expectation need not be the best one.
    expected, likeliest = _expected_best([(10.0, 0.1), (8.0, 1.0)])
    assert expected == pytest.approx(1.0 + 8 * 0.9)
    assert likeliest == 1


def test_how_likely_a_player_is_to_last_given_that_he_is_there_now() -> None:
    assert Candidate(KICKER).stays is None
    assert Candidate(KICKER, 1.0, 0.4).stays == 0.4
    assert Candidate(KICKER, 0.8, 0.4).stays == 0.5
    assert Candidate(KICKER, 0.3, 0.4).stays == 1.0  # (rounding in the odds)
    assert Candidate(KICKER, 0.0, 0.0).stays == 0.0


def test_the_two_waits_between_a_teams_turns_are_taken_in_turn() -> None:
    assert [Candidate(KICKER).lasts(turns) for turns in (1, 2, 5)] == [1.0, 1.0, 1.0]
    # Only one wait known: every wait is taken to be like it.
    same = Candidate(KICKER, 1.0, 0.5)
    assert same.stays_after == 0.5
    assert [same.lasts(turns) for turns in (1, 2, 3)] == pytest.approx([0.5, 0.25, 0.125])
    # A short wait, then a long one, and so on.
    uneven = Candidate(KICKER, 0.8, 0.4, p_after=0.1)
    assert (uneven.stays, uneven.stays_after) == (0.5, 0.25)
    assert [uneven.lasts(turns) for turns in (1, 2, 3, 4)] == pytest.approx(
        [0.5, 0.5 * 0.25, 0.5 * 0.25 * 0.5, 0.5 * 0.25 * 0.5 * 0.25]
    )
    # No wait at all before the following pick (back to back), then a real one.
    corner = Candidate(KICKER, 1.0, 1.0, p_after=0.5)
    assert [corner.lasts(turns) for turns in (1, 2, 3, 4)] == [1.0, 0.5, 0.5, 0.25]
    assert Candidate(KICKER, 1.0, 0.0, p_after=0.0).stays_after == 0.0
    assert Candidate(KICKER, 1.0, 0.3, p_after=0.4).stays_after == 1.0  # (rounding)
    with pytest.raises(ValueError, match="p_after"):
        Candidate(KICKER, p_after=1.5)


# ---------------------------------------------------------------- today's value


def test_without_predictions_the_options_are_ranked_by_what_they_add_today(
    model: TeamModel,
) -> None:
    advice = advise(model, MINE, [Candidate(BACK, value=20.0), Candidate(KICKER)], spots=3)
    first, second = advice.options
    assert (first.player_id, first.team_value, first.score) == ("k1", 10.0, 10.0)
    assert (first.role, first.slot, first.depth) == (Role.STARTER, RosterSlot.K, None)
    assert (first.next_best, first.behind_best, first.p_top) == (None, 0.0, None)
    assert first.replaces is None  # he starts in an open slot: the back keeps his
    assert second.player_id == "rb2"
    assert second.team_value == pytest.approx(AS_BACKUP)
    assert (second.role, second.slot, second.depth) == (Role.BENCH, None, 1)
    assert second.behind_best == pytest.approx(10.0 - AS_BACKUP)
    assert (second.value, second.points, second.name) == (20.0, 120.0, "RB2")
    assert (advice.looked_ahead, advice.why_not_ahead) == (
        False,
        "no pick predictions for this draft",
    )
    assert (advice.open_slots, advice.unfilled_slots, advice.candidates) == (
        (RosterSlot.K,),
        (),
        2,
    )


def test_a_better_player_names_the_starter_he_would_replace(model: TeamModel) -> None:
    advice = advise(model, MINE, [Candidate(asset("rb0", RB, 180.0))], spots=3)
    (option,) = advice.options
    assert (option.role, option.slot, option.replaces) == (Role.STARTER, RosterSlot.RB, "RB1")
    # 30 more in the slot, and the old starter becomes the backup.
    assert option.team_value == pytest.approx(30.0 + BACKUP * 80.0)
    nameless = [Asset("rb1", "", RB, 150.0)]
    (option,) = advise(model, nameless, [Candidate(asset("rb0", RB, 180.0))], spots=3).options
    assert option.replaces == "rb1"


# ------------------------------------------------------------------ wait or take


def test_a_player_who_will_last_can_wait_for_one_who_will_not(model: TeamModel) -> None:
    # The kicker adds more today, but he will almost surely be there next time, and the
    # running back will not.
    candidates = [Candidate(KICKER, 1.0, 0.95), Candidate(BACK, 1.0, 0.2)]
    advice = advise(model, MINE, candidates, spots=3)
    assert (advice.looked_ahead, advice.why_not_ahead) == (True, None)
    first, second = advice.options
    assert first.player_id == "rb2"
    assert first.next_best == pytest.approx(10.0 * 0.95)  # the kicker, next time
    assert first.score == pytest.approx(AS_BACKUP + 9.5)
    assert second.player_id == "k1"
    assert second.next_best == pytest.approx(AS_BACKUP * 0.2)
    assert second.score == pytest.approx(10.0 + AS_BACKUP * 0.2)
    assert second.behind_best == pytest.approx(first.score - second.score)
    assert (first.stays, second.stays) == (0.2, 0.95)
    # A later turn can be made to count for less than today.
    wary = advise(model, MINE, candidates, spots=3, settings=AdviceSettings(later_weight=0.9))
    assert wary.options[0].next_best == pytest.approx(10.0 * 0.95 * 0.9)
    # If the back is just as sure to last, today's value decides again.
    calm = advise(model, MINE, [Candidate(KICKER, 1.0, 0.95), Candidate(BACK, 1.0, 0.95)], spots=3)
    assert [option.player_id for option in calm.options] == ["k1", "rb2"]


def test_the_next_pick_counts_the_best_of_several_that_may_be_left(model: TeamModel) -> None:
    second_kicker = asset("k2", K, 125.0)
    candidates = [
        Candidate(KICKER, 1.0, 0.95),
        Candidate(BACK, 1.0, 0.2),
        Candidate(second_kicker, 1.0, 0.9),
    ]
    scores = by_id(advise(model, MINE, candidates, spots=3))
    # Back now: the first kicker if he is there (10), else the second (5).
    assert scores["rb2"] == pytest.approx(AS_BACKUP + 10 * 0.95 + 5 * 0.9 * 0.05)
    # First kicker now: the back from the bench if he lasts, else the other kicker as
    # a spare (7 over the waiver level, needed with the same small chance).
    spare = BACKUP * 7.0
    assert scores["k1"] == pytest.approx(10.0 + AS_BACKUP * 0.2 + spare * 0.9 * 0.8)


def test_a_player_with_no_odds_is_taken_to_last_and_one_sure_to_go_is_not_counted(
    model: TeamModel,
) -> None:
    unknown = asset("rb9", RB, 110.0)  # deep: the predictions do not know him
    gone = asset("rb3", RB, 119.0)
    candidates = [
        Candidate(KICKER, 1.0, 0.5),
        Candidate(unknown),
        Candidate(gone, 1.0, 0.0),
    ]
    scores = by_id(advise(model, MINE, candidates, spots=3))
    # Kicker now: next time the deep back is there for sure (40 over the waiver level).
    assert scores["k1"] == pytest.approx(10.0 + BACKUP * 40.0)
    # Deep back now: the kicker half the time; the other back is gone.
    assert scores["rb9"] == pytest.approx(BACKUP * 40.0 + 5.0)


def test_the_last_pick_is_valued_on_its_own_and_counts_what_is_left_unfilled(
    model: TeamModel,
) -> None:
    candidates = [Candidate(KICKER, 1.0, 0.95), Candidate(BACK, 1.0, 0.2)]
    advice = advise(model, MINE, candidates, spots=2)
    assert (advice.looked_ahead, advice.why_not_ahead) == (False, "this is the team's last pick")
    first, second = advice.options
    assert (first.player_id, first.team_value) == ("k1", 10.0)
    # The back leaves the kicker slot to the waiver wire: 2 points less than a pick.
    assert second.team_value == pytest.approx(AS_BACKUP - 2.0)
    assert (first.next_best, second.next_best) == (None, None)
    # The same when the caller says there is no later pick (a traded-away round).
    told = advise(model, MINE, candidates, spots=3, later_pick=False)
    assert told.why_not_ahead == "this is the team's last pick"


def test_a_full_roster_gets_no_options(model: TeamModel) -> None:
    team = [*MINE, KICKER, BACK]
    advice = advise(model, team, [Candidate(asset("rb5", RB, 90.0))], spots=3)
    assert advice.options == ()
    assert (advice.looked_ahead, advice.why_not_ahead) == (False, "the roster is full")
    assert advice.candidates == 1


# --------------------------------------------------------------- before the turn


def test_before_the_turn_each_option_gets_its_chance_of_being_the_best_left(
    model: TeamModel,
) -> None:
    candidates = [Candidate(KICKER, 0.9, 0.6), Candidate(BACK, 0.5, 0.1)]
    advice = advise(model, MINE, candidates, spots=3, on_the_clock=False)
    first, second = advice.options
    assert (first.player_id, second.player_id) == ("rb2", "k1")
    assert (first.p_here, second.p_here) == (0.5, 0.9)
    assert first.stays == pytest.approx(0.2)
    assert second.stays == pytest.approx(2 / 3)
    assert first.score == pytest.approx(AS_BACKUP + 10.0 * 2 / 3)
    assert second.score == pytest.approx(10.0 + AS_BACKUP * 0.2)
    # The back is the pick if he is there; the kicker if he is there and the back is not.
    assert first.p_top == 0.5
    assert second.p_top == pytest.approx(0.9 * 0.5)


# ------------------------------------------------------------------------ limits

TWO_QB = RosterRequirements.from_slot_list(
    [RosterSlot.QB, RosterSlot.RB, RosterSlot.BENCH, RosterSlot.BENCH]
)
QB_LEVELS = ReplacementLevels(
    points={QB: 250.0, RB: 100.0}, starters={}, waiver={QB: 200.0, RB: 70.0}
)


def test_a_position_the_team_may_take_no_more_of_is_left_out() -> None:
    model = TeamModel(TWO_QB, QB_LEVELS)
    mine = [asset("qb1", QB, 300.0)]
    passers = [Candidate(asset(f"qb{n}", QB, 290.0 - n)) for n in (2, 3)]
    others = [Candidate(asset("rb1", RB, 150.0)), Candidate(asset("x", None, 10.0))]
    advice = advise(model, mine, [*passers, *others], spots=4, room={QB: 0})
    assert [option.player_id for option in advice.options] == ["rb1", "x"]
    assert advice.ruled_out == {QB: 2}
    assert advice.candidates == 4
    # With room, they are options again.
    free = advise(model, mine, [*passers, *others], spots=4, room={QB: 1})
    assert {option.player_id for option in free.options} == {"qb2", "qb3", "rb1", "x"}
    assert free.ruled_out == {}


def test_taking_the_last_one_allowed_rules_the_position_out_for_the_next_pick() -> None:
    model = TeamModel(TWO_QB, QB_LEVELS)
    mine = [asset("qb1", QB, 300.0)]
    candidates = [
        Candidate(asset("rba", RB, 150.0), 1.0, 1.0),
        Candidate(asset("rbb", RB, 140.0), 1.0, 1.0),
        Candidate(asset("qb2", QB, 260.0), 1.0, 1.0),
    ]
    spare_back = BACKUP * (140.0 - 70.0)
    spare_passer = BACKUP * (260.0 - 200.0)
    assert spare_back > spare_passer
    one_ahead = AdviceSettings(ahead=1)
    free = advise(model, mine, candidates, spots=4, settings=one_ahead)
    assert free.options[0].player_id == "rba"
    assert free.options[0].next_best == pytest.approx(spare_back)
    limited = advise(model, mine, candidates, spots=4, room={RB: 1}, settings=one_ahead)
    assert limited.options[0].player_id == "rba"
    assert limited.options[0].next_best == pytest.approx(spare_passer)
    assert limited.ruled_out == {}  # today both backs can still be taken
    # Each pick uses one of the position's places, no more: with two, both backs fit.
    roomy = advise(model, mine, candidates, spots=4, room={RB: 2}, settings=one_ahead)
    assert roomy.options[0].player_id == "rba"
    assert roomy.options[0].next_best == pytest.approx(spare_back)


# ------------------------------------------------------------ several picks ahead

DEF = Position.DEF
DEEP = RosterRequirements.from_slot_list(
    [RosterSlot.RB, RosterSlot.K, RosterSlot.DEF, *[RosterSlot.BENCH] * 3]
)
DEEP_LEVELS = ReplacementLevels(
    points={RB: 100.0, K: 100.0, DEF: 90.0},
    starters={},
    waiver={RB: 70.0, K: 100.0, DEF: 90.0},
)
DEFENSE = asset("d1", DEF, 105.0)  # 15 over replacement
KICKER_12 = asset("k9", K, 112.0)  # 12 over replacement
BACK_130 = asset("rbx", RB, 130.0)  # a backup: BACKUP x 60
BACK_110 = asset("rby", RB, 110.0)
FIRST_BACKUP = BACKUP * 60.0
THEN_SECOND = (1 - math.exp(-0.15) * 1.15) * 40.0  # the 110-point back behind him


def test_players_sure_to_last_wait_however_many_of_them_there_are() -> None:
    """A defense and a kicker add more today than a backup back and will both be there
    for rounds; the back will not. One pick ahead, the defense goes first because the
    kicker fills the next pick anyway. Played out to the end, the back goes first:
    the team ends with all three either way, and only by waiting on him can it lose
    anything."""
    model = TeamModel(DEEP, DEEP_LEVELS)
    candidates = [
        Candidate(DEFENSE, 1.0, 1.0),
        Candidate(KICKER_12, 1.0, 1.0),
        Candidate(BACK_130, 1.0, 0.3),
        Candidate(BACK_110, 1.0, 1.0),
    ]
    short = advise(model, MINE, candidates, spots=6, settings=AdviceSettings(ahead=1))
    assert short.options[0].player_id == "d1"
    assert short.options[0].next_best == pytest.approx(12.0)
    far = advise(model, MINE, candidates, spots=6)
    assert far.options[0].player_id == "rbx"
    # After the back: the defense, the kicker, then the other back as second backup.
    assert far.options[0].next_best == pytest.approx(15.0 + 12.0 + THEN_SECOND)
    assert far.options[0].score == pytest.approx(FIRST_BACKUP + 15.0 + 12.0 + THEN_SECOND)
    # After the defense the team takes the good back at its next turn if he is there
    # (3 times in 10), then the kicker, then the other back as second backup. If he
    # is not, the kicker, then the other back as its first backup. Both cases are
    # played out, each with its chance.
    defense = next(option for option in far.options if option.player_id == "d1")
    with_him = FIRST_BACKUP + 12.0 + THEN_SECOND
    without = 12.0 + BACKUP * 40.0
    assert defense.next_best == pytest.approx(0.3 * with_him + 0.7 * without)
    assert defense.behind_best is not None
    assert defense.behind_best == pytest.approx(far.options[0].score - defense.score)
    assert defense.behind_best > 1.0


def test_a_long_wait_after_a_short_one_is_counted_as_long() -> None:
    """A defense and a kicker who are sure to be there at the following pick, which
    comes soon, and a backup back who adds least today and may not be. Taking the
    wait after it to be as short, both can wait behind the back. Told that neither
    lasts that longer wait, the team cannot have the two of them after the back: the
    defense goes first, the kicker next, and the back if he is still there."""
    model = TeamModel(DEEP, DEEP_LEVELS)

    def first(after: float | None) -> str:
        known = after is not None
        candidates = [
            Candidate(DEFENSE, 1.0, 1.0, p_after=after),
            Candidate(KICKER_12, 1.0, 1.0, p_after=after),
            Candidate(BACK_130, 1.0, 0.5, p_after=0.25 if known else None),
        ]
        return advise(model, MINE, candidates, spots=6).options[0].player_id

    assert first(None) == "rbx"
    assert first(1.0) == "rbx"
    assert first(0.0) == "d1"


def test_who_is_taken_is_the_best_there_or_the_most_urgent() -> None:
    pairs = [(10.0, 0.5), (8.0, 1.0), (6.0, 1.0)]
    # Best first: the 10 if he is there, else the 8; the 6 never.
    expected, likeliest, chosen = _taken(pairs)
    assert expected == pytest.approx(9.0)
    assert likeliest == 0
    assert chosen == [1.0, 0.5, 0.0]
    assert _expected_best(pairs) == (expected, likeliest)
    # By urgency the order is as given: the 6 first, and he is always there.
    expected, likeliest, chosen = _taken(pairs, [0.0, 1.0, 2.0])
    assert expected == pytest.approx(6.0)
    assert likeliest == 2
    assert chosen == [0.0, 0.0, 1.0]
    # Of equal urgency, the one worth more; and nobody worth nothing is taken,
    # however urgent.
    expected, likeliest, chosen = _taken([(5.0, 0.5), (7.0, 0.5), (-1.0, 1.0)], [1.0, 1.0, 9.0])
    assert expected == pytest.approx(7.0 * 0.5 + 5.0 * 0.5 * 0.5)
    assert likeliest == 1
    assert chosen == [0.5, 1.0, 0.0]
    assert _taken([]) == (0.0, None, [])


def test_urgency_is_worth_less_what_the_position_offers_a_turn_later() -> None:
    # Two quarterbacks: the better one will be gone, the other will not. A kicker far
    # above anything his position offers later. A player of no position.
    pairs = [(25.0, 1.0), (24.0, 1.0), (19.0, 0.9), (3.0, 1.0)]
    positions = [Position.QB, Position.QB, K, None]
    urgency = _urgency(pairs, positions, [0.0, 1.0, 0.1, 0.5])
    assert urgency == pytest.approx([25.0 - 24.0, 24.0 - 24.0, 19.0 - 1.9, 3.0 - 1.5])
    # So the kicker goes before either quarterback, who add more today.
    assert _taken(pairs, urgency)[1] == 2
    assert _urgency([], [], []) == []


def test_the_ways_a_turn_can_go_are_the_positions_it_may_take() -> None:
    pairs = [(9.0, 0.2), (8.0, 0.5), (3.0, 1.0), (7.0, 0.9), (1.0, 1.0)]
    positions = [RB, RB, K, DEF, None]
    # Taken in this order: each with his chance if all before him are gone.
    _, _, chosen = _taken(pairs)
    assert chosen == pytest.approx([1.0, 0.8, 0.04, 0.4, 0.0])
    # A back 0.2 + 0.4 (the second one is the likelier), the defense 0.36, the kicker
    # 0.04. In the back's case the first back was the one taken one time in three.
    backs, defense, kicker = _cases(pairs, positions, chosen)
    assert (backs.taken, defense.taken, kicker.taken) == (1, 3, 2)
    assert (backs.share, defense.share, kicker.share) == pytest.approx((0.6, 0.36, 0.04))
    assert backs.others == pytest.approx({0: 0.2 / 0.6})
    assert defense.others == kicker.others == {}
    # A way too rare to follow is counted as the ones that are followed.
    monkey = pytest.MonkeyPatch()
    monkey.setattr(picks_module, "MIN_CASE", 0.1)
    backs, defense = _cases(pairs, positions, chosen)
    monkey.undo()
    assert (backs.share, defense.share) == pytest.approx((0.6 / 0.96, 0.36 / 0.96))
    # The likeliest position is always followed, however unlikely; nothing is none.
    only, nobody = _cases([(5.0, 0.001)], [K], [1.0])
    assert (only.taken, nobody.taken) == (0, None)
    assert (only.share, nobody.share) == pytest.approx((0.001, 0.999))
    assert _cases([(-1.0, 1.0)], [K], [0.0]) == []
    spread = [(6.0 - n, 0.3) for n in range(5)]
    many = _cases(spread, [RB, K, DEF, QB, None], _taken(spread)[2])
    assert [case.taken for case in many] == [0, 1, 2, None]  # MAX_CASES and nobody
    assert sum(case.share for case in many) == pytest.approx(1.0)


def test_finding_nobody_there_is_a_way_of_its_own() -> None:
    """Two players the team wants, each there half the time: one time in four it
    finds neither, and that share stays apart instead of being counted as a pick."""
    pairs = [(9.0, 0.5), (4.0, 0.5)]
    back, kicker, nobody = _cases(pairs, [RB, K], _taken(pairs)[2])
    assert (back.share, kicker.share, nobody.share) == pytest.approx((0.5, 0.25, 0.25))
    assert nobody.taken is None
    # The team is one back short of a starter; he is there half the time now and
    # never again. After the defense, half the time the back, half the time nothing.
    model = TeamModel(DEEP, DEEP_LEVELS)
    candidates = [Candidate(DEFENSE, 1.0, 1.0), Candidate(BACK_130, 1.0, 0.5, p_after=0.0)]
    advice = advise(model, MINE, candidates, spots=6)
    defense = next(option for option in advice.options if option.player_id == "d1")
    assert defense.next_best == pytest.approx(0.5 * FIRST_BACKUP)
    # A back who lasts from the next turn to the one after, if he is there at the
    # next: when the team found nobody, he was not there, and he does not come back.
    candidates[1] = Candidate(BACK_130, 1.0, 0.5, p_after=0.5)
    advice = advise(model, MINE, candidates, spots=6)
    defense = next(option for option in advice.options if option.player_id == "d1")
    assert defense.next_best == pytest.approx(0.5 * FIRST_BACKUP)
    # A share of finding nobody that is too small to follow is counted as a pick.
    (only,) = _cases([(9.0, 0.99)], [RB], [1.0])
    assert only.taken == 0
    assert only.share == pytest.approx(1.0)


def test_another_of_the_position_is_there_later_only_if_he_was_not_the_one_taken() -> None:
    """Two backup backs: the better one is there half the time at the next turn and
    never after, the other is sure to last. The next turn takes a back either way.
    Half the time it was the other one, and then nobody is left for the turn after:
    he counts there as the second backup only in the half where the better one came."""
    model = TeamModel(DEEP, DEEP_LEVELS)
    candidates = [
        Candidate(DEFENSE, 1.0, 1.0),
        Candidate(BACK_130, 1.0, 0.5, p_after=0.0),
        Candidate(BACK_110, 1.0, 1.0),
    ]
    advice = advise(model, MINE, candidates, spots=6)
    defense = next(option for option in advice.options if option.player_id == "d1")
    next_turn = 0.5 * FIRST_BACKUP + 0.5 * BACKUP * 40.0
    assert defense.next_best == pytest.approx(next_turn + 0.5 * THEN_SECOND)


def test_an_open_spot_is_not_counted_again_when_the_urgent_turn_may_have_filled_it() -> None:
    """The team needs a starting back. After the defense, its next turn takes the top
    back if he is there (one time in ten; he will not be after), else the good kicker,
    who may be gone a turn later; the other starting back is sure to last. Following
    only the likelier case (the kicker) to the turn after counted that back as the
    starter in full, on top of the one time in ten the spot was already filled."""
    model = TeamModel(DEEP, DEEP_LEVELS)
    top, other = asset("rba", RB, 190.0), asset("rbb", RB, 185.0)  # 90 and 85 as starters
    good, plain = asset("k1", K, 120.0), asset("k2", K, 102.0)  # 20 and 2
    candidates = [
        Candidate(DEFENSE, 1.0, 1.0),
        Candidate(top, 1.0, 0.1, p_after=0.0),
        Candidate(other, 1.0, 1.0),
        Candidate(good, 1.0, 1.0, p_after=0.8),
        Candidate(plain, 1.0, 1.0),
    ]
    advice = advise(model, [], candidates, spots=6)
    defense = next(option for option in advice.options if option.player_id == "d1")
    next_turn = 0.1 * 90.0 + 0.9 * 20.0
    behind_the_top = BACKUP * 115.0  # the other back as his backup
    spare_kicker = model.strength([DEFENSE, other, good, plain], 6) - model.strength(
        [DEFENSE, other, good], 6
    )
    # Every case at its best: with the top back, the good kicker and the other back
    # behind him; without, the other back as the starter. Each with a spare kicker.
    at_most = next_turn + 0.1 * (20.0 + behind_the_top) + 0.9 * 85.0 + spare_kicker
    assert defense.next_best is not None
    assert next_turn + 0.9 * 85.0 < defense.next_best <= at_most + 1e-9
    # (Counted twice, it came to the next turn plus the other back in full: 112.3.)
    assert defense.next_best < next_turn + 85.0
    assert advice.options[0].player_id == "rba"


def test_the_look_ahead_holds_every_option_to_the_better_player_of_his_position(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = TeamModel(DEEP, DEEP_LEVELS)
    candidates = [
        Candidate(DEFENSE, 1.0, 1.0),
        Candidate(KICKER_12, 1.0, 1.0),
        Candidate(BACK_130, 1.0, 0.3),
    ]
    plain = advise(model, MINE, candidates, spots=6)
    seen: list[tuple[dict[int, float], dict[int, float]]] = []

    def held(next_best: dict[int, float], team_value: Any, allowed: Any) -> None:
        seen.append((dict(next_best), dict(team_value)))
        assert [candidate.asset.player_id for candidate in allowed] == ["d1", "k9", "rbx"]
        next_best[0] -= 1000.0  # the defense, held far down

    monkeypatch.setattr(picks_module, "_hold_to_the_better", held)
    advice = advise(model, MINE, candidates, spots=6)
    ((next_best, team_value),) = seen
    before = {option.player_id: option for option in plain.options}
    assert next_best[0] == pytest.approx(before["d1"].next_best)
    assert team_value[0] == pytest.approx(before["d1"].team_value)
    assert advice.options[-1].player_id == "d1"
    assert advice.options[-1].next_best == pytest.approx(next_best[0] - 1000.0)
    # Without a look ahead there is nothing to hold.
    seen.clear()
    advise(model, MINE, [Candidate(DEFENSE), Candidate(KICKER_12)], spots=6)
    assert seen == []


def test_a_roster_is_valued_once_whatever_order_it_comes_in() -> None:
    calls: list[int] = []

    class Counting(TeamModel):
        def strength(self, assets: Any, spots: int) -> float:
            calls.append(spots)
            return super().strength(assets, spots)

    strengths = _Strengths(Counting(DEEP, DEEP_LEVELS), 6)
    first = strengths.of([DEFENSE, KICKER_12])
    assert strengths.of([KICKER_12, DEFENSE]) == first
    assert strengths.of([DEFENSE]) != first
    assert calls == [6, 6]
    assert first == TeamModel(DEEP, DEEP_LEVELS).strength([DEFENSE, KICKER_12], 6)


def test_a_player_the_team_may_have_taken_is_not_counted_again() -> None:
    """A back who is there one time in two, and a defense that is sure to last. After
    the kicker the next turn takes the back if he is there, else the defense; the turn
    after has the defense only if the back was there."""
    model = TeamModel(DEEP, DEEP_LEVELS)
    candidates = [
        Candidate(KICKER_12, 1.0, 1.0),
        Candidate(DEFENSE, 1.0, 1.0),
        Candidate(asset("rbz", RB, 190.0), 1.0, 0.5, p_after=0.0),
    ]
    advice = advise(model, [], candidates, spots=6)
    kicker = next(option for option in advice.options if option.player_id == "k9")
    back_starts = 90.0  # over the replacement back
    assert kicker.next_best == pytest.approx(0.5 * back_starts + 0.5 * 15.0 + 0.5 * 15.0)


def test_a_later_turn_counts_the_same_however_far_off() -> None:
    """A defense and a kicker sure to last: after the back, both come later, one of
    them two turns on, and each at the one weight."""
    model = TeamModel(DEEP, DEEP_LEVELS)
    candidates = [
        Candidate(DEFENSE, 1.0, 1.0),
        Candidate(KICKER_12, 1.0, 1.0),
        Candidate(BACK_130, 1.0, 0.0),
    ]
    advice = advise(model, MINE, candidates, spots=6, settings=AdviceSettings(later_weight=0.9))
    assert advice.options[0].player_id == "rbx"
    assert advice.options[0].next_best == pytest.approx(0.9 * (15.0 + 12.0))


def test_the_later_turns_take_the_player_who_will_not_be_there_again() -> None:
    """A kicker who is the one good one and will be gone after the following pick,
    and a backup back and a backup receiver who are sure to last: each adds more
    today than the kicker. Playing the later turns best-first, "the back now" loses
    the kicker (the next turn takes the receiver), so the kicker looks worth taking
    now. The team would not play it so: the back now, the kicker at the following pick
    while he is there, the receiver after that. Sure to be there at the following
    pick, the kicker waits."""
    roster = RosterRequirements.from_slot_list(
        [RosterSlot.RB, RosterSlot.K, RosterSlot.WR, *[RosterSlot.BENCH] * 3]
    )
    levels = ReplacementLevels(
        points={RB: 100.0, K: 100.0, Position.WR: 100.0},
        starters={},
        waiver={RB: 70.0, K: 100.0, Position.WR: 70.0},
    )
    model = TeamModel(roster, levels)
    kicker = asset("k1", K, 105.0)  # 5 over replacement
    mine = [asset("rb1", RB, 200.0), asset("wr1", Position.WR, 200.0)]
    # First backups at two positions: each adds BACKUP x 60, more than the kicker.
    backs = [asset("rb2", RB, 130.0), asset("wr2", Position.WR, 130.0)]
    assert BACKUP * 60.0 > 5.0

    def advice(kicker_stays: float) -> Advice:
        candidates = [
            Candidate(kicker, 1.0, kicker_stays, p_after=0.0),
            *[Candidate(back, 1.0, 1.0, p_after=1.0) for back in backs],
        ]
        return advise(model, mine, candidates, spots=6)

    sure = advice(1.0)
    assert sure.options[0].player_id in {"rb2", "wr2"}
    waits = next(option for option in sure.options if option.player_id == "k1")
    # Either way the team ends with all three.
    assert sure.options[0].score == pytest.approx(5.0 + 2 * BACKUP * 60.0)
    assert waits.score == pytest.approx(sure.options[0].score)
    # A kicker who will probably be gone by then does not wait.
    assert advice(0.3).options[0].player_id == "k1"


def test_the_lesser_of_two_at_a_position_is_not_put_before_the_better_one() -> None:
    """Two defenses that are both sure to last, and a back who may not. Either defense
    first ends with the same players at the same odds, and scores the same: the
    defense left on the board is the fallback of the next turn (the back gone) and the
    pick of the turn after only if it was not. Of equal scores, the one who adds more
    today goes first."""
    model = TeamModel(DEEP, DEEP_LEVELS)
    lesser = asset("d3", DEF, 100.0)  # 10 over replacement
    as_spare = BACKUP * 10.0  # what he adds from the bench behind the better one
    back = Candidate(BACK_130, 1.0, 0.5)

    def both(lesser_stays: float) -> dict[str, Any]:
        candidates = [Candidate(DEFENSE, 1.0, 1.0), Candidate(lesser, 1.0, lesser_stays), back]
        advice = advise(model, MINE, candidates, spots=6)
        return {option.player_id: option for option in advice.options} | {
            "order": [option.player_id for option in advice.options]
        }

    sure = both(1.0)
    after_better = 0.5 * FIRST_BACKUP + 0.5 * as_spare + 0.5 * as_spare
    assert sure["d1"].score == pytest.approx(15.0 + after_better)
    assert sure["d3"].score == pytest.approx(sure["d1"].score)
    assert sure["d3"].next_best == pytest.approx(sure["d1"].score - 10.0)
    assert sure["order"].index("d1") < sure["order"].index("d3")
    # A lesser one who may not last is another matter: taking him first can be right.
    shaky = both(0.9)
    assert shaky["d3"].score > shaky["d1"].score


def test_holding_to_the_better_compares_position_odds_and_what_each_adds_today() -> None:
    def candidate(position: Position | None, stays: float | None) -> Candidate:
        return Candidate(asset("x", position, 100.0), 1.0, stays)

    allowed = [
        candidate(DEF, 1.0),  # 0: the better defense
        candidate(DEF, 1.0),  # 1: a lesser one, as sure to last
        candidate(DEF, 0.4),  # 2: a lesser one who may go
        candidate(K, 1.0),  # 3: another position
        candidate(None, 1.0),  # 4: no position
        candidate(DEF, 1.0),  # 5: a lesser one that scores below the better already
    ]
    team_value = {0: 15.0, 1: 10.0, 2: 9.0, 3: 4.0, 4: 3.0, 5: 8.0}
    next_best = {0: 5.0, 1: 12.0, 2: 14.0, 3: 30.0, 4: 30.0, 5: 6.0}
    _hold_to_the_better(next_best, team_value, allowed)
    assert next_best == {0: 5.0, 1: 10.0, 2: 14.0, 3: 30.0, 4: 30.0, 5: 6.0}
    # Twins hold each other to the lower score, and several better players to the lowest.
    twins = {0: 9.0, 1: 14.0, 5: 20.0}
    _hold_to_the_better(twins, {0: 10.0, 1: 10.0, 5: 8.0}, allowed)
    assert twins == {0: 9.0, 1: 9.0, 5: 11.0}


def test_the_look_ahead_stops_at_the_teams_last_pick_and_at_its_budget() -> None:
    model = TeamModel(DEEP, DEEP_LEVELS)
    candidates = [
        Candidate(DEFENSE, 1.0, 1.0),
        Candidate(KICKER_12, 1.0, 1.0),
        Candidate(BACK_130, 1.0, 1.0),
        Candidate(BACK_110, 1.0, 1.0),
    ]
    # Three picks left: two turns after this one, whatever was asked for.
    three = advise(model, MINE, candidates, spots=4)
    assert three.options[0].player_id == "d1"
    assert three.options[0].next_best == pytest.approx(12.0 + FIRST_BACKUP)
    two = advise(model, MINE, candidates, spots=4, settings=AdviceSettings(ahead=2))
    assert by_id(two) == by_id(three)
    # A wide look ahead is cut to the turns its budget pays for (one at least).
    wide = AdviceSettings(consider=200, look_at=200)
    assert MAX_LOOK_AHEAD_WORK // (wide.consider * wide.look_at) == 1
    costly = advise(model, MINE, candidates, spots=6, settings=wide)
    assert by_id(costly) == by_id(
        advise(model, MINE, candidates, spots=6, settings=AdviceSettings(ahead=1))
    )


def test_a_position_limit_holds_through_the_turns_ahead() -> None:
    model = TeamModel(DEEP, DEEP_LEVELS)
    candidates = [
        Candidate(DEFENSE, 1.0, 1.0),
        Candidate(BACK_130, 1.0, 1.0),
        Candidate(BACK_110, 1.0, 1.0),
    ]
    free = advise(model, MINE, candidates, spots=6)
    limited = advise(model, MINE, candidates, spots=6, room={RB: 1})
    first_free = next(o for o in free.options if o.player_id == "d1")
    first_limited = next(o for o in limited.options if o.player_id == "d1")
    assert first_free.next_best == pytest.approx(FIRST_BACKUP + THEN_SECOND)
    assert first_limited.next_best == pytest.approx(FIRST_BACKUP)  # one more back, no two
    roomy = advise(model, MINE, candidates, spots=6, room={RB: 2})
    first_roomy = next(o for o in roomy.options if o.player_id == "d1")
    assert first_roomy.next_best == pytest.approx(FIRST_BACKUP + THEN_SECOND)


# ---------------------------------------------------------------------- settings


def test_only_the_best_few_get_the_look_ahead_and_the_rest_are_listed_after(
    model: TeamModel,
) -> None:
    candidates = [Candidate(KICKER, 1.0, 0.95), Candidate(BACK, 1.0, 0.2)]
    advice = advise(model, MINE, candidates, spots=3, settings=AdviceSettings(consider=1))
    first, second = advice.options
    # The kicker adds most today, so he is the one looked ahead for.
    assert (first.player_id, second.player_id) == ("k1", "rb2")
    assert first.behind_best == 0.0
    assert (second.next_best, second.behind_best) == (None, None)
    assert second.score == pytest.approx(AS_BACKUP)
    narrow = advise(model, MINE, candidates, spots=3, settings=AdviceSettings(look_at=1))
    # Each look ahead weighs one other player; here there is only one other anyway.
    assert by_id(narrow) == by_id(advise(model, MINE, candidates, spots=3))
    short = advise(model, MINE, candidates, spots=3, settings=AdviceSettings(show=1))
    assert [option.player_id for option in short.options] == ["rb2"]
    assert short.candidates == 2


@pytest.mark.parametrize(
    "settings",
    [
        {"consider": 0},
        {"look_at": 0},
        {"show": 0},
        {"consider": 201},
        {"look_at": 500},
        {"ahead": 0},
        {"ahead": MAX_AHEAD + 1},
        {"later_weight": 1.01},
        {"later_weight": -0.1},
        {"later_weight": math.nan},
        {"too_close": -0.5},
        {"too_close": MAX_TOO_CLOSE + 1},
        {"too_close": math.nan},
    ],
)
def test_advice_settings_are_checked(settings: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="must be"):
        AdviceSettings(**settings)


# -------------------------------------------------------------------- near ties


def test_scores_too_close_to_tell_apart_go_to_the_player_of_surer_use() -> None:
    """A lineup with a flex, and a team that starts two backs and a kicker. Of two
    bench options a fraction of a point apart, the one whose position's bench would
    be less crowded for its starters goes first, and a first backup is never the
    more crowded one; a player who would start goes before both when the pick is
    needed for his slot."""
    lineup = RosterRequirements.from_slot_list(
        [RosterSlot.RB, RosterSlot.FLEX, RosterSlot.K, *[RosterSlot.BENCH] * 4]
    )
    flexed = TeamModel(lineup, LEVELS)
    mine = [*MINE, asset("rb0", RB, 140.0), asset("k0", K, 140.0)]
    cover = 1 - math.exp(-0.15)  # the kicker's one slot
    both = 1 - math.exp(-0.2)  # the back's own slot and his third of the flex
    back = Candidate(asset("rb2", RB, 73.0))  # 3 over the waiver level
    kicker = Candidate(asset("k1", K, 118.0 + (both * 3.0 + 0.05) / cover))
    by_score = advise(flexed, mine, [back, kicker], spots=7)
    assert [option.player_id for option in by_score.options] == ["k1", "rb2"]
    scores = [option.score for option in by_score.options]
    assert scores == pytest.approx([both * 3.0 + 0.05, both * 3.0])
    near = AdviceSettings(too_close=1.0)
    # Each would be the first spare at his position, so neither bench is crowded:
    # they stay as they are, the one who adds more today first.
    settled = advise(flexed, mine, [back, kicker], spots=7, settings=near)
    assert [option.player_id for option in settled.options] == ["k1", "rb2"]
    assert [option.score for option in settled.options] == scores
    # A margin they are not within leaves them by score.
    edge = advise(flexed, mine, [back, kicker], spots=7, settings=AdviceSettings(too_close=0.02))
    assert [option.player_id for option in edge.options] == ["k1", "rb2"]
    # With two spare backs already, a third is 3 for the one back slot (the flex is
    # nobody's own: any position's spare covers it). Now a first spare kicker who adds
    # nothing over the waiver level goes before a back who adds a shade more.
    crowded = [*mine, asset("rb5", RB, 100.0), asset("rb6", RB, 95.0)]
    level = Candidate(asset("k5", K, 118.0))
    assert [o.player_id for o in advise(flexed, crowded, [back, level], spots=7).options] == [
        "rb2",
        "k5",
    ]
    turned = advise(flexed, crowded, [back, level], spots=7, settings=near)
    assert [option.player_id for option in turned.options] == ["k5", "rb2"]
    assert [option.score for option in turned.options] == [0.0, pytest.approx(0.0, abs=0.5)]
    # A second spare back and a second spare kicker (2 for 1 slot each) are as
    # crowded as each other: the one who adds more today goes first.
    even = [*mine, asset("rb5", RB, 100.0), asset("k4", K, 119.0)]
    level_pair = advise(flexed, even, [back, level], spots=8, settings=near)
    assert [option.player_id for option in level_pair.options] == ["rb2", "k5"]
    # Unless the wire always has a kicker: then no bench kicker is ever the less
    # crowded choice.
    streamed = ReplacementLevels(
        points=LEVELS.points, starters={}, waiver=LEVELS.waiver, wire_access={K: 1.0}
    )
    wired = advise(TeamModel(lineup, streamed), crowded, [back, level], spots=7, settings=near)
    assert [option.player_id for option in wired.options] == ["rb2", "k5"]
    # A player who would start keeps his place by score while the team has picks to
    # spare: here three picks for one open slot.
    open_team = [*MINE, asset("rb0", RB, 140.0)]
    better = Candidate(asset("rb3", RB, 90.0))  # 20 over the waiver level
    starter = Candidate(asset("k2", K, 123.0))  # 3 over replacement; the back adds 3.6
    spare = advise(flexed, open_team, [better, starter], spots=5, settings=near)
    assert [(o.player_id, o.role) for o in spare.options] == [
        ("rb3", Role.BENCH),
        ("k2", Role.STARTER),
    ]
    # With its last pick and the kicker slot open, the back costs the slot its pick
    # (2 points: the wire's kicker for a pick's). He still adds 0.6 more than a kicker
    # 1 point over replacement, and the kicker goes first: no slot is left empty for
    # a fraction of a point.
    last = Candidate(asset("k3", K, 121.0))
    by_score = advise(flexed, open_team, [better, last], spots=3)
    assert [option.player_id for option in by_score.options] == ["rb3", "k3"]
    assert by_score.options[0].score == pytest.approx(both * 20.0 - 2.0)
    filled = advise(flexed, open_team, [better, last], spots=3, settings=near)
    assert [option.player_id for option in filled.options] == ["k3", "rb3"]


def test_ties_are_settled_place_by_place_and_never_across_the_look_ahead() -> None:
    def one_group(standing: dict[int, float]) -> Callable[[int], tuple[int, tuple[float, ...]]]:
        return lambda n: (0, (standing[n],))

    use = one_group({0: 1, 1: 2, 2: 3})
    scored = [(5.0, 0), (4.9, 1), (4.5, 2)]
    # The best place goes to the one that stands highest, of those close to the best
    # score; the next place likewise, of those left.
    assert _with_ties_settled(scored, 1.0, looked=lambda n: True, of_use=use) == [
        (4.5, 2),
        (4.9, 1),
        (5.0, 0),
    ]
    # Standing as high: the higher score.
    level = one_group({0: 1, 1: 1, 2: 1})
    assert _with_ties_settled(scored, 1.0, looked=lambda n: True, of_use=level) == scored
    # A score the margin or more below the best left is not in it.
    assert _with_ties_settled(scored, 0.5, looked=lambda n: True, of_use=use) == [
        (4.9, 1),
        (5.0, 0),
        (4.5, 2),
    ]
    # An option without a look ahead never passes one with it.
    assert _with_ties_settled(scored, 1.0, looked=lambda n: n == 0, of_use=use) == [
        (5.0, 0),
        (4.5, 2),
        (4.9, 1),
    ]
    assert _with_ties_settled([], 1.0, looked=lambda n: True, of_use=use) == []
    # Near ties are settled within a group: one of another group is passed over.
    groups = {0: (0, (1.0,)), 1: (1, (9.0,)), 2: (0, (3.0,))}
    assert _with_ties_settled(scored, 1.0, looked=lambda n: True, of_use=groups.__getitem__) == [
        (4.5, 2),
        (5.0, 0),
        (4.9, 1),
    ]
    apart = {0: (1, (1.0,)), 1: (0, (2.0,)), 2: (0, (3.0,))}
    assert _with_ties_settled(scored, 1.0, looked=lambda n: True, of_use=apart.__getitem__) == [
        (5.0, 0),
        (4.5, 2),
        (4.9, 1),
    ]


def test_of_starters_too_close_to_tell_apart_the_one_who_adds_more_today_goes_first(
    model: TeamModel,
) -> None:
    """Two kickers for the open slot. The worse one now and the better one with the
    next pick (he is sure to last) scores a shade more than the better one now: not a
    reason to end with two kickers."""
    good = Candidate(asset("k1", K, 130.0), 1.0, 1.0)
    fair = Candidate(asset("k2", K, 129.0), 1.0, 0.5)
    spare = BACKUP * 11.0  # the fair kicker on the bench: 11 over the waiver level
    by_score = advise(model, MINE, [good, fair], spots=3)
    assert [option.player_id for option in by_score.options] == ["k2", "k1"]
    assert by_id(by_score) == pytest.approx({"k2": 9.0 + 1.0 + spare, "k1": 10.0 + 0.5 * spare})
    settled = advise(model, MINE, [good, fair], spots=3, settings=AdviceSettings(too_close=1.0))
    assert [option.player_id for option in settled.options] == ["k1", "k2"]
    # A full point or more is a difference.
    sure = [good, Candidate(asset("k2", K, 129.0), 1.0, 0.0)]
    wide = advise(model, MINE, sure, spots=3, settings=AdviceSettings(too_close=1.0))
    assert [option.player_id for option in wide.options] == ["k2", "k1"]


# ------------------------------------------------------- what advise refuses


def test_a_team_or_a_list_that_cannot_be_right_is_refused(model: TeamModel) -> None:
    spare = Candidate(asset("rb5", RB, 90.0))
    with pytest.raises(ValueError, match="more players than its roster holds"):
        advise(model, [*MINE, KICKER, BACK], [spare], spots=2)
    with pytest.raises(ValueError, match="on the team twice"):
        advise(model, [*MINE, *MINE], [spare], spots=3)
    with pytest.raises(ValueError, match="rb1 is listed twice or is already on the team"):
        advise(model, MINE, [Candidate(MINE[0])], spots=3)
    with pytest.raises(ValueError, match="rb5 is listed twice or is already on the team"):
        advise(model, MINE, [spare, Candidate(KICKER), spare], spots=3)
    with pytest.raises(ValueError, match="room must be >= 0"):
        advise(model, MINE, [spare], spots=3, room={RB: -1})
    with pytest.raises(ValueError, match="later_weight must be"):
        AdviceSettings(later_weight=1.5)
    assert AdviceSettings(later_weight=1.0).later_weight == 1.0
    assert AdviceSettings(later_weight=0.0).later_weight == 0.0


def test_the_advice_counts_the_candidates_it_was_given(model: TeamModel) -> None:
    advice = advise(model, MINE, [Candidate(KICKER), Candidate(BACK)], spots=3)
    assert advice.candidates == 2
    assert Advice(options=(), looked_ahead=False).candidates == 0


def test_ties_and_players_who_add_nothing_in_who_is_taken(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A player who adds nothing is passed over even when he is the most urgent, and
    # those after him are still there to take.
    assert _taken([(0.0, 1.0), (5.0, 1.0)], [2.0, 1.0]) == (5.0, 1, [0.0, 1.0])
    # Two who carry the same share of the turn: the one taken first stands for it.
    pairs = [(10.0, 0.5), (10.0, 1.0)]
    expected, likeliest, chosen = _taken(pairs)
    assert (expected, likeliest, chosen) == (10.0, 0, [1.0, 0.5])
    (backs,) = _cases(pairs, [RB, RB], chosen)
    assert (backs.taken, backs.share) == (0, 1.0)
    assert backs.others == {1: 0.5}
    # Finding nobody is followed from exactly the smallest share that counts.
    monkeypatch.setattr(picks_module, "MIN_CASE", 0.25)
    only, nobody = _cases([(5.0, 0.75)], [K], [1.0])
    assert (only.share, nobody.taken, nobody.share) == (0.75, None, 0.25)


def test_holding_to_the_better_looks_at_the_odds_two_turns_on() -> None:
    """The better one is likelier to go by the next turn but, if he lasts, stays; the
    lesser one mostly lasts one turn and then goes. Two turns on the lesser is the
    one less likely to be there, so he may still score higher."""
    better = Candidate(asset("d1", DEF, 100.0), 1.0, 0.5, p_after=0.5)
    lesser = Candidate(asset("d2", DEF, 100.0), 1.0, 0.9, p_after=0.45)
    assert (better.lasts(2), lesser.lasts(2)) == pytest.approx((0.5, 0.45))
    assert better.lasts(3) < lesser.lasts(3)
    next_best = {0: 5.0, 1: 12.0}
    _hold_to_the_better(next_best, {0: 15.0, 1: 10.0}, [better, lesser])
    assert next_best == {0: 5.0, 1: 12.0}


def test_crowding_counts_the_bench_players_per_starter_in_the_positions_own_slot() -> None:
    lineup = RosterRequirements.from_slot_list(
        [RosterSlot.RB, RosterSlot.FLEX, RosterSlot.K, *[RosterSlot.BENCH] * 4]
    )
    flexed = TeamModel(lineup, LEVELS)
    near = AdviceSettings(too_close=1.0)
    both = 1 - math.exp(-0.2)  # a spare back's own slot and his third of the flex
    back = Candidate(asset("rb2", RB, 73.0))  # 3 over the waiver level
    # A first spare back against a second spare kicker who scores a shade more: the
    # back's bench is empty, the kicker's has one for its one starter.
    second = 1 - math.exp(-0.15) * 1.15  # the chance a second spare kicker is needed
    mine = [*MINE, asset("rb0", RB, 140.0), asset("k0", K, 200.0), asset("k4", K, 190.0)]
    kicker = Candidate(asset("k1", K, 118.0 + (both * 3.0 + 0.05) / second))
    by_score = advise(flexed, mine, [back, kicker], spots=7)
    assert [option.player_id for option in by_score.options] == ["k1", "rb2"]
    assert by_score.options[0].score == pytest.approx(both * 3.0 + 0.05)
    assert [option.depth for option in by_score.options] == [2, 1]
    settled = advise(flexed, mine, [back, kicker], spots=7, settings=near)
    assert [option.player_id for option in settled.options] == ["rb2", "k1"]
    # A third spare back (3 for the one back slot: the back in the flex is not in a
    # slot of his own) against a second spare kicker (2 for 1): the kicker's bench is
    # the less crowded.
    deep = [
        *MINE,
        asset("rb0", RB, 140.0),
        asset("k0", K, 140.0),
        asset("rb5", RB, 100.0),
        asset("rb6", RB, 95.0),
        asset("k4", K, 119.0),
    ]
    level = Candidate(asset("k5", K, 118.0))
    assert [o.player_id for o in advise(flexed, deep, [back, level], spots=9).options] == [
        "rb2",
        "k5",
    ]
    turned = advise(flexed, deep, [back, level], spots=9, settings=near)
    assert [option.player_id for option in turned.options] == ["k5", "rb2"]
    # A first spare is never the more crowded one, however little the wire leaves his
    # position worth: a first spare kicker the wire replaces half the time goes before
    # a second spare back who adds a shade more.
    half = ReplacementLevels(
        points=LEVELS.points, starters={}, waiver=LEVELS.waiver, wire_access={K: 0.5}
    )
    one_spare = [*MINE, asset("rb0", RB, 140.0), asset("k0", K, 140.0), asset("rb5", RB, 100.0)]
    halved = TeamModel(lineup, half)
    assert [o.player_id for o in advise(halved, one_spare, [back, level], spots=7).options] == [
        "rb2",
        "k5",
    ]
    first_spare = advise(halved, one_spare, [back, level], spots=7, settings=near)
    assert [option.player_id for option in first_spare.options] == ["k5", "rb2"]
    # A receiver has no slot of his own in this lineup (only the flex takes him), so
    # his bench is as crowded as can be: a second spare kicker goes before him.
    wide = ReplacementLevels(
        points={**LEVELS.points, Position.WR: 90.0},
        starters={},
        waiver={**LEVELS.waiver, Position.WR: 60.0},
    )
    shared = 1 - math.exp(-0.05)  # a third of the flex
    receiver = Candidate(asset("wr1", Position.WR, 63.0))
    spare_kicker = Candidate(asset("k1", K, 118.0 + (shared * 3.0 - 0.05) / second))
    with_flex = TeamModel(lineup, wide)
    by_score = advise(with_flex, mine, [receiver, spare_kicker], spots=7)
    assert [option.player_id for option in by_score.options] == ["wr1", "k1"]
    assert by_score.options[0].score == pytest.approx(shared * 3.0)
    settled = advise(with_flex, mine, [receiver, spare_kicker], spots=7, settings=near)
    assert [option.player_id for option in settled.options] == ["k1", "wr1"]


def test_an_urgent_turn_goes_by_what_each_position_offers_one_turn_later() -> None:
    """After a back now: a kicker (12) there half the time at the next turn and, if so,
    still there at the one after; a defense (15) sure to be there next and there half
    the time after that. Waiting a turn costs the kicker 6 and the defense 7.5, so an
    urgent turn takes the defense, and the turn after finds the kicker half the time."""
    model = TeamModel(DEEP, DEEP_LEVELS)
    allowed = [
        Candidate(BACK_130, 1.0, 1.0),
        Candidate(KICKER_12, 1.0, 0.5, p_after=0.5),
        Candidate(DEFENSE, 1.0, 1.0, p_after=0.5),
    ]
    assert [allowed[1].lasts(n) for n in (1, 2, 3)] == [0.5, 0.5, 0.25]
    assert [allowed[2].lasts(n) for n in (1, 2, 3)] == [1.0, 0.5, 0.5]

    def ahead(candidates: list[Candidate], turns: int, urgent_turns: int) -> float:
        return _picks_ahead(
            _Strengths(model, 6), MINE, candidates, 0, [0, 1, 2], {}, turns, 1.0,
            urgent_turns=urgent_turns,
        )  # fmt: skip

    assert ahead(allowed, 2, 1) == pytest.approx(15.0 + 0.5 * 12.0)
    assert ahead(allowed, 2, 0) == pytest.approx(15.0 + 0.5 * 12.0)  # best first: the same
    # A kicker who will be gone for good after the next turn is the urgent one: if he
    # is there he is taken, and the defense waits for the turn after.
    last_call = [allowed[0], Candidate(KICKER_12, 1.0, 0.5, p_after=0.0), allowed[2]]
    assert ahead(last_call, 2, 1) == pytest.approx(0.5 * (12.0 + 0.5 * 15.0) + 0.5 * 15.0)
    # The last turn played out is never urgent: nothing can wait, so the best there
    # is taken.
    assert ahead(last_call, 1, 1) == pytest.approx(15.0)
