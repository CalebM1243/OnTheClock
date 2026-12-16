"""The keeper calculator on a made-up league (nothing here is a real league).

Ten teams, a lineup of QB, two RB, two WR, TE, one flex and five bench spots; thirty
players at each position, each position's points falling by a fixed step, and the ADP
list in order of points.
"""

from __future__ import annotations

import time

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.recommend.keepers import (
    KeeperCandidate,
    KeeperError,
    KeeperSettings,
    chance_there,
    expected_best,
    pick_number,
    plan_auction,
    plan_snake,
)
from ontheclock.valuation.value import Baseline

ROSTER = RosterRequirements(
    slots={
        RosterSlot.QB: 1,
        RosterSlot.RB: 2,
        RosterSlot.WR: 2,
        RosterSlot.TE: 1,
        RosterSlot.FLEX: 1,
        RosterSlot.BENCH: 5,
    }
)
TOP = {Position.QB: 380.0, Position.RB: 300.0, Position.WR: 290.0, Position.TE: 200.0}
STEP = {Position.QB: 12.0, Position.RB: 10.0, Position.WR: 8.0, Position.TE: 9.0}


def _league() -> tuple[list[Baseline], dict[str, float]]:
    baselines = [
        Baseline(
            player_id=f"sleeper:{pos.value}{i}",
            name=f"{pos.value}{i}",
            position=pos,
            points=TOP[pos] - STEP[pos] * i,
        )
        for pos in TOP
        for i in range(30)
    ]
    ordered = sorted(baselines, key=lambda b: (-b.points, b.player_id))
    return baselines, {b.player_id: float(n + 1) for n, b in enumerate(ordered)}


def _c(name: str, round_no: int | None = None, price: int | None = None) -> KeeperCandidate:
    return KeeperCandidate(player_id=f"sleeper:{name}", round=round_no, price=price)


def _snake(candidates: list[KeeperCandidate], **kwargs: object):
    baselines, places = _league()
    args: dict[str, object] = {"teams": 10, "rounds": 14, "slot": 4, "places": places}
    args.update(kwargs)
    return plan_snake(candidates, baselines, ROSTER, **args)  # type: ignore[arg-type]


# ----------------------------------------------------------------------- the odds


def test_pick_number_snakes() -> None:
    assert [pick_number(r, 10, 4) for r in (1, 2, 3)] == [4, 17, 24]
    assert pick_number(2, 10, None) == 15


def test_chance_there_falls_as_the_pick_passes_his_place() -> None:
    settings = KeeperSettings()
    chances = [chance_there(30.0, pick, settings) for pick in (10, 25, 30, 35, 60)]
    assert chances == sorted(chances, reverse=True)
    assert chances[0] > 0.99
    assert chances[-1] < 0.01
    assert chance_there(None, 5, settings) == 1.0


def test_expected_best_counts_the_best_who_is_there() -> None:
    assert expected_best([(100.0, 1.0), (90.0, 1.0)]) == 100.0
    assert expected_best([(100.0, 0.5), (60.0, 1.0)]) == pytest.approx(50 + 30)
    assert expected_best([(100.0, 0.0)]) == 0.0
    assert expected_best([(-5.0, 1.0)]) == 0.0


# ------------------------------------------------------------------------- snake


def test_a_player_who_would_not_last_has_a_surplus_and_a_sure_one_has_none() -> None:
    plan = _snake([_c("RB3", 8), _c("TE9", 3)])
    by_id = {o.player_id: o for o in plan.options}
    assert by_id["sleeper:RB3"].surplus > 50
    assert by_id["sleeper:RB3"].chance_there is not None
    assert by_id["sleeper:RB3"].chance_there < 0.05
    assert by_id["sleeper:TE9"].surplus < 0
    assert by_id["sleeper:TE9"].chance_there == pytest.approx(1.0, abs=0.01)
    assert plan.options[0].player_id == "sleeper:RB3"
    assert plan.unit == "points"


def test_keeping_at_the_round_he_goes_is_worth_less_than_a_round_later() -> None:
    early = _snake([_c("RB2", 3)]).options[0]
    late = _snake([_c("RB2", 7)]).options[0]
    assert late.surplus > early.surplus
    assert late.pick_no == pick_number(7, 10, 4)


def test_a_second_passer_adds_less_kept_together_than_alone() -> None:
    # One quarterback starts: the second is a bench player once the first is kept.
    plan = _snake([_c("QB0", 9), _c("QB1", 10)], slot=None)
    by_id = {o.player_id: o for o in plan.options}
    assert set(plan.best.players) == {"sleeper:QB0", "sleeper:QB1"}
    alone = by_id["sleeper:QB1"].surplus + by_id["sleeper:QB0"].surplus
    assert plan.best.gain < alone
    assert by_id["sleeper:QB1"].gain < by_id["sleeper:QB1"].surplus


def test_a_bad_deal_is_not_kept_and_the_best_set_can_be_empty() -> None:
    plan = _snake([_c("TE9", 3), _c("WR20", 2)])
    assert plan.best.players == ()
    assert plan.best.gain == 0.0
    assert not any(o.keep for o in plan.options)


def test_two_keepers_in_one_round_are_never_kept_together() -> None:
    plan = _snake([_c("RB3", 8), _c("WR5", 8)])
    assert len(plan.best.players) == 1
    assert all(len(s.players) == 1 for s in plan.others)


