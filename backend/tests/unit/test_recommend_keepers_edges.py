"""The keeper calculator's limits, boundaries and exact sums (same made-up league as
``test_recommend_keepers``)."""

from __future__ import annotations

import math
from typing import cast

import pytest
from pydantic import ValidationError

from ontheclock.domain.enums import Position
from ontheclock.recommend import keepers
from ontheclock.recommend.keepers import (
    MAX_BUDGET,
    MAX_KEEPERS,
    MAX_ROUNDS,
    MAX_TEAMS,
    POOL,
    KeeperCandidate,
    KeeperError,
    KeeperPlan,
    KeeperSettings,
    expected_best,
    team_values,
)
from ontheclock.valuation.value import Baseline
from tests.unit.test_recommend_keepers import ROSTER, _auction, _c, _league, _snake

# ------------------------------------------------------------------ the limits


def test_league_size_limits_are_inclusive() -> None:
    assert MAX_TEAMS == 20
    assert _snake([_c("RB3", 8)], teams=20, slot=20).options
    with pytest.raises(KeeperError, match=r"teams must be 2\.\.20"):
        _snake([_c("RB3", 8)], teams=21, slot=1)


def test_round_count_limits_are_inclusive() -> None:
    assert MAX_ROUNDS == 40
    assert _snake([_c("RB3", 1)], rounds=1).options[0].round == 1
    assert _snake([_c("RB3", 40)], rounds=40).options[0].round == 40
    for rounds in (0, 41):
        with pytest.raises(KeeperError, match=r"rounds must be 1\.\.40"):
            _snake([_c("RB3", 1)], rounds=rounds)


def test_auction_budget_limits_are_inclusive() -> None:
    assert MAX_BUDGET == 1000
    assert _auction([_c("QB0", price=5)], budget=MAX_BUDGET).options
    with pytest.raises(KeeperError, match=r"budget must be 1\.\.1000"):
        _auction([_c("QB0", price=5)], budget=MAX_BUDGET + 1)


def test_a_one_dollar_budget_leaves_no_money_to_share() -> None:
    # $1 less 12 spots is below nothing: every player is worth the $1 floor.
    plan = _auction([_c("QB0", price=5), _c("RB0", price=0)], budget=1)
    assert [o.alternative for o in plan.options] == [1.0, 1.0]
    by_id = {o.player_id: o for o in plan.options}
    assert by_id["sleeper:RB0"].surplus == 1.0
    assert by_id["sleeper:QB0"].surplus == -4.0


def test_keeper_settings_limits() -> None:
    assert MAX_KEEPERS == 6
    assert KeeperSettings(max_keepers=1).max_keepers == 1
    assert KeeperSettings(max_keepers=6).max_keepers == 6
    with pytest.raises(ValueError, match=r"max_keepers must be 1\.\.6"):
        KeeperSettings(max_keepers=7)
    with pytest.raises(ValueError, match="worth_base"):
        KeeperSettings(worth_base=math.nan)
    with pytest.raises(ValueError, match="worth_base"):
        KeeperSettings(worth_base=math.inf)
    assert KeeperSettings(pool=10).pool == 10
    with pytest.raises(ValueError, match="pool must be at least 10"):
        KeeperSettings(pool=9)


def test_candidate_fields_are_checked() -> None:
    assert KeeperCandidate(player_id="x").player_id == "x"
    assert KeeperCandidate(player_id="x" * 64).player_id == "x" * 64
    with pytest.raises(ValidationError):
        KeeperCandidate(player_id="")
    with pytest.raises(ValidationError):
        KeeperCandidate(player_id="x" * 65)
    assert KeeperCandidate(player_id="x", round=1).round == 1
    assert KeeperCandidate(player_id="x", round=MAX_ROUNDS).round == MAX_ROUNDS
    for bad_round in (0, MAX_ROUNDS + 1):
        with pytest.raises(ValidationError):
            KeeperCandidate(player_id="x", round=bad_round)
    assert KeeperCandidate(player_id="x", price=0).price == 0
    assert KeeperCandidate(player_id="x", price=MAX_BUDGET).price == MAX_BUDGET
    for bad_price in (-1, MAX_BUDGET + 1):
        with pytest.raises(ValidationError):
            KeeperCandidate(player_id="x", price=bad_price)


def test_three_keepers_by_default() -> None:
    names = [("RB3", 8), ("WR6", 9), ("RB6", 10), ("QB3", 11), ("TE2", 12)]
    plan = _snake([_c(n, r) for n, r in names])
    assert len(plan.best.players) == 3
    assert all(len(s.players) <= 3 for s in plan.others)


def test_team_values_cover_the_pool_of_best_players() -> None:
    assert POOL == 300
    baselines = [
        Baseline(
            player_id=f"sleeper:{pos.value}{i}",
            name=f"{pos.value}{i}",
            position=pos,
            points=400.0 - i,
        )
        for pos in (Position.QB, Position.RB, Position.WR, Position.TE)
        for i in range(100)
    ]
    values = team_values(baselines, ROSTER, 10)
    assert len(values) == POOL
    assert len(team_values(baselines, ROSTER, 10, KeeperSettings(pool=20))) == 20


