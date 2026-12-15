"""Player value: findings, the combiner, replacement level, the value board and the
checks against consensus. All arithmetic; the numbers in these tests are worked by hand."""

from __future__ import annotations

import math
from datetime import date
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.valuation.checks import CheckSettings, consensus_check, spearman
from ontheclock.valuation.combine import (
    DEFAULT_WEIGHTS,
    NO_ADJUSTMENT,
    CombineSettings,
    combine,
    newest_per_criterion,
)
from ontheclock.valuation.findings import Criterion, Finding
from ontheclock.valuation.replacement import (
    MAX_SLOTS,
    OUTCOME_SPREAD,
    Demand,
    ReplacementLevels,
    bench_shares,
    expected_over,
    replacement_levels,
)
from ontheclock.valuation.value import (
    MAX_PLAYERS,
    MAX_POINTS,
    Baseline,
    PlayerValue,
    ValueSettings,
    adjust,
    value_board,
)

QB, RB, WR, TE, K = Position.QB, Position.RB, Position.WR, Position.TE, Position.K
DEF = Position.DEF
DAY = date(2027, 8, 20)


def finding(criterion: str = "usage_role", player_id: str = "p1", **fields: Any) -> Finding:
    fields.setdefault("confidence", 1.0)
    fields.setdefault("as_of", DAY)
    return Finding(player_id=player_id, criterion=criterion, **fields)


# ------------------------------------------------------------------------ findings


def test_a_finding_reads_the_designs_record() -> None:
    record = {
        "player_id": "sleeper:4046",
        "criterion": "usage_role",
        "points_pct": 0.08,
        "games_expected": None,
        "spread_pct": 0.05,
        "upside_pct": 0.0,
        "confidence": 0.7,
        "summary": "WR2 left in free agency; projected target share rises from 18% to 23%.",
        "evidence": ["https://example.com/a"],
        "as_of": "2027-08-20",
    }
    read = Finding.model_validate(record)
    assert read.as_of == DAY
    assert read.evidence == ("https://example.com/a",)
    assert read.moves_anything
    assert Finding.model_validate(read.model_dump(mode="json")) == read


