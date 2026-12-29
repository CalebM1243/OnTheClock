"""Draft vs reality on tiny synthetic leagues whose answers are known by hand."""

from __future__ import annotations

from dataclasses import replace

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.transactions import draft as draft_module
from ontheclock.transactions.draft import (
    MAX_PICKS,
    DraftPick,
    _letter,
    grade_draft,
    slot_curve,
)
from ontheclock.transactions.grade import SeasonData

SEATS = (RosterSlot.RB, RosterSlot.RB)
POINTS = {"star": 20.0, "other": 8.0, "bad1": 6.0, "bad2": 5.0, "cold": 0.0}
NAMES = {p: p.title() for p in POINTS}


def _data(weeks: int = 2, repl: float = 4.0) -> SeasonData:
    everyone = frozenset(POINTS)
    return SeasonData(
        SEATS,
        {p: Position.RB for p in POINTS},
        {w: {1: everyone, 2: everyone} for w in range(1, weeks + 1)},
        {w: dict(POINTS) for w in range(1, weeks + 1)},
        {w: {Position.RB: repl} for w in range(1, weeks + 1)},
    )


def _picks() -> list[DraftPick]:
    return [
        DraftPick(1, 1, 1, "star"),
        DraftPick(2, 1, 2, "other"),
        DraftPick(3, 2, 2, "bad1"),
        DraftPick(4, 2, 1, "bad2"),
    ]


def test_a_pick_is_worth_what_the_class_loses_without_him() -> None:
    card = grade_draft(_data(), _picks(), NAMES)
    assert card is not None
    value = {g.name: g.value for g in card.picks}
    # Team 1 starts star 20 + bad2 5 = 25 a week. Without the star: 5 + replacement 4.
    assert value["Star"] == 32.0  # (25 - 9) x 2 weeks
    assert value["Bad2"] == 2.0  # (25 - (20 + 4)) x 2
    # Team 2 starts other 8 + bad1 6 = 14. Without other: 6 + 4. Without bad1: 8 + 4.
    assert value["Other"] == 8.0
    assert value["Bad1"] == 4.0
    assert card.weeks_graded == 2
    assert card.kind == "snake"


def test_a_team_totals_and_ranks() -> None:
    card = grade_draft(_data(), _picks(), NAMES)
    assert card is not None
    by_team = {t.team: t for t in card.team_drafts}
    assert by_team[1].value == 34.0  # (25 - 8) x 2 over a replacement lineup
    assert by_team[2].value == 12.0  # (14 - 8) x 2
    assert [t.team for t in card.team_drafts] == [1, 2]
    assert (by_team[1].rank, by_team[2].rank) == (1, 2)
    assert by_team[1].over > 0 > by_team[2].over
    assert by_team[1].best is not None
    assert by_team[1].best.name == "Star"
    assert by_team[2].worst is not None


def test_a_bench_player_who_never_starts_is_worth_nothing() -> None:
    picks = [
        DraftPick(1, 1, 1, "star"),
        DraftPick(2, 1, 1, "other"),
        DraftPick(3, 2, 1, "bad1"),  # third RB on a 2-RB team: never starts
        DraftPick(4, 2, 2, "bad2"),
    ]
    card = grade_draft(_data(), picks, NAMES)
    assert card is not None
    value = {g.name: g.value for g in card.picks}
    assert value["Bad1"] == 0.0


def test_a_missed_week_is_worth_the_replacement_gap_only() -> None:
    data = _data()
    points = {w: dict(p) for w, p in data.points.items()}
    points[2]["star"] = 0.0  # injured in week 2: the class lineup is other + bad2... no star
    hurt = SeasonData(data.seats, data.positions, data.rosters, points, data.replacement)
    card = grade_draft(hurt, _picks(), NAMES)
    assert card is not None
    star = next(g for g in card.picks if g.name == "Star")
    # Week 1: 25 - 9 = 16. Week 2: lineup 5 + 4 = 9 either way (star scored 0, replaced).
    assert star.value == 16.0