# --------------------------------------------------------------- expected best


def test_expected_best_counts_a_player_worth_under_a_point() -> None:
    assert expected_best([(0.5, 1.0)]) == 0.5
    assert expected_best([(10.0, 0.5), (0.5, 1.0)]) == pytest.approx(5.0 + 0.25)


# ------------------------------------------------------------- exact plan values


def test_snake_plan_is_pinned() -> None:
    # RB3 and WR6 fill different slots: kept together, each adds what he adds alone,
    # so each one's gain is the set's gain less the other's alone.
    plan = _snake([_c("RB3", 8), _c("WR6", 9)])
    by_id = {o.player_id: o for o in plan.options}
    assert plan.best.players == ("sleeper:RB3", "sleeper:WR6")
    assert plan.best.gain == pytest.approx(254.21, abs=0.01)
    rb, wr = by_id["sleeper:RB3"], by_id["sleeper:WR6"]
    assert (rb.value, rb.alternative, rb.surplus, rb.pick_no) == (190.0, 47.89, 142.11, 77)
    assert (wr.value, wr.alternative, wr.surplus, wr.pick_no) == (152.0, 39.9, 112.1, 84)
    alone_rb = _snake([_c("RB3", 8)]).best.gain
    alone_wr = _snake([_c("WR6", 9)]).best.gain
    assert rb.gain == pytest.approx(plan.best.gain - alone_wr, abs=0.02)
    assert wr.gain == pytest.approx(plan.best.gain - alone_rb, abs=0.02)
    assert plan.replacement == {
        Position.QB: 260.0,
        Position.RB: 80.0,
        Position.WR: 90.0,
        Position.TE: 83.0,
    }


def test_a_second_passer_kept_with_the_first_is_pinned() -> None:
    # One quarterback starts: kept together, the second is worth only his bench share.
    plan = _snake([_c("QB0", 13), _c("QB1", 14)], slot=None)
    by_id = {o.player_id: o for o in plan.options}
    assert plan.best.players == ("sleeper:QB0", "sleeper:QB1")
    assert plan.best.gain == pytest.approx(137.71, abs=0.01)
    assert (by_id["sleeper:QB0"].value, by_id["sleeper:QB1"].value) == (120.0, 108.0)
    assert by_id["sleeper:QB0"].gain == pytest.approx(35.07, abs=0.01)
    assert by_id["sleeper:QB1"].gain == pytest.approx(25.9, abs=0.01)


def test_auction_gains_are_what_the_set_loses_without_each() -> None:
    plan = _auction([_c("QB0", price=5), _c("RB0", price=5)])
    by_id = {o.player_id: o for o in plan.options}
    assert plan.best.players == ("sleeper:QB0", "sleeper:RB0")
    assert plan.best.gain == pytest.approx(119.18, abs=0.01)
    assert by_id["sleeper:QB0"].gain == pytest.approx(68.16, abs=0.01)
    assert by_id["sleeper:RB0"].gain == pytest.approx(51.02, abs=0.01)
    assert all(o.keep for o in plan.options)


def test_auction_keep_flag_marks_only_the_best_set() -> None:
    plan = _auction([_c("QB0", price=5), _c("TE9", price=15)])
    by_id = {o.player_id: o for o in plan.options}
    assert plan.best.players == ("sleeper:QB0",)
    assert by_id["sleeper:QB0"].keep is True
    assert by_id["sleeper:TE9"].keep is False
    assert by_id["sleeper:TE9"].gain == 0.0


def test_a_free_keeper_saves_his_whole_price() -> None:
    # Price $0: his surplus is everything the room would pay.
    option = _auction([_c("QB0", price=0)]).options[0]
    assert option.price == 0
    assert option.surplus == option.alternative == pytest.approx(73.16, abs=0.01)


def _unlisted(name: str) -> dict[str, float]:
    return {k: v for k, v in _league()[1].items() if k != f"sleeper:{name}"}


def test_a_keeper_who_saves_nothing_is_not_kept() -> None:
    # Unlisted: worth $1 to the room, and he costs $1. Keeping him gains exactly 0.
    plan = _auction([_c("TE29", price=1)], places=_unlisted("TE29"))
    assert plan.options[0].surplus == 0.0
    assert plan.best.players == ()
    assert plan.others == ()


def test_a_keeper_who_saves_one_dollar_is_kept() -> None:
    plan = _auction([_c("TE29", price=0)], places=_unlisted("TE29"))
    assert plan.best.players == ("sleeper:TE29",)
    assert plan.best.gain == 1.0


def _decimals(plan: KeeperPlan, fields: dict[str, int]) -> None:
    for option in plan.options:
        for name, places in fields.items():
            value = getattr(option, name)
            assert value == round(value, places), (option.player_id, name, value)
    for one in (plan.best, *plan.others):
        assert one.gain == round(one.gain, 2)