@pytest.mark.parametrize(
    "fields",
    [
        {"points_pct": 1.5},
        {"points_pct": -1.01},
        {"games_expected": 18},
        {"games_expected": -1},
        {"spread_pct": -0.1},
        {"upside_pct": 2.5},
        {"confidence": 1.2},
        {"confidence": float("nan")},
        {"criterion": "Usage Role"},
        {"criterion": ""},
        {"player_id": ""},
        {"grade": 88},  # no 0-100 grades: an unknown field is refused, not ignored
    ],
)
def test_a_finding_outside_its_units_is_refused(fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        finding(**fields)


def test_a_finding_that_changes_nothing_says_so() -> None:
    assert not finding().moves_anything
    assert not finding(points_pct=0.0, games_expected=17, spread_pct=0.0).moves_anything
    assert not finding(points_pct=0.2, confidence=0.0).moves_anything
    assert finding(games_expected=15.5).moves_anything
    assert finding(criterion="schedule_strength", upside_pct=0.1).moves_anything  # a new one


# ------------------------------------------------------------------------- combine


def test_no_findings_change_nothing() -> None:
    assert combine([]) is NO_ADJUSTMENT
    assert NO_ADJUSTMENT.factor == 1.0
    assert (NO_ADJUSTMENT.games, NO_ADJUSTMENT.spread, NO_ADJUSTMENT.upside) == (17.0, 0.0, 0.0)
    assert not NO_ADJUSTMENT.clipped


def test_points_changes_count_by_weight_and_confidence() -> None:
    result = combine(
        [
            finding("usage_role", points_pct=0.08, confidence=0.7),  # 1.0 x 0.7 x 0.08
            finding("scheme_team", points_pct=0.10),  # 0.6 x 1.0 x 0.10
            finding("efficiency_talent", points_pct=-0.04, confidence=0.5),  # 0.5 x 0.5 x -0.04
            finding("age_arc", points_pct=-0.05),  # 0.4 x 1.0 x -0.05
        ]
    )
    assert result.points_change == pytest.approx(0.056 + 0.06 - 0.01 - 0.02)
    assert result.factor == pytest.approx(1.086)
    assert not result.clipped
    assert [e.criterion for e in result.effects] == sorted(DEFAULT_WEIGHTS)
    assert result.effects[-1].points_change == pytest.approx(0.056)


@pytest.mark.parametrize(("asked", "given"), [(0.6, 0.25), (-0.9, -0.25), (0.25, 0.25)])
def test_the_total_change_is_clipped(asked: float, given: float) -> None:
    result = combine([finding("usage_role", points_pct=asked)])
    assert result.points_change == given
    assert result.unclipped_points_change == asked
    assert result.clipped is (asked != given)


def test_the_most_pessimistic_games_estimate_counts_once() -> None:
    result = combine(
        [
            finding("injury_risk", games_expected=14),
            finding("off_field", games_expected=15),
        ]
    )
    assert result.games == 14  # not 17 x 14/17 x 15/17
    assert result.factor == pytest.approx(14 / 17)
    assert result.points_change == 0.0


def test_confidence_pulls_games_back_towards_a_full_season() -> None:
    assert combine([finding("injury_risk", games_expected=13, confidence=0.5)]).games == 15
    assert combine([finding("injury_risk", games_expected=13, confidence=0.0)]).games == 17
    both = combine(
        [
            finding("injury_risk", games_expected=10, confidence=0.2),  # 15.6
            finding("off_field", games_expected=15, confidence=1.0),  # 15
        ]
    )
    assert both.games == 15
    assert [e.games for e in both.effects] == pytest.approx([15.6, 15.0])


def test_spread_adds_in_quadrature_and_thin_evidence_does_not_shrink_it() -> None:
    result = combine(
        [
            finding("injury_risk", spread_pct=0.3, confidence=0.1),
            finding("age_arc", spread_pct=0.4),
        ]
    )
    assert result.spread == pytest.approx(0.5)


def test_upside_adds_up_shrunk_by_confidence_and_is_capped() -> None:
    result = combine(
        [
            finding("upside_contingency", upside_pct=0.4, confidence=0.5),
            finding("usage_role", upside_pct=0.1),
        ]
    )
    assert result.upside == pytest.approx(0.3)
    assert result.points_change == 0.0  # upside is not expected points
    capped = combine([finding("upside_contingency", upside_pct=2.0)])
    assert capped.upside == 1.0
    assert combine([finding(upside_pct=2.0)], CombineSettings(max_upside=0.5)).upside == 0.5


def test_the_newest_finding_of_a_criterion_counts_whatever_order_they_come_in() -> None:
    old = finding(points_pct=0.2, as_of=date(2027, 8, 1))
    new = finding(points_pct=-0.1, as_of=date(2027, 8, 20))
    other = finding("scheme_team", points_pct=0.1, as_of=date(2027, 7, 1))
    for order in ([old, new, other], [new, other, old], [other, new, old]):
        assert newest_per_criterion(order) == [other, new]
        assert combine(order).points_change == pytest.approx(-0.1 + 0.06)


def test_two_findings_of_the_same_day_do_not_depend_on_the_order_they_come_in() -> None:
    # The more confident one counts ...
    sure = finding(points_pct=0.2, confidence=0.9)
    unsure = finding(points_pct=-0.2, confidence=0.4)
    for order in ([sure, unsure], [unsure, sure]):
        assert newest_per_criterion(order) == [sure]
        assert combine(order).points_change == pytest.approx(0.9 * 0.2)
    # ... and of two that tie on that too, always the same one.
    one, other = finding(points_pct=0.05), finding(points_pct=-0.1)
    assert newest_per_criterion([one, other]) == newest_per_criterion([other, one])
    assert combine([one, other]) == combine([other, one])
    # A newer finding still beats a more confident older one.
    older = finding(points_pct=0.2, confidence=1.0, as_of=date(2027, 8, 1))
    assert newest_per_criterion([older, unsure]) == [unsure]


def test_a_criterion_without_a_weight_is_named_not_silently_ignored() -> None:
    fresh = finding("schedule_strength", points_pct=0.1, spread_pct=0.2, games_expected=16)
    result = combine([fresh, finding("usage_role", points_pct=0.1)])
    assert result.unweighted == ("schedule_strength",)
    assert result.points_change == pytest.approx(0.1)  # usage only
    assert (result.spread, result.games) == (0.2, 16)  # its other effects still act
    weighted = CombineSettings(weights={**DEFAULT_WEIGHTS, "schedule_strength": 0.5})
    counted = combine([fresh], weighted)
    assert counted.unweighted == ()
    assert counted.points_change == pytest.approx(0.05)
    # Injury findings have no weight by design; with no points change there is nothing to name.
    assert combine([finding("injury_risk", games_expected=12)]).unweighted == ()
    assert combine([finding("injury_risk", points_pct=0.1, confidence=0.0)]).unweighted == ()


def test_findings_about_two_players_are_not_combined() -> None:
    with pytest.raises(ValueError, match="more than one player"):
        combine([finding(player_id="a"), finding("age_arc", player_id="b")])
    # Also on the same criterion, where the newer one would otherwise hide the other.
    for order in (("a", "b"), ("b", "a")):
        mixed = [
            finding(player_id=order[0], as_of=date(2027, 8, 1)),
            finding(player_id=order[1], as_of=date(2027, 8, 20)),
        ]
        with pytest.raises(ValueError, match="more than one player"):
            combine(mixed)


@pytest.mark.parametrize(
    "settings",
    [
        {"max_points_change": -0.1},
        {"max_points_change": 1.5},
        {"max_upside": -1.0},
        {"weights": {"usage_role": -1.0}},
        {"weights": {"usage_role": float("inf")}},
    ],
)
def test_combine_settings_are_checked(settings: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="must be"):
        CombineSettings(**settings)


def test_every_criterion_of_the_design_is_known() -> None:
    assert {c.value for c in Criterion} >= set(DEFAULT_WEIGHTS)
    assert len(Criterion) == 7


# --------------------------------------------------------------------- replacement

LINEUP = RosterRequirements.from_slot_list(
    [
        RosterSlot.QB,
        RosterSlot.RB,
        RosterSlot.RB,
        RosterSlot.WR,
        RosterSlot.WR,
        RosterSlot.TE,
        RosterSlot.FLEX,
        *[RosterSlot.BENCH] * 5,
    ]
)


def test_demand_before_a_draft_is_every_teams_lineup_without_the_bench() -> None:
    demand = Demand.before_the_draft(LINEUP, teams=10)
    assert demand.slots == {
        RosterSlot.QB: 10,
        RosterSlot.RB: 20,
        RosterSlot.WR: 20,
        RosterSlot.TE: 10,
        RosterSlot.FLEX: 10,
    }
    assert demand.total == 70
    with pytest.raises(ValueError, match="teams"):
        Demand.before_the_draft(LINEUP, teams=0)


def test_demand_during_a_draft_is_what_the_teams_have_left_open() -> None:
    demand = Demand.from_open_slots(
        [
            {RosterSlot.QB: 1, RosterSlot.FLEX: 1, RosterSlot.BENCH: 5},
            {RosterSlot.FLEX: 1, RosterSlot.RB: 0},
            {},
        ]
    )
    assert demand.slots == {RosterSlot.QB: 1, RosterSlot.FLEX: 2}


def test_a_demand_that_makes_no_sense_is_refused() -> None:
    with pytest.raises(ValueError, match="bench"):
        Demand({RosterSlot.BENCH: 3})
    with pytest.raises(ValueError, match="negative"):
        Demand({RosterSlot.QB: -1})
    with pytest.raises(ValueError, match="more than"):
        Demand({RosterSlot.RB: MAX_SLOTS + 1})
    with pytest.raises(ValueError, match="more than"):
        Demand({RosterSlot.RB: 1}, bench=MAX_SLOTS)
    with pytest.raises(ValueError, match="negative bench"):
        Demand({}, bench=-1)
    for share in (-0.1, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="bench share"):
            Demand({}, bench=1, bench_shares={QB: share})


def test_bench_spots_split_between_positions_the_way_the_lineup_uses_them() -> None:
    # QB 1, RB 2 + a third of the flex, WR the same, TE 1 + a third: 7 slots in all.
    shares = bench_shares(LINEUP)
    assert shares == pytest.approx({QB: 1 / 7, RB: 1 / 3, WR: 1 / 3, TE: 4 / 21})
    assert list(shares) == [QB, RB, WR, TE]
    assert sum(shares.values()) == pytest.approx(1.0)
    # Kickers and defenses start but are not kept on a bench.
    kicking = RosterRequirements.from_slot_list(
        [RosterSlot.QB, RosterSlot.K, RosterSlot.DEF, RosterSlot.SUPER_FLEX, RosterSlot.BENCH]
    )
    assert bench_shares(kicking) == pytest.approx({QB: 5 / 8, RB: 1 / 8, WR: 1 / 8, TE: 1 / 8})
    only_kickers = RosterRequirements.from_slot_list([RosterSlot.K, RosterSlot.BENCH])
    assert bench_shares(only_kickers) == {}


def test_demand_counts_open_bench_spots_as_one_number() -> None:
    before = Demand.before_the_draft(LINEUP, teams=10)
    assert before.bench == 10 * LINEUP.count(RosterSlot.BENCH)
    assert before.bench_shares == bench_shares(LINEUP)
    during = Demand.from_open_slots(
        [{RosterSlot.QB: 1, RosterSlot.BENCH: 5}, {RosterSlot.BENCH: 2, RosterSlot.RB: 0}, {}],
        LINEUP,
    )
    assert (during.slots, during.bench) == ({RosterSlot.QB: 1}, 7)
    assert during.bench_shares == bench_shares(LINEUP)
    # Without the lineup nothing is known about how benches fill, so they do not count.
    bare = Demand.from_open_slots([{RosterSlot.QB: 1, RosterSlot.BENCH: 5}])
    assert (bare.bench, bare.bench_shares) == (0, {})


def test_bench_spots_are_handed_out_whole_and_all_of_them() -> None:
    def split(
        bench: int, shares: dict[Position, float], among: list[Position]
    ) -> dict[Position, int]:
        return Demand({}, bench=bench, bench_shares=shares).bench_by_position(among)

    even = {QB: 1 / 3, RB: 1 / 3, WR: 1 / 3}
    assert split(10, {QB: 0.2, RB: 0.4, WR: 0.4}, [QB, RB, WR]) == {QB: 2, RB: 4, WR: 4}
    assert split(3, even, [QB, RB, WR]) == {QB: 1, RB: 1, WR: 1}
    # The odd spots go to the largest remainders; between equals, in position order.
    assert split(2, even, [WR, RB, QB]) == {QB: 1, RB: 1, WR: 0}
    assert split(5, {QB: 0.5, RB: 0.3, WR: 0.2}, [QB, RB, WR]) == {QB: 3, RB: 1, WR: 1}
    # Only positions that still have players share the spots.
    assert split(5, {QB: 0.5, RB: 0.3, WR: 0.2}, [RB, WR]) == {RB: 3, WR: 2}
    assert split(5, {QB: 1.0}, [RB]) == {}
    assert split(0, even, [QB, RB, WR]) == {}
    assert split(4, {}, [QB]) == {}
    for bench in range(40):
        assert sum(split(bench, bench_shares(LINEUP), [QB, RB, WR, TE]).values()) == bench


def test_the_waiver_level_is_the_best_player_nobody_would_roster() -> None:
    pool = [(QB, points) for points in (300.0, 280.0, 250.0, 240.0, 200.0)]
    pool += [(K, 140.0), (K, 130.0)]
    demand = Demand({RosterSlot.QB: 2, RosterSlot.K: 1}, bench=2, bench_shares={QB: 1.0})
    levels = replacement_levels(pool, demand)
    assert levels.points == {QB: 250.0, K: 130.0}
    assert (levels.starters, levels.benched) == ({QB: 2, K: 1}, {QB: 2, K: 0})
    # Two passers start and two more sit on benches; the fifth is free to anyone.
    assert levels.waiver == {QB: 200.0, K: 130.0}
    assert (levels.waiver_of(QB), levels.waiver_of(K), levels.waiver_of(None)) == (
        200.0, 130.0, 0.0
    )  # fmt: skip
    assert levels.waiver_of(RB) == 0.0  # nobody plays there
    # More bench spots than players: the last one is the level.
    deep = replacement_levels(pool, Demand({RosterSlot.QB: 2}, bench=50, bench_shares={QB: 1.0}))
    assert deep.waiver[QB] == 200.0
    # No bench in the demand: the two levels are the same.
    flat = replacement_levels(pool, Demand({RosterSlot.QB: 2}))
    assert flat.waiver == flat.points
    assert flat.benched == {QB: 0, K: 0}
    # Levels built by hand without a waiver level fall back to the replacement level.
    by_hand = ReplacementLevels(points={QB: 250.0}, starters={})
    assert by_hand.waiver_of(QB) == 250.0


def test_replacement_is_the_best_player_who_would_not_start() -> None:
    pool = [(QB, 300.0), (QB, 250.0), (QB, 280.0), (QB, 240.0)]
    levels = replacement_levels(pool, Demand({RosterSlot.QB: 2}))
    assert levels.points == {QB: 250.0}
    assert levels.starters == {QB: 2}
    assert levels.of(QB) == 250.0


def test_a_flex_slot_goes_to_the_best_player_left_who_can_fill_it() -> None:
    pool = [
        *[(RB, p) for p in (250.0, 200.0, 150.0, 90.0)],
        *[(WR, p) for p in (240.0, 180.0, 170.0, 100.0)],
        *[(TE, p) for p in (160.0, 80.0)],
    ]
    demand = Demand({RosterSlot.RB: 2, RosterSlot.WR: 2, RosterSlot.TE: 1, RosterSlot.FLEX: 2})
    levels = replacement_levels(pool, demand)
    # Dedicated slots take RB 250, 200; WR 240, 180; TE 160. The two flex spots go to
    # WR 170 and RB 150, the best of what is left.
    assert levels.starters == {RB: 3, WR: 3, TE: 1}
    assert levels.points == {RB: 90.0, WR: 100.0, TE: 80.0}


def test_overlapping_flex_slots_are_filled_for_the_most_points() -> None:
    # A WR/TE flex next to a RB/WR flex: neither contains the other. Filling one slot at
    # a time, best player first, gives the receiver to the WR/TE slot and leaves the
    # other one the running back (150 points). The best fill is tight end + receiver.
    pool = [(WR, 100.0), (TE, 90.0), (RB, 50.0)]
    demand = Demand({RosterSlot.REC_FLEX: 1, RosterSlot.WRRB_FLEX: 1})
    levels = replacement_levels(pool, demand)
    assert levels.starters == {RB: 0, WR: 1, TE: 1}
    assert levels.points == {RB: 50.0, WR: 100.0, TE: 90.0}


def _best_fill_by_trying_everything(
    pool: list[tuple[Position, float]], slots: list[RosterSlot]
) -> float:
    """The most points any way of seating players in ``slots`` can give."""

    def best(left: tuple[int, ...], slot_no: int) -> float:
        if slot_no == len(slots):
            return 0.0
        most = best(left, slot_no + 1)  # leave this slot empty
        for n in left:
            position, points = pool[n]
            if position in slots[slot_no].eligible:
                rest = tuple(m for m in left if m != n)
                most = max(most, points + best(rest, slot_no + 1))
        return most

    return best(tuple(range(len(pool))), 0)


def test_the_fill_is_the_best_one_for_any_mix_of_slots() -> None:
    rng = np.random.default_rng(20271)
    kinds = [
        RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.TE, RosterSlot.FLEX,
        RosterSlot.WRRB_FLEX, RosterSlot.REC_FLEX, RosterSlot.SUPER_FLEX,
    ]  # fmt: skip
    for _ in range(300):
        slots = [kinds[k] for k in rng.integers(0, len(kinds), size=rng.integers(1, 6))]
        pool = [
            ([QB, RB, WR, TE][int(rng.integers(0, 4))], float(rng.integers(1, 61)))
            for _ in range(int(rng.integers(1, 8)))
        ]
        demand = Demand({slot: slots.count(slot) for slot in set(slots)})
        levels = replacement_levels(pool, demand)
        started = 0.0
        for position, count in levels.starters.items():
            ranked_here = sorted((pts for pos, pts in pool if pos is position), reverse=True)
            started += sum(ranked_here[:count])
        assert started == _best_fill_by_trying_everything(pool, slots), (slots, pool)
        assert sum(levels.starters.values()) <= len(slots)


def test_a_superflex_slot_takes_quarterbacks_when_they_score_most() -> None:
    pool = [(QB, 320.0), (QB, 300.0), (QB, 260.0), (RB, 250.0), (RB, 200.0), (WR, 240.0)]
    demand = Demand({RosterSlot.QB: 1, RosterSlot.SUPER_FLEX: 1, RosterSlot.RB: 1})
    levels = replacement_levels(pool, demand)
    assert levels.starters == {QB: 2, RB: 1, WR: 0}
    assert levels.points == {QB: 260.0, RB: 200.0, WR: 240.0}


def test_a_position_with_no_open_slot_is_worth_nothing_over_replacement() -> None:
    levels = replacement_levels([(K, 140.0), (K, 120.0), (QB, 300.0)], Demand({RosterSlot.QB: 1}))
    assert levels.points[K] == 140.0  # the best kicker is himself the replacement
    assert levels.starters[K] == 0


def test_when_everyone_left_at_a_position_would_start_the_last_is_the_replacement() -> None:
    levels = replacement_levels([(TE, 150.0), (TE, 90.0)], Demand({RosterSlot.TE: 5}))
    assert levels.points == {TE: 90.0}
    assert levels.starters == {TE: 2}
    # Flex slots nobody is left for are simply not filled.
    none_left = replacement_levels([(QB, 300.0)], Demand({RosterSlot.FLEX: 3}))
    assert none_left.starters == {QB: 0}


def test_players_without_a_position_and_positions_without_players() -> None:
    levels = replacement_levels([(None, 500.0), (QB, 300.0)], Demand({RosterSlot.QB: 1}))
    assert levels.points == {QB: 300.0}
    assert levels.of(None) == 0.0
    assert levels.of(RB) == 0.0
    assert replacement_levels([], Demand({})).points == {}


def test_scarcity_shows_as_the_board_empties() -> None:
    backs = [(RB, p) for p in (250.0, 220.0, 200.0, 150.0, 120.0, 80.0)]
    demand = Demand({RosterSlot.RB: 3})
    full = replacement_levels(backs, demand)
    assert full.points[RB] == 150.0
    # Two of the middle backs are drafted by teams that already had theirs: the same
    # three slots are open, and the best back nobody would start is now much worse.
    thinner = replacement_levels([backs[0], backs[1], backs[4], backs[5]], demand)
    assert thinner.points[RB] == 80.0


# --------------------------------------------------------------------------- value


def baseline(player_id: str, position: Position | None, points: float) -> Baseline:
    return Baseline(player_id=player_id, name=player_id.upper(), position=position, points=points)


def test_value_is_worked_out_as_the_design_says() -> None:
    players = [baseline("a", RB, 200.0), baseline("b", RB, 150.0), baseline("c", RB, 100.0)]
    findings = [
        finding("usage_role", "a", points_pct=0.1, spread_pct=0.1, summary="more carries"),
        finding("upside_contingency", "a", upside_pct=0.2),
        finding("age_arc", "c", confidence=0.0, points_pct=-0.5),
    ]
    board = value_board(players, findings, Demand({RosterSlot.RB: 1}))
    a, b, c = (board.by_id()[i] for i in "abc")
    assert board.replacement == {RB: 150.0}
    assert board.starters == {RB: 1}
    assert a.adjusted_points == pytest.approx(220.0)
    assert (a.spread_points, a.upside_points) == pytest.approx((22.0, 44.0))
    assert a.over_replacement == pytest.approx(70.0)
    assert a.value == pytest.approx(70.0 - 0.5 * 22.0 + 0.3 * 44.0)  # 72.2
    assert [r.criterion for r in a.reasons] == ["upside_contingency", "usage_role"]
    assert a.reasons[1].summary == "more carries"
    # No findings: value is plain points over replacement.
    assert (b.value, b.over_replacement, b.adjusted_points) == (0.0, 0.0, 150.0)
    assert (c.value, c.reasons) == (-50.0, ())  # a finding that changed nothing is no reason
    assert [p.player_id for p in board.players] == ["a", "b", "c"]


def test_risk_and_upside_settings_move_the_value() -> None:
    players = [baseline("a", WR, 100.0), baseline("b", WR, 50.0)]
    findings = [finding("injury_risk", "a", spread_pct=0.2, upside_pct=0.5)]
    demand = Demand({RosterSlot.WR: 1})

    def value_of(**settings: float) -> float:
        board = value_board(players, findings, demand, settings=ValueSettings(**settings))
        return board.by_id()["a"].value

    assert value_of(risk_aversion=0.0, upside_appetite=0.0) == pytest.approx(50.0)
    assert value_of(risk_aversion=1.0, upside_appetite=0.0) == pytest.approx(30.0)
    assert value_of(risk_aversion=0.0, upside_appetite=1.0) == pytest.approx(100.0)
    assert value_of() == pytest.approx(50.0 - 10.0 + 15.0)
    for bad in ({"risk_aversion": -1.0}, {"upside_appetite": float("nan")}):
        with pytest.raises(ValueError, match="must be a number"):
            ValueSettings(**bad)


def test_missed_games_and_the_clip_show_in_the_value() -> None:
    players = [baseline("a", QB, 340.0), baseline("b", QB, 300.0)]
    findings = [
        finding("injury_risk", "a", games_expected=8.5),
        finding("usage_role", "b", points_pct=0.9),
    ]
    board = value_board(players, findings, Demand({RosterSlot.QB: 1}))
    a, b = board.by_id()["a"], board.by_id()["b"]
    assert a.games == 8.5
    assert a.adjusted_points == pytest.approx(170.0)
    assert (b.points_change, b.clipped) == (0.25, True)
    assert b.adjusted_points == pytest.approx(375.0)
    assert not a.clipped
    assert [p.player_id for p in board.players] == ["b", "a"]
    assert board.replacement == {QB: 170.0}  # replacement comes from the adjusted points


def test_during_a_draft_only_the_players_left_are_valued_against_what_is_left() -> None:
    players = [baseline(f"rb{n}", RB, p) for n, p in enumerate((250.0, 220.0, 200.0, 150.0, 80.0))]
    demand = Demand({RosterSlot.RB: 2})
    before = value_board(players, [], demand)
    assert before.by_id()["rb0"].value == 50.0  # over rb2
    left = value_board(players, [], demand, available={"rb0", "rb3", "rb4"})
    assert [p.player_id for p in left.players] == ["rb0", "rb3", "rb4"]
    assert left.by_id()["rb0"].value == 170.0  # over rb4: the same back is worth more now
    assert value_board(players, [], demand, available=set()).players == ()


def test_the_board_is_ordered_by_value_then_points_then_id() -> None:
    players = [
        baseline("z", K, 100.0),
        baseline("a", K, 100.0),
        baseline("q", QB, 300.0),
        baseline("x", None, 50.0),
    ]
    board = value_board(players, [], Demand({}))
    # No open slots: the best at each position is the replacement, value 0; a player
    # without a position is measured against nothing.
    assert [(p.player_id, p.value) for p in board.players] == [
        ("x", 50.0),
        ("q", 0.0),
        ("a", 0.0),
        ("z", 0.0),
    ]


def test_nothing_is_dropped_without_a_trace() -> None:
    players = [baseline("a", RB, 100.0)]
    findings = [
        finding("schedule_strength", "a", points_pct=0.1),
        finding("usage_role", "ghost", points_pct=0.1),
        finding("age_arc", "ghost"),
    ]
    board = value_board(players, findings, Demand({}))
    assert board.unweighted_criteria == ("schedule_strength",)
    assert board.findings_without_a_player == 2
    assert board.by_id()["a"].adjusted_points == 100.0


def test_bad_inputs_to_the_board_are_refused() -> None:
    with pytest.raises(ValueError, match="two baselines for a"):
        value_board([baseline("a", RB, 1.0), baseline("a", WR, 2.0)], [], Demand({}))
    with pytest.raises(ValidationError):
        baseline("a", RB, float("nan"))
    with pytest.raises(ValidationError):
        baseline("", RB, 10.0)
    for absurd in (float("inf"), MAX_POINTS + 1, -MAX_POINTS - 1):
        with pytest.raises(ValidationError):
            baseline("a", RB, absurd)
    assert baseline("a", RB, -12.5).points == -12.5  # a bad kicker can be below zero
    too_many = [baseline(f"p{n}", RB, 1.0) for n in range(MAX_PLAYERS + 1)]
    with pytest.raises(ValueError, match="more than"):
        value_board(too_many, [], Demand({}))


def test_players_are_adjusted_whether_or_not_they_are_still_on_the_board() -> None:
    baselines = [baseline("a", RB, 200.0), baseline("b", RB, 100.0)]
    findings = [
        finding("usage_role", "a", points_pct=0.1, spread_pct=0.2, upside_pct=0.5),
        finding("usage_role", "nobody", points_pct=0.1),
    ]
    everyone, stray = adjust(baselines, findings)
    assert stray == 1
    assert list(everyone) == ["a", "b"]
    moved = everyone["a"]
    assert moved.points == pytest.approx(220.0)
    assert moved.spread_points == pytest.approx(44.0)
    assert moved.upside_points == pytest.approx(110.0)
    assert (everyone["b"].points, everyone["b"].spread_points) == (100.0, 0.0)
    # The board for the players left uses the same numbers and carries the waiver level.
    demand = Demand({RosterSlot.RB: 1}, bench=1, bench_shares={RB: 1.0})
    board = value_board(
        [*baselines, baseline("c", RB, 50.0)], findings, demand, available={"b", "c"}
    )
    assert [player.player_id for player in board.players] == ["b", "c"]
    assert (board.replacement, board.waiver) == ({RB: 50.0}, {RB: 50.0})
    whole = value_board([*baselines, baseline("c", RB, 50.0)], findings, demand)
    assert (whole.replacement, whole.waiver) == ({RB: 100.0}, {RB: 50.0})


def test_a_value_reads_in_camel_case_for_the_clients() -> None:
    board = value_board(
        [baseline("a", RB, 200.0), baseline("b", RB, 100.0)],
        [finding("usage_role", "a", points_pct=0.1, evidence=("https://example.com",))],
        Demand({RosterSlot.RB: 1}),
    )
    data = board.model_dump(mode="json")
    first = data["players"][0]
    assert first["playerId"] == "a"
    assert first["adjustedPoints"] == pytest.approx(220.0)
    assert first["overReplacement"] == pytest.approx(120.0)
    assert first["reasons"][0]["pointsChange"] == pytest.approx(0.1)
    assert first["reasons"][0]["evidence"] == ["https://example.com"]
    assert data["replacement"] == {"RB": 100.0}
    assert data["findingsWithoutAPlayer"] == 0


def test_a_negative_projection_does_not_turn_risk_into_a_bonus() -> None:
    players = [baseline("d", Position.DEF, -20.0), baseline("e", Position.DEF, -40.0)]
    board = value_board(
        players, [finding("injury_risk", "d", spread_pct=0.5)], Demand({RosterSlot.DEF: 1})
    )
    assert board.by_id()["d"].spread_points == 10.0
    assert board.by_id()["d"].value == pytest.approx(20.0 - 5.0)


# -------------------------------------------------------------------------- checks


def ranked(ids: list[str], positions: dict[str, Position] | None = None) -> list[PlayerValue]:
    """A board in this order (values only need to exist)."""
    positions = positions or {}
    return [
        PlayerValue(
            player_id=i,
            name=i.upper(),
            position=positions.get(i, RB),
            base_points=0,
            games=17,
            points_change=0,
            clipped=False,
            adjusted_points=0,
            spread_points=0,
            upside_points=0,
            replacement_points=0,
            over_replacement=0,
            value=1000.0 - n,
        )
        for n, i in enumerate(ids)
    ]


IDS = [f"p{n:03d}" for n in range(100)]


def test_a_board_that_agrees_with_the_market_passes() -> None:
    check = consensus_check(ranked(IDS), IDS)
    assert check.passed
    assert (check.players, check.correlation, check.movers) == (100, 1.0, ())
    assert (check.failures, check.warnings, check.position_mix) == ((), (), {})
    assert check.mover_share == 0.0


def test_a_board_upside_down_fails_on_both_counts() -> None:
    check = consensus_check(ranked(IDS[::-1]), IDS)
    assert check.correlation == pytest.approx(-1.0)
    assert not check.passed
    assert "rank correlation with the consensus is -1.00, below 0.80" in check.failures[0]
    assert "more than 24 spots from the consensus; at most 15% may be" in check.failures[1]


def test_spearman_by_hand() -> None:
    assert spearman([1, 2, 3, 4, 5], [2, 1, 4, 3, 5]) == pytest.approx(0.8)
    assert spearman([1, 2, 3], [1, 2, 3]) == 1.0
    with pytest.raises(ValueError, match="3 or more"):
        spearman([1, 2], [1, 2])
    with pytest.raises(ValueError, match="same"):
        spearman([1, 2, 3], [1, 2, 3, 4])


def test_a_big_mover_is_flagged_with_the_finding_that_moved_him() -> None:
    order = [IDS[60], *IDS[:60], *IDS[61:]]  # the 61st player is our number one
    board = ranked(order)
    moved = board[0].model_copy(
        update={
            "reasons": value_board(
                [baseline(IDS[60], RB, 100.0)],
                [finding("usage_role", IDS[60], points_pct=0.2, summary="starter traded away")],
                Demand({}),
            )
            .players[0]
            .reasons
        }
    )
    check = consensus_check([moved, *board[1:]], IDS)
    (mover,) = check.movers
    assert (mover.player_id, mover.our_rank, mover.consensus_rank) == (IDS[60], 1, 61)
    assert mover.spots == 60
    assert mover.reasons == ("starter traded away",)
    assert mover.explained
    assert check.passed
    assert check.warnings == ()
    assert check.correlation is not None
    assert check.correlation > 0.9
    # The same move with nothing behind it is called out (and still one mover of 100).
    bare = consensus_check(board, IDS)
    assert not bare.movers[0].explained
    assert bare.warnings == ("1 far from the consensus with no finding behind it: P060",)
    assert bare.passed


def test_too_many_movers_fail_the_board_even_when_the_correlation_holds() -> None:
    # Swap sixteen players 25 spots each way: still strongly correlated overall.
    order = list(IDS)
    for n in range(8):
        order[n], order[n + 25] = order[n + 25], order[n]
    check = consensus_check(ranked(order), IDS)
    assert check.correlation is not None
    assert check.correlation > 0.8
    assert len(check.movers) == 16
    assert check.mover_share == 0.16
    assert check.failures == (
        "16 of 100 players (16%) are more than 24 spots from the consensus; at most 15% may be",
    )
    lenient = consensus_check(ranked(order), IDS, CheckSettings(max_mover_share=0.2))
    assert lenient.passed


def test_the_position_mix_of_the_top_is_compared() -> None:
    positions = {i: (QB if n >= 90 else RB) for n, i in enumerate(IDS)}
    # We put the ten quarterbacks, the market's last ten players, at the top.
    order = [*IDS[90:], *IDS[:90]]
    check = consensus_check(
        ranked(order, positions), IDS, CheckSettings(mover_spots=95, min_correlation=0.0)
    )
    assert check.position_mix == {QB: (10, 0), RB: (40, 50)}
    assert check.warnings[-2:] == (
        "10 QB in our top 50, 0 in the consensus top 50",
        "40 RB in our top 50, 50 in the consensus top 50",
    )
    assert check.passed  # the mix is a warning, not a failure
    close = consensus_check(
        ranked([*IDS[97:], *IDS[:97]], positions), IDS, CheckSettings(mover_spots=99)
    )
    assert close.position_mix == {QB: (3, 0), RB: (47, 50)}
    assert not [w for w in close.warnings if "top 50" in w]  # within three


def test_players_on_one_list_only_are_left_out_of_both_rankings() -> None:
    board = ranked([*IDS[:30], "ours-only"])
    check = consensus_check(board, ["theirs-only", *IDS[:30]])
    assert (check.players, check.correlation) == (30, 1.0)
    assert (check.only_ours, check.only_theirs) == (1, 1)
    # Ours is in our top 50 (the board has 31 players), so it is named.
    assert check.unlisted == ("OURS-ONLY",)
    assert check.warnings == ("1 of our top 31 are not on the consensus list: OURS-ONLY",)
    assert check.passed


def test_a_player_only_we_rank_cannot_hide_at_the_top_of_the_board() -> None:
    # The ranks compared are among players on both lists, so a player the market does
    # not list is never a mover. At our number one he must still be seen.
    board = ranked(["ghost", *IDS])
    check = consensus_check(board, IDS)
    assert (check.players, check.correlation, check.movers) == (100, 1.0, ())
    assert check.unlisted == ("GHOST",)
    assert check.warnings == ("1 of our top 50 are not on the consensus list: GHOST",)
    # Far down the board he is counted but not called out.
    deep = consensus_check(ranked([*IDS, "ghost"]), IDS)
    assert (deep.unlisted, deep.warnings, deep.only_ours) == ((), (), 1)
    # Many of them: the first ten are named.
    crowd = consensus_check(ranked([*(f"g{n}" for n in range(12)), *IDS]), IDS)
    assert len(crowd.unlisted) == 12
    assert crowd.warnings[0].startswith("12 of our top 50 are not on the consensus list: ")
    assert crowd.warnings[0].count("G") == 10
    # And when too few are in common to check, they are still reported.
    few = consensus_check(ranked(["ghost", *IDS[:5]]), IDS)
    assert not few.passed
    assert (few.unlisted, few.only_ours, few.only_theirs) == (("GHOST",), 1, 95)
    assert few.warnings == ("1 of our top 6 are not on the consensus list: GHOST",)


def test_too_few_players_in_common_cannot_be_checked() -> None:
    check = consensus_check(ranked(IDS[:9]), IDS)
    assert not check.passed
    assert check.correlation is None
    assert check.failures == ("only 9 players are on both lists; 10 are needed",)
    assert check.mover_share == 0.0
    assert consensus_check([], []).players == 0


def test_lists_that_name_a_player_twice_are_refused() -> None:
    with pytest.raises(ValueError, match="consensus list names a player twice"):
        consensus_check(ranked(IDS), [*IDS, IDS[0]])
    with pytest.raises(ValueError, match="board lists a player twice"):
        consensus_check([*ranked(IDS), ranked(IDS)[0]], IDS)


@pytest.mark.parametrize(
    "settings",
    [
        {"min_correlation": 1.5},
        {"max_mover_share": -0.1},
        {"mover_spots": 0},
        {"top": 0},
        {"position_tolerance": -1},
        {"min_players": 2},
    ],
)
def test_check_settings_are_checked(settings: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match=r"must be|needs at least"):
        CheckSettings(**settings)


# ------------------------------------------------------------------ the wire


def test_the_expected_amount_over_a_bar() -> None:
    # Sure things: all of the lead, or nothing.
    assert expected_over(120.0, 0.0, 100.0) == 20.0
    assert expected_over(80.0, 0.0, 100.0) == 0.0
    # Level with the bar: half the time over it, by 0.8 of a deviation on average.
    assert expected_over(100.0, 10.0, 100.0) == pytest.approx(10.0 / math.sqrt(2 * math.pi))
    # Far over it the chance of falling short hardly counts; far under, nothing is left.
    assert expected_over(200.0, 10.0, 100.0) == pytest.approx(100.0)
    assert expected_over(0.0, 10.0, 100.0) == pytest.approx(0.0, abs=1e-12)
    # More spread is worth more to a player under the bar.
    assert expected_over(90.0, 30.0, 100.0) > expected_over(90.0, 10.0, 100.0) > 0


def test_the_wire_holds_the_surprise_starters_that_no_bench_does() -> None:
    """Two teams, one defense and one back each, two bench spots that go to backs.
    Eight defenses within a few points of each other are left over and nobody benches
    one; the backs nobody rosters are far below the ones who start."""
    pool = [(DEF, 100.0 - n) for n in range(10)]
    pool += [(RB, points) for points in (250.0, 240.0, 200.0, 180.0, 80.0, 60.0, 50.0)]
    demand = Demand({RosterSlot.DEF: 2, RosterSlot.RB: 2}, bench=2, bench_shares={RB: 1.0})
    levels = replacement_levels(pool, demand, bench_filled=0)
    assert levels.points == {DEF: 98.0, RB: 200.0}
    assert levels.waiver == {DEF: 98.0, RB: 80.0}
    assert levels.spread == {DEF: OUTCOME_SPREAD[DEF], RB: OUTCOME_SPREAD[RB]}
    # Every defense that ends above the bar is on the wire: no bench holds one.
    assert levels.wire_access[DEF] == 1.0

    def rises(points: float) -> float:
        z = (points - 200.0) / (OUTCOME_SPREAD[RB] * points)
        return 0.5 * (1 + math.erf(z / math.sqrt(2)))

    # The two backs the open bench spots take against the three left free, who would
    # need the season of their lives.
    free = rises(80.0) + rises(60.0) + rises(50.0)
    to_bench = rises(200.0) + rises(180.0)
    assert levels.wire_access[RB] == pytest.approx(free / (free + to_bench))
    assert levels.wire_access[RB] < 0.01
    # Benches already filled hold surprise starters too: an even chance each.
    later = replacement_levels(pool, demand, bench_filled=2)
    assert later.wire_access[RB] == pytest.approx(free / (free + to_bench + 0.5 * 2))
    assert later.wire_access[DEF] == 1.0
    # The caller's own spread, and a position it leaves out.
    sure = replacement_levels(pool, demand, bench_filled=0, spread={DEF: 0.0})
    assert sure.wire_access == {DEF: 0.0}  # nobody under the bar ends over it
    # Without the filled bench spots there is nothing to say, as before.
    bare = replacement_levels(pool, demand)
    assert (bare.wire_access, bare.spread) == ({}, {})
    for bad in (-1, 10_001):
        with pytest.raises(ValueError, match="bench_filled"):
            replacement_levels(pool, demand, bench_filled=bad)


def test_the_measured_spread_covers_every_drafted_position() -> None:
    assert set(OUTCOME_SPREAD) == {QB, RB, WR, TE, K, DEF}
    assert all(0.1 < share < 0.7 for share in OUTCOME_SPREAD.values())


# --------------------------------------- edges that mutation testing found unchecked


def test_a_one_quarterback_lineup_benches_only_quarterbacks() -> None:
    assert bench_shares(RosterRequirements.from_slot_list([RosterSlot.QB])) == {QB: 1.0}


def test_demand_for_one_team_with_no_bench() -> None:
    roster = RosterRequirements.from_slot_list([RosterSlot.QB, RosterSlot.RB])
    demand = Demand.before_the_draft(roster, teams=1)
    assert (demand.slots, demand.bench) == ({RosterSlot.QB: 1, RosterSlot.RB: 1}, 0)


def test_a_demand_at_the_edges_of_sense_is_still_read() -> None:
    assert Demand({RosterSlot.QB: 0}).total == 0
    assert Demand({}, bench=1, bench_shares={QB: 0.0}).bench_shares == {QB: 0.0}
    assert Demand({RosterSlot.RB: 1}, bench=MAX_SLOTS - 1).total == 1
    pool = [(RB, 100.0), (RB, 50.0)]
    levels = replacement_levels(pool, Demand({RosterSlot.RB: 1}), bench_filled=MAX_SLOTS)
    assert levels.points == {RB: 50.0}


def test_a_small_spread_still_counts_as_a_chance() -> None:
    # Level with the bar: any spread above none is worth something.
    assert expected_over(100.0, 0.5, 100.0) == pytest.approx(0.5 / math.sqrt(2 * math.pi))
