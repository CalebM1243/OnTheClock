"""Property tests: the draft advice (snake, linear and auction) answers for any team on
any board the engine can hold, or says it can't, and never names a player who is gone.

The boards come from the engine fuzz: odd lineups (no bench, IDP only, superflex),
keepers, traded picks, undos, repeated players, overspent auction budgets."""

from __future__ import annotations

import math

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ontheclock.domain import DraftType
from ontheclock.engine import DraftEngine
from ontheclock.recommend.live import AdviceUnavailableError, advise_draft
from ontheclock.valuation.value import Baseline
from tests.fuzz.strategies import POOL, contexts, events_for, examples

BASELINES = [
    Baseline(
        player_id=p.player_key,
        name=p.name,
        position=p.position,
        points=float(300 - 4 * i) if i % 11 else -3.0,  # a few below zero
    )
    for i, p in enumerate(POOL)
    if i % 17 != 5  # a few players with no projection at all
]
ADP = {b.player_id: float(i + 1) for i, b in enumerate(BASELINES) if i % 7}


def _finite(value: float | None) -> bool:
    return value is None or math.isfinite(value)


# 7 to 8 s alone, 26 s on a CI runner with coverage: the 30 s default stopped batches (12-22).
@pytest.mark.timeout(120)
@settings(max_examples=examples(300))
@given(data=st.data())
def test_advice_answers_for_any_board(data: st.DataObject) -> None:
    context = data.draw(contexts())
    engine = DraftEngine(context, player_pool=POOL)
    engine.apply_all(data.draw(events_for(context, max_size=30)))
    taken = engine.taken_player_keys()
    for manager in engine.context.managers:
        try:
            advice = advise_draft(engine, manager.platform_id, BASELINES, adp=ADP)
        except AdviceUnavailableError:
            assert (
                not engine.has_pick_order or engine.context.settings.draft_type is DraftType.AUCTION
            )
            continue
        assert advice.manager_id == manager.platform_id
        assert all(_finite(v) for v in advice.replacement.values())
        if advice.auction is not None:
            auction = advice.auction
            assert auction.max_bid >= 0
            assert auction.budget_left >= auction.max_bid or auction.max_bid == 0
            for sold in auction.options + auction.nominate:
                assert sold.player_id not in taken
        else:
            for option in advice.advice.options:
                assert option.player_id not in taken
                assert _finite(option.value)
                assert _finite(option.team_value)