def test_numbers_are_rounded_for_display() -> None:
    # Points to a tenth, everything else to a cent (chances to a thousandth). Fractional
    # projections make every unrounded number run to many decimals.
    baselines, places = _league()
    odd = [b.model_copy(update={"points": b.points + 0.0137 * n}) for n, b in enumerate(baselines)]
    fields = {"points": 1, "value": 2, "alternative": 2, "surplus": 2, "gain": 2}
    # WR2 at round 3 (pick 24, his ADP place 22) may or may not last.
    cands = [_c("RB3", 8), _c("WR6", 9), _c("QB1", 10), _c("WR2", 3)]
    snake = keepers.plan_snake(cands, odd, ROSTER, teams=10, rounds=14, slot=4, places=places)
    _decimals(snake, {**fields, "chance_there": 3})
    assert any(o.points != round(o.points) for o in snake.options)
    assert any(0.01 < (o.chance_there or 0) < 0.99 for o in snake.options)
    priced = [_c("RB3", price=4), _c("WR6", price=3), _c("QB1", price=2)]
    auction = keepers.plan_auction(priced, odd, ROSTER, teams=10, budget=200, places=places)
    _decimals(auction, fields)


# ------------------------------------------------------------ the auction sets


class _FakeBoard:
    """A board with made-up team strengths for each kept set."""

    def __init__(self, strengths: dict[frozenset[str], float]) -> None:
        self.table = strengths
        self.solo = {next(iter(k)): v for k, v in strengths.items() if len(k) == 1}

    def strength(self, keep: object) -> float:
        return self.table[frozenset(cast("list[str]", list(keep)))]  # type: ignore[call-overload]


def _sets(
    strengths: dict[frozenset[str], float],
    price: dict[str, int],
    surplus: dict[str, float],
    *,
    spots: int = 12,
    budget: int = 200,
    settings: KeeperSettings | None = None,
) -> dict[tuple[str, ...], float]:
    board = cast("keepers._Board", _FakeBoard(strengths))
    return keepers._auction_sets(
        list(price), price, surplus, board, spots, budget, settings or KeeperSettings()
    )


def _f(*keys: str) -> frozenset[str]:
    return frozenset(keys)


def test_auction_set_counts_each_surplus_for_the_strength_still_used() -> None:
    strengths = {_f(): 0.0, _f("a"): 100.0, _f("b"): 80.0, _f("a", "b"): 120.0}
    gains = _sets(strengths, {"a": 5, "b": 5}, {"a": 10.0, "b": 0.5})
    assert gains[("a",)] == 10.0
    assert gains[("b",)] == 0.5
    # a: (120 - 80) / 100 = 0.4 of 10; b: (120 - 100) / 80 = 0.25 of 0.5.
    assert gains[("a", "b")] == pytest.approx(4.0 + 0.125)


def test_auction_set_counts_a_loss_in_full_and_a_tiny_player_by_his_use() -> None:
    strengths = {
        _f(): 0.0,
        _f("a"): 100.0,
        _f("c"): 0.5,
        _f("d"): 40.0,
        _f("a", "c"): 100.25,
        _f("a", "d"): 120.0,
        _f("c", "d"): 40.5,
        _f("a", "c", "d"): 120.25,
    }
    gains = _sets(strengths, {"a": 1, "c": 1, "d": 1}, {"a": 10.0, "c": 4.0, "d": -3.0})
    # c adds 0.25 of his 0.5 next to a: half his surplus (a keeps 99.75 of his 100).
    assert gains[("a", "c")] == pytest.approx(10.0 * 0.9975 + 4.0 * 0.5)
    # d's loss counts in full, whatever share of him the lineup uses.
    assert gains[("a", "d")] == pytest.approx(10.0 * (120 - 40) / 100 - 3.0)


def test_auction_set_with_a_worthless_player_counts_his_surplus_whole() -> None:
    strengths = {_f(): 0.0, _f("a"): 100.0, _f("z"): 0.0, _f("a", "z"): 100.0}
    gains = _sets(strengths, {"a": 1, "z": 0}, {"a": 10.0, "z": 1.0})
    assert gains[("a", "z")] == pytest.approx(11.0)


def test_auction_set_must_leave_exactly_a_dollar_for_each_other_spot() -> None:
    strengths = {_f(): 0.0, _f("a"): 100.0, _f("b"): 80.0, _f("a", "b"): 180.0}
    # $20 and 12 spots: one keeper may cost $9 (11 others at $1), two $10 together.
    gains = _sets(strengths, {"a": 9, "b": 1}, {"a": 1.0, "b": 1.0}, budget=20)
    assert set(gains) == {("a",), ("b",), ("a", "b")}
    gains = _sets(strengths, {"a": 10, "b": 1}, {"a": 1.0, "b": 1.0}, budget=20)
    assert set(gains) == {("b",)}


def test_auction_sets_are_at_most_three_by_default() -> None:
    names = ["a", "b", "c", "d"]
    strengths: dict[frozenset[str], float] = {}
    for mask in range(16):
        keep = frozenset(n for i, n in enumerate(names) if mask >> i & 1)
        strengths[keep] = 10.0 * len(keep)
    gains = _sets(strengths, dict.fromkeys(names, 1), dict.fromkeys(names, 1.0))
    assert max(len(k) for k in gains) == 3
    assert len(gains) == 4 + 6 + 4
