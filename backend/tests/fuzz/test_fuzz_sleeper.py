"""Property tests: Sleeper data, from Sleeper itself or fed by the extension, either maps
to a board or fails with an error the source handles. Any other exception would escape
the poll loop and end the draft's live stream."""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from typing import Any

import pytest
from hypothesis import event, given, settings
from hypothesis import strategies as st

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper.mapping import build_context, map_block, map_pick
from ontheclock.adapters.sleeper.schemas import (
    SleeperDraft,
    SleeperLeague,
    SleeperPick,
    SleeperRoster,
    SleeperTradedPick,
    SleeperUser,
)
from ontheclock.domain.events import PickMade
from ontheclock.engine import DraftEngine
from tests.conftest import load_sleeper
from tests.fuzz.strategies import examples
from tests.fuzz.test_fuzz_engine import check_invariants

NOW = datetime(2027, 8, 28, 19, 0, tzinfo=UTC)
HANDLED = (ValueError, KeyError, UnexpectedPayloadError)
"""What the Sleeper source turns into "the board is missing this" (pydantic's
ValidationError is a ValueError)."""

SCENARIOS = ["league_auction", "league_snake_3rr", "mock_linear", "mock_real_10x15"]

odd_values = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(-5, 40),
    st.integers(-(2**63), 2**63),
    st.floats(allow_nan=True, allow_infinity=True),
    st.sampled_from(["", " ", "12", "1.5", "abc", "0", "-1", "1e400", "nan"]),
    st.just([]),
    st.just({}),
    st.dictionaries(
        st.sampled_from(["1", "2", "x", "13"]), st.none() | st.integers(-1, 14), max_size=4
    ),
)


def mutate(payload: Any, data: st.DataObject, depth: int = 0) -> Any:
    """``payload`` with a few fields (at any depth) set to odd values or dropped."""
    if isinstance(payload, dict) and payload:
        out = dict(payload)
        for key in data.draw(st.lists(st.sampled_from(sorted(out)), max_size=3, unique=True)):
            choice = data.draw(st.sampled_from(["odd", "drop", "deeper"]))
            if choice == "odd":
                out[key] = data.draw(odd_values)
            elif choice == "drop":
                del out[key]
            elif depth < 3:
                out[key] = mutate(out[key], data, depth + 1)
        return out
    if isinstance(payload, list) and payload:
        out_list = list(payload)
        index = data.draw(st.integers(0, len(out_list) - 1))
        out_list[index] = mutate(out_list[index], data, depth + 1)
        return out_list
    return payload


def _load(scenario: str, name: str) -> Any:
    try:
        return load_sleeper(scenario, name)
    except FileNotFoundError:
        return None


@settings(max_examples=examples(600))
@given(scenario=st.sampled_from(SCENARIOS), data=st.data())
def test_any_sleeper_payload_maps_or_fails_cleanly(scenario: str, data: st.DataObject) -> None:
    raw = {
        name: _load(scenario, name)
        for name in ("draft", "league", "users", "rosters", "traded_picks", "picks")
    }
    target = data.draw(st.sampled_from([k for k, v in raw.items() if v is not None]))
    raw[target] = mutate(copy.deepcopy(raw[target]), data)
    try:
        draft = SleeperDraft.model_validate(raw["draft"])
        kwargs: dict[str, Any] = {}
        if raw["league"] is not None:
            kwargs = {
                "league": SleeperLeague.model_validate(raw["league"]),
                "users": [SleeperUser.model_validate(u) for u in raw["users"] or []],
                "rosters": [SleeperRoster.model_validate(r) for r in raw["rosters"] or []],
                "traded_picks": [
                    SleeperTradedPick.model_validate(t) for t in raw["traded_picks"] or []
                ],
            }
        context = build_context(draft, **kwargs)
        map_block(draft)
    except HANDLED:
        event("refused")
        return
    event("mapped")
    engine = DraftEngine(context)
    for item in raw["picks"] or []:
        try:
            pick = map_pick(SleeperPick.model_validate(item), context, NOW)
        except HANDLED:
            continue
        engine.apply(PickMade(pick=pick))
    check_invariants(engine)


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_the_unmutated_fixtures_map(scenario: str) -> None:
    """The fuzz above starts from these: they must map, or it tests nothing."""
    draft = SleeperDraft.model_validate(load_sleeper(scenario, "draft"))
    context = build_context(draft)
    picks = [SleeperPick.model_validate(p) for p in load_sleeper(scenario, "picks")]
    assert picks
    assert all(map_pick(p, context, NOW).pick_no == p.pick_no for p in picks)