def test_keepers_stay_out_of_the_curve_and_the_totals() -> None:
    picks = _picks()
    picks[0] = DraftPick(1, 1, 1, "star", keeper=True)
    card = grade_draft(_data(), picks, NAMES)
    assert card is not None
    assert all(g.name != "Star" for g in card.steals + card.busts)
    assert all(r.best.name != "Star" for r in card.round_bests)
    star = card.picks[0]
    assert star.keeper
    assert star.value == 32.0
    team1 = next(t for t in card.team_drafts if t.team == 1)
    assert team1.over == pytest.approx(card.picks[3].over, abs=0.11)  # only Bad2 counts


def test_an_auction_ranks_slots_by_price() -> None:
    picks = [
        DraftPick(1, 1, 2, "bad1", amount=3),
        DraftPick(2, 1, 1, "star", amount=60),
        DraftPick(3, 2, 2, "other", amount=12),
        DraftPick(4, 2, 1, "bad2", amount=12),
    ]
    card = grade_draft(_data(), picks, NAMES, auction=True)
    assert card is not None
    assert card.kind == "auction"
    slots = {g.name: g.slot for g in card.picks}
    assert slots == {"Star": 1, "Other": 2, "Bad2": 3, "Bad1": 4}  # ties by nomination order
    assert [g.round for g in card.picks if g.name in {"Star", "Other"}] == [1, 1]
    assert {g.name: g.amount for g in card.picks}["Star"] == 60


def test_nothing_to_grade_gives_none() -> None:
    assert grade_draft(_data(), [], NAMES) is None
    empty = SeasonData(SEATS, {}, {}, {}, {})
    assert grade_draft(empty, _picks(), NAMES) is None


def test_a_player_nobody_scored_with_is_unknown_and_zero() -> None:
    picks = [DraftPick(1, 1, 1, "ghost"), DraftPick(2, 1, 2, "star")]
    card = grade_draft(_data(), picks, NAMES)
    assert card is not None
    ghost = card.picks[0]
    assert (ghost.name, ghost.position, ghost.value) == ("Unknown player", None, 0.0)


def test_a_repeated_pick_number_counts_once() -> None:
    picks = [*_picks(), DraftPick(4, 2, 2, "cold")]
    card = grade_draft(_data(), picks, NAMES)
    assert card is not None
    assert len(card.picks) == 4


def test_the_curve_follows_a_straight_line_and_never_dips_below_zero() -> None:
    line = [(s, 40.0 - 2 * s) for s in range(1, 21)]
    curve = dict(slot_curve(line, 4, 20))
    assert curve[1] == pytest.approx(38.0)  # the edge isn't pulled down by one-sided data
    assert curve[10] == pytest.approx(20.0)
    steep = dict(slot_curve([(s, max(0.0, 10 - 5 * s)) for s in range(1, 9)], 2, 12))
    assert min(steep.values()) >= 0.0
    assert dict(slot_curve([], 4, 3)) == {1: 0.0, 2: 0.0, 3: 0.0}


@pytest.mark.parametrize(
    ("z", "letter"),
    [(2.0, "A+"), (1.0, "A"), (0.7, "A-"), (0.3, "B+"), (0.0, "B"), (-0.3, "B-"),
     (-0.6, "C+"), (-1.0, "C"), (-1.5, "D"), (-1.6, "F")],
)  # fmt: skip
def test_letters_follow_the_spread(z: float, letter: str) -> None:
    assert _letter(z) == letter


def test_equal_drafts_all_get_a_b() -> None:
    picks = [DraftPick(1, 1, 1, "other"), DraftPick(2, 1, 2, "other2")]
    data = _data()
    data = SeasonData(
        data.seats,
        {**data.positions, "other2": Position.RB},
        data.rosters,
        {w: {**p, "other2": 8.0} for w, p in data.points.items()},
        data.replacement,
    )
    card = grade_draft(data, picks, NAMES)
    assert card is not None
    assert {t.grade for t in card.team_drafts} == {"B"}


# ---------------------------------------------------------------- set values
# Every team starts as many RBs as it drafted and replacement is 0, so a pick's value is
# exactly its points (one week): the rules after the values can be checked by hand.