def test_max_keepers_limits_the_set() -> None:
    names = [("RB3", 8), ("WR6", 9), ("RB6", 10), ("QB3", 11)]
    plan = _snake([_c(n, r) for n, r in names], settings=KeeperSettings(max_keepers=2))
    assert len(plan.best.players) <= 2
    wide = _snake([_c(n, r) for n, r in names], settings=KeeperSettings(max_keepers=4))
    assert wide.best.gain >= plan.best.gain


def test_gains_of_the_best_set_add_up_to_less_than_or_equal_the_set() -> None:
    plan = _snake([_c("RB3", 8), _c("WR6", 9), _c("TE2", 12)])
    kept = [o for o in plan.options if o.keep]
    assert kept
    # a player's gain is what the set loses without him: never more than the set's
    assert all(0 < o.gain <= plan.best.gain + 1e-9 for o in kept)


def test_unknown_players_and_missing_rounds_are_left_out_with_a_reason() -> None:
    plan = _snake([_c("RB3", 8), _c("ZZ99", 4), _c("WR6"), _c("RB3", 8), _c("QB2", 30)])
    assert [o.player_id for o in plan.options] == ["sleeper:RB3"]
    reasons = " ".join(plan.left_out)
    assert "ZZ99: no projection" in reasons
    assert "WR6: no round" in reasons
    assert "RB3: listed twice" in reasons
    assert "QB2: no round" in reasons


def test_errors() -> None:
    with pytest.raises(KeeperError):
        _snake([_c("RB3")])
    with pytest.raises(KeeperError):
        _snake([_c("RB3", 8)], teams=1)
    with pytest.raises(KeeperError):
        _snake([_c("RB3", 8)], slot=11)
    with pytest.raises(ValueError, match="max_keepers"):
        KeeperSettings(max_keepers=0)
    with pytest.raises(ValueError, match="odds_base"):
        KeeperSettings(odds_base=0)


def test_no_adp_list_treats_everyone_as_sure_to_last() -> None:
    plan = _snake([_c("RB3", 8)], places={})
    assert plan.options[0].chance_there == 1.0
    assert plan.options[0].surplus <= 0


def test_the_slot_changes_the_pick_not_the_player() -> None:
    first = _snake([_c("RB3", 2)], slot=1).options[0]
    last = _snake([_c("RB3", 2)], slot=10).options[0]
    assert first.pick_no == 20  # slot 1, round 2 of a ten-team snake
    assert last.pick_no == 11
    assert first.value == last.value


def test_sixteen_candidates_finish_quickly() -> None:
    names = [
        (f"{pos}{i}", 2 + n % 12)
        for n, (pos, i) in enumerate(
            [(p, i) for p in ("RB", "WR", "QB", "TE") for i in (2, 4, 6, 8)]
        )
    ]
    started = time.monotonic()
    plan = _snake([_c(n, r) for n, r in names], settings=KeeperSettings(max_keepers=4))
    assert time.monotonic() - started < 20
    assert len(plan.options) == 16


# ------------------------------------------------------------------------ auction


def _auction(candidates: list[KeeperCandidate], **kwargs: object):
    baselines, places = _league()
    args: dict[str, object] = {"teams": 10, "budget": 200, "places": places}
    args.update(kwargs)
    return plan_auction(candidates, baselines, ROSTER, **args)  # type: ignore[arg-type]


def test_auction_cheap_stars_have_a_surplus_and_dear_ones_do_not() -> None:
    plan = _auction([_c("RB0", price=10), _c("WR0", price=90), _c("TE9", price=15)])
    by_id = {o.player_id: o for o in plan.options}
    assert plan.unit == "dollars"
    assert by_id["sleeper:RB0"].surplus > 20
    assert by_id["sleeper:WR0"].surplus < by_id["sleeper:RB0"].surplus
    assert by_id["sleeper:TE9"].surplus < 0
    assert "sleeper:RB0" in plan.best.players
    assert "sleeper:TE9" not in plan.best.players


def test_auction_set_must_leave_a_dollar_for_every_other_spot() -> None:
    # 14 roster spots: $200 less 13 is the most one keeper can cost.
    plan = _auction([_c("RB0", price=190), _c("WR0", price=150)])
    assert plan.best.players == ()
    dear = _auction([_c("RB0", price=150)], budget=160)
    assert dear.best.players == ()


def test_auction_second_quarterback_is_worth_less_than_the_first() -> None:
    plan = _auction([_c("QB0", price=5), _c("QB1", price=5)])
    by_id = {o.player_id: o for o in plan.options}
    assert by_id["sleeper:QB0"].surplus > 0
    best = plan.best
    if len(best.players) == 2:
        # kept together, the second adds less than he would alone
        assert best.gain < by_id["sleeper:QB0"].surplus + by_id["sleeper:QB1"].surplus


def test_auction_needs_prices_and_a_sane_budget() -> None:
    with pytest.raises(KeeperError):
        _auction([_c("RB0", 3)])
    with pytest.raises(KeeperError):
        _auction([_c("RB0", price=5)], budget=0)
    plan = _auction([_c("RB0", price=5), _c("WR0")])
    assert any("WR0: no price" in reason for reason in plan.left_out)
