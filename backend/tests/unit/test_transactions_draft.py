"""Draft vs reality on tiny synthetic leagues whose answers are known by hand."""

from __future__ import annotations

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.transactions.draft import (
    DraftPick,
    _curve,
    _letter,
    grade_draft,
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
    curve = dict(_curve(line, 4, 20))
    assert curve[1] == pytest.approx(38.0)  # the edge isn't pulled down by one-sided data
    assert curve[10] == pytest.approx(20.0)
    steep = dict(_curve([(s, max(0.0, 10 - 5 * s)) for s in range(1, 9)], 2, 12))
    assert min(steep.values()) >= 0.0
    assert dict(_curve([], 4, 3)) == {1: 0.0, 2: 0.0, 3: 0.0}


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
