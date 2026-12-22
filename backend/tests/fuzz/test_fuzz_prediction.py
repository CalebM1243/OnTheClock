"""Property tests: the live pick prediction answers for any team on any board the engine
can hold (odd lineups, keepers, traded picks, undos, repeated players), or says it
can't, and its chances are chances of players who are still there."""

from __future__ import annotations

import math

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from ontheclock.domain import DraftType, Position
from ontheclock.engine import DraftEngine
from ontheclock.prediction.adp import AdpEntry, AdpTable
from ontheclock.prediction.live import LivePredictor, PredictionUnavailableError
from tests.fuzz.strategies import POOL, contexts, events_for, examples
from tests.prediction_helpers import follower

TABLE = AdpTable(
    key="2027/std",
    drafts=50,
    entries=tuple(
        AdpEntry(
            player_id=p.platform_id,
            name=p.name,
            position=p.position or Position.WR,
            adp=float(i + 1),
            sd=3.0,
            drafted_share=1.0,
        )
        for i, p in enumerate(POOL)
    ),
)


@settings(max_examples=examples(120))
@given(data=st.data())
def test_prediction_answers_for_any_board(data: st.DataObject) -> None:
    context = data.draw(
        contexts(draft_type=data.draw(st.sampled_from([DraftType.SNAKE, DraftType.LINEAR])))
    )
    engine = DraftEngine(context, player_pool=POOL)
    engine.apply_all(data.draw(events_for(context, max_size=30)))
    live = LivePredictor(follower(8.0), TABLE, runs=60, team_range=None)
    taken = {key.removeprefix("sleeper:") for key in engine.taken_player_keys()}
    columns = set(engine.context.slot_to_manager_id.values())
    for manager in engine.context.managers:
        if manager.platform_id not in columns:
            continue  # the services refuse a team with no board column (KeyError)
        try:
            report = live.predict(engine, manager.platform_id, rng=np.random.default_rng(1))
        except PredictionUnavailableError:
            continue
        assert report.manager_id == manager.platform_id
        for odds in report.players:
            assert odds.player_id not in taken
            for chance in (odds.p_next, odds.p_following, odds.p_after):
                assert chance is None or (math.isfinite(chance) and 0 <= chance <= 1)