def _board(
    values: list[float], teams: int, amounts: list[int | None] | None = None
) -> tuple[SeasonData, list[DraftPick]]:
    rounds = -(-len(values) // teams)
    picks = [
        DraftPick(
            n,
            (n - 1) // teams + 1,
            (n - 1) % teams + 1,
            f"x{n}",
            None if amounts is None else amounts[n - 1],
        )
        for n in range(1, len(values) + 1)
    ]
    players = {f"x{n}": v for n, v in enumerate(values, start=1)}
    data = SeasonData(
        (RosterSlot.RB,) * rounds,
        {p: Position.RB for p in players},
        {1: {t: frozenset(p.player for p in picks if p.team == t) for t in range(1, teams + 1)}},
        {1: players},
        {1: {Position.RB: 0.0}},
    )
    return data, picks


def _reference_curve(points: list[tuple[int, float]], bandwidth: int, slot: int) -> float:
    """The documented curve, written out separately: tricube weights over 2 x bandwidth,
    weighted least-squares line, read at the slot."""
    ws = [((1 - (abs(s - slot) / (2 * bandwidth)) ** 3) ** 3, s, v) for s, v in points]
    ws = [w for w in ws if w[0] > 0]
    total = sum(w for w, _, _ in ws)
    ms = sum(w * s for w, s, _ in ws) / total
    mv = sum(w * v for w, _, v in ws) / total
    slope = sum(w * (s - ms) * (v - mv) for w, s, v in ws) / sum(
        w * (s - ms) ** 2 for w, s, _ in ws
    )
    return mv + slope * (slot - ms)


def test_value_is_the_points_on_the_set_board() -> None:
    data, picks = _board([30.04, 10.06, 5.0], teams=3)
    card = grade_draft(data, picks, {})
    assert card is not None
    assert [g.value for g in card.picks] == [30.0, 10.1, 5.0]  # rounded to 0.1


def test_the_curve_matches_its_definition_in_the_middle_and_at_the_edges() -> None:
    values = [50.0, 20.0, 35.0, 5.0, 30.0, 2.0, 12.0, 0.0, 9.0, 1.0, 4.0, 3.0]
    data, picks = _board(values, teams=2)  # 2 teams: the bandwidth is the floor of 4
    card = grade_draft(data, picks, {})
    assert card is not None
    points = list(enumerate(values, start=1))
    curve = dict(card.curve)
    for slot in (1, 5, 8, 12):
        assert curve[slot] == pytest.approx(max(0.0, _reference_curve(points, 4, slot)))
    six = next(g for g in card.picks if g.pick_no == 6)
    assert six.expected == round(curve[6], 1)
    assert six.over == pytest.approx(six.value - six.expected)


def test_the_bandwidth_grows_with_the_league() -> None:
    values = [float(v) for v in (60, 10, 45, 30, 5, 40, 20, 25, 2, 15, 8, 12, 0, 6)]
    data, picks = _board(values, teams=7)
    card = grade_draft(data, picks, {})
    assert card is not None
    points = list(enumerate(values, start=1))
    assert dict(card.curve)[3] == pytest.approx(_reference_curve(points, 7, 3))


def test_one_pick_is_its_own_expectation() -> None:
    data, picks = _board([12.0], teams=1)
    card = grade_draft(data, picks, {})
    assert card is not None
    assert card.picks[0].expected == 12.0  # one point: no line, its value


def test_a_slot_far_from_every_counted_pick_expects_nothing() -> None:
    data, picks = _board([20.0, 10.0] + [5.0] * 30, teams=2)
    kept = [p if p.pick_no <= 2 else DraftPick(p.pick_no, p.round, p.team, p.player, keeper=True)
            for p in picks]  # fmt: skip
    card = grade_draft(data, kept, {})
    assert card is not None
    assert dict(card.curve)[32] == 0.0  # 30 slots from the two counted picks


def test_a_board_on_a_straight_line_has_no_steals_and_no_busts() -> None:
    data, picks = _board([40.0 - 2 * n for n in range(12)], teams=3)
    card = grade_draft(data, picks, {})
    assert card is not None
    assert {g.over for g in card.picks} == {0.0}
    assert card.steals == ()
    assert card.busts == ()


def test_steals_and_busts_list_eight_each_biggest_first() -> None:
    values = [40.0 - 2 * n + (9 if n % 2 else -9) for n in range(20)]
    data, picks = _board(values, teams=4)
    card = grade_draft(data, picks, {})
    assert card is not None
    assert len(card.steals) == 8
    assert len(card.busts) == 8
    assert all(g.over > 0 for g in card.steals)
    assert all(g.over < 0 for g in card.busts)
    assert [g.over for g in card.steals] == sorted((g.over for g in card.steals), reverse=True)
    assert [g.over for g in card.busts] == sorted(g.over for g in card.busts)


def test_a_round_tie_goes_to_the_earlier_pick() -> None:
    data, picks = _board([10.0, 10.0, 10.0, 10.0], teams=2)
    card = grade_draft(data, picks, {})
    assert card is not None
    assert [(r.round, r.best.pick_no) for r in card.round_bests] == [(1, 1), (2, 3)]


def test_best_and_worst_pick_and_team_order() -> None:
    # Team 1 drafts picks 1, 3; team 2 picks 2, 4. Equal totals: team 1 ranks first.
    data, picks = _board([10.0, 10.0, 10.0, 10.0], teams=2)
    card = grade_draft(data, picks, {})
    assert card is not None
    assert [(t.team, t.rank) for t in card.team_drafts] == [(1, 1), (2, 2)]
    one = card.team_drafts[0]
    assert one.best is not None
    assert one.worst is not None
    assert (one.best.pick_no, one.worst.pick_no) == (1, 1)  # all even: the earlier pick
    data, picks = _board([10.0, 0.0, 30.0, 0.0, 0.0, 0.0], teams=2)
    card = grade_draft(data, picks, {})
    assert card is not None
    one = next(t for t in card.team_drafts if t.team == 1)
    assert one.best is not None
    assert one.worst is not None
    assert (one.best.pick_no, one.worst.pick_no) == (3, 5)


def test_small_differences_still_spread_the_grades() -> None:
    data, picks = _board([10.0, 9.6, 10.0, 9.6], teams=2)
    card = grade_draft(data, picks, {})
    assert card is not None
    assert [t.grade for t in card.team_drafts] == ["A", "C"]  # two teams: always 1 SD apart
    assert card.team_drafts[0].over == round(card.team_drafts[0].over, 1)


def test_an_auction_ranks_unpriced_picks_last_and_tiers_by_teams() -> None:
    data, picks = _board([5.0, 5.0, 5.0], teams=1, amounts=[None, 1, 3])
    card = grade_draft(data, picks, {}, auction=True)
    assert card is not None
    assert [(g.pick_no, g.slot, g.round) for g in card.picks] == [(1, 3, 3), (2, 2, 2), (3, 1, 1)]
    data, picks = _board([5.0] * 4, teams=2, amounts=[2, 2, 9, 1])
    card = grade_draft(data, picks, {}, auction=True)
    assert card is not None
    assert [(g.slot, g.round) for g in card.picks] == [(2, 1), (3, 2), (1, 1), (4, 2)]


def test_at_most_600_picks_are_graded() -> None:
    data, picks = _board([1.0] * 601, teams=12)
    card = grade_draft(data, picks, {})
    assert card is not None
    assert len(card.picks) == 600


def test_the_curve_covers_each_slot_once() -> None:
    data, picks = _board([9.0, 8.0, 7.0], teams=3)
    card = grade_draft(data, picks, {})
    assert card is not None
    assert [s for s, _ in card.curve] == [1, 2, 3]


def test_a_steal_by_under_a_point_is_still_a_steal() -> None:
    data, picks = _board([10.0, 10.0, 10.5, 10.0], teams=4)
    card = grade_draft(data, picks, {})
    assert card is not None
    assert [g.pick_no for g in card.steals][:1] == [3]
    assert 0 < card.steals[0].over < 1


def test_team_value_is_rounded_and_ties_go_to_the_lower_team_number() -> None:
    data, picks = _board([0.0] * 5, teams=2)  # team 1 has 3 picks, team 2 has 2
    card = grade_draft(data, picks, {})
    assert card is not None
    assert [t.team for t in card.team_drafts] == [1, 2]
    data, picks = _board([30.04, 10.0], teams=2)
    card = grade_draft(data, picks, {})
    assert card is not None
    assert {t.team: t.value for t in card.team_drafts} == {1: 30.0, 2: 10.0}


def test_picks_without_a_team_are_left_out() -> None:
    from ontheclock.inseason.seasons import DraftPickRecord, DraftRecord
    from ontheclock.transactions.draft import picks_of

    record = DraftRecord(
        type="snake",
        rounds=1,
        picks=(
            DraftPickRecord(pick_no=1, round=1, roster_id=None, player_id="a"),
            DraftPickRecord(pick_no=2, round=1, roster_id=3, player_id="b", is_keeper=True),
        ),
    )
    assert picks_of(record) == [DraftPick(2, 1, 3, "b", None, True)]


def test_a_huge_pick_number_is_left_out_and_the_rest_graded_as_before(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The curve is drawn at every slot up to the last pick: a pick numbered 1e9 once
    drew a billion slots. The size asked for is checked first, so a regression fails
    here at once instead of hanging."""
    real_curve = draft_module.slot_curve

    def bounded(
        points: list[tuple[int, float]], width: int, last: int, counts: list[float]
    ) -> tuple[tuple[int, float], ...]:
        assert last <= MAX_PICKS, f"the curve would be drawn at {last} slots"
        return real_curve(points, width, last, counts)

    plain = grade_draft(_data(), _picks(), NAMES)
    monkeypatch.setattr(draft_module, "slot_curve", bounded)
    odd = [DraftPick(1_000_000_000, 3, 1, "cold"), DraftPick(0, 1, 1, "cold")]
    assert grade_draft(_data(), [*_picks(), *odd], NAMES) == plain
    assert grade_draft(_data(), odd, NAMES) is None


def test_pick_600_is_graded_and_pick_601_is_not() -> None:
    picks = [*_picks(), DraftPick(600, 300, 1, "cold"), DraftPick(601, 301, 2, "cold")]
    card = grade_draft(_data(), picks, NAMES)
    assert card is not None
    assert [g.pick_no for g in card.picks] == [1, 2, 3, 4, 600]
    assert card.curve[-1][0] == 600


def _guillotine() -> tuple[SeasonData, list[DraftPick]]:
    """Four teams, four weeks. Each drafts two backs: team 1's score 13 a week, team 2's
    10 and team 3's 7. Team 4 drafted an average pair (10) and went out in week 1, so
    its players are on no team after that and have no points."""
    per_week = {1: 13.0, 2: 10.0, 3: 7.0, 4: 10.0}
    rows = [(round_, team) for round_ in (1, 2) for team in (1, 2, 3, 4)]
    picks = [
        DraftPick(n, round_, team, f"t{team}r{round_}") for n, (round_, team) in enumerate(rows, 1)
    ]
    points = {
        week: {p.player: per_week[p.team] for p in picks if p.team != 4 or week == 1}
        for week in (1, 2, 3, 4)
    }
    positions = {p.player: Position.RB for p in picks}
    replacement = {week: {Position.RB: 4.0} for week in points}
    rosters: dict[int, dict[int, frozenset[str]]] = {week: {} for week in points}
    return SeasonData(SEATS, positions, rosters, points, replacement), picks


def test_a_knocked_out_team_is_graded_on_the_weeks_it_was_in() -> None:
    data, picks = _guillotine()
    card = grade_draft(data, picks, {}, out={4: 1})
    assert card is not None
    rows = {t.team: t for t in card.team_drafts}
    assert rows[4].grade == "B"
    assert rows[4].out_week == 1
    assert rows[1].out_week is None
    # Its picks are held to one week of what their slots returned, not four.
    assert [g.expected for g in card.picks if g.team == 4] == pytest.approx(
        [g.expected / 4 for g in card.picks if g.team == 2], abs=1.5
    )
    unfair = grade_draft(data, picks, {})
    assert unfair is not None
    assert next(t for t in unfair.team_drafts if t.team == 4).grade in ("D", "F")


def test_no_knockout_changes_no_number() -> None:
    data, picks = _guillotine()
    assert grade_draft(data, picks, {}, out={}) == grade_draft(data, picks, {})


def _with_defenders() -> tuple[SeasonData, list[DraftPick]]:
    """The two-team league again, with defenders after its picks, and one more player whom
    only ``others`` names. The defenders score; the seats could take one."""
    base = _data()
    positions = {**base.positions, "back": Position.LB, "corner": Position.DB}
    points = {w: {**p, "back": 30.0, "corner": 9.0} for w, p in base.points.items()}
    data = SeasonData(
        (*SEATS, RosterSlot.IDP_FLEX), positions, base.rosters, points, base.replacement
    )
    picks = [
        DraftPick(1, 1, 1, "star", 40),
        DraftPick(2, 1, 2, "other", 30),
        DraftPick(3, 2, 2, "bad1", 9),
        DraftPick(4, 2, 1, "bad2", 5),
        DraftPick(5, 3, 1, "back", 35),
        DraftPick(6, 3, 2, "punter", 1),
        DraftPick(7, 4, 2, "corner", 1),
    ]
    return data, picks


@pytest.mark.parametrize("auction", [False, True])
def test_defenders_are_listed_and_change_no_other_number(auction: bool) -> None:
    """Issue #1596: every other number is the one of the same draft without them."""
    data, picks = _with_defenders()
    card = grade_draft(data, picks, NAMES, auction=auction, others={"punter"})
    plain = grade_draft(data, picks[:4], NAMES, auction=auction)
    assert card is not None
    assert plain is not None
    assert [(g.pick_no, g.value, g.expected) for g in card.picks if g.unrated] == [
        (5, 0.0, 0.0),
        (6, 0.0, 0.0),
        (7, 0.0, 0.0),
    ]
    assert tuple(g for g in card.picks if not g.unrated) == plain.picks
    assert [(t.team, t.value, t.over, t.grade, t.best, t.worst) for t in card.team_drafts] == [
        (t.team, t.value, t.over, t.grade, t.best, t.worst) for t in plain.team_drafts
    ]
    assert (card.curve, card.steals, card.busts, card.round_bests) == (
        plain.curve,
        plain.steals,
        plain.busts,
        plain.round_bests,
    )


def test_a_team_that_drafted_only_defenders_has_no_grade() -> None:
    data, picks = _with_defenders()
    only = [*picks[:4], DraftPick(5, 3, 3, "back"), DraftPick(6, 3, 3, "corner")]
    card = grade_draft(data, only, NAMES)
    plain = grade_draft(data, picks[:4], NAMES)
    assert card is not None
    assert plain is not None
    last = card.team_drafts[-1]
    assert (last.team, last.grade, last.over, last.best, last.worst) == (3, "", 0.0, None, None)
    assert [t.grade for t in card.team_drafts[:-1]] == [t.grade for t in plain.team_drafts]


def test_a_draft_of_defenders_only_grades_nobody() -> None:
    data, picks = _with_defenders()
    card = grade_draft(data, picks[4:], NAMES, others={"punter"})
    assert card is not None
    assert {t.grade for t in card.team_drafts} == {""}
    assert (card.steals, card.busts, card.round_bests) == ((), (), ())


def test_a_player_whose_position_nobody_gives_is_a_pick_that_returned_nothing() -> None:
    """On ESPN the history says nothing of a player cut before week 1: a real bust."""
    picks = [DraftPick(1, 1, 1, "cut"), *(replace(p, pick_no=p.pick_no + 1) for p in _picks())]
    card = grade_draft(_data(), picks, NAMES)
    assert card is not None
    cut = card.picks[0]
    assert (cut.unrated, cut.value) == (False, 0.0)
    assert cut.expected > 0
    assert cut in card.busts
    mine = next(t for t in card.team_drafts if t.team == 1)
    assert mine.worst == cut
