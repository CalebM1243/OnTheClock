"""The rebuild memo (issue 373): carrying a draft's state forward gives what rebuilding
it from pick 1 gives, and anything that could change the answer rebuilds."""

from __future__ import annotations

import random
from typing import Any

import numpy as np
import pytest

from ontheclock.domain import DraftContext, DraftPick, Keeper, Position
from ontheclock.domain.events import PickMade, PicksInvalidated
from ontheclock.domain.models import RosterRequirements
from ontheclock.engine import DraftEngine
from ontheclock.prediction.adp import ListedPlayer, RoomList
from ontheclock.prediction.live import LivePredictor, LiveState, RebuildMemo
from ontheclock.prediction.synthetic import LINEUP
from tests.factories import make_context, make_pick, make_player
from tests.prediction_helpers import best_or_worst, follower, make_table, position_of

LINEUP_LIST = [slot for slot, count in LINEUP.items() for _ in range(count)]
TEAMS, ROUNDS = 4, 6
ARRAYS = (
    "available",
    "counts",
    "kept",
    "own_picks",
    "last_group",
    "run_length",
    "last_pick_of_group",
    "recent",
    "roster",
    "roster_len",
)


def context_for(**overrides: Any) -> DraftContext:
    return make_context(teams=TEAMS, rounds=ROUNDS, lineup=LINEUP_LIST, **overrides)


def limited(context: DraftContext, limit: int) -> DraftContext:
    roster = RosterRequirements.from_slot_list([*LINEUP_LIST], position_limits={Position.RB: limit})
    return context.model_copy(update={"roster": roster})


def predictor(**changes: Any) -> LivePredictor:
    kwargs: dict[str, Any] = {"runs": 50, "team_range": None} | changes
    model = kwargs.pop("model", MODEL)
    adp = kwargs.pop("adp", TABLE)
    return LivePredictor(model, adp, **kwargs)


MODEL = best_or_worst()
TABLE = make_table()


def pick(context: DraftContext, n: int, player_id: str, **kwargs: Any) -> DraftPick:
    return make_pick(context, n, make_player(player_id, position_of(player_id)), **kwargs)


def engine_with(context: DraftContext, players: list[str]) -> DraftEngine:
    engine = DraftEngine(context)
    for n, player_id in enumerate(players, start=1):
        engine.apply(PickMade(pick=pick(context, n, player_id)))
    return engine


PLAYERS = [f"p{i:03d}" for i in range(10)]


class Spy(LivePredictor):
    rebuilt = 0

    def rebuild(self, *args: Any, **kwargs: Any) -> LiveState:
        self.rebuilt += 1
        return super().rebuild(*args, **kwargs)


def spy(**changes: Any) -> Spy:
    made = predictor(**changes)
    made.__class__ = Spy
    return made  # type: ignore[return-value]


def assert_same(found: LiveState, expected: LiveState) -> None:
    for name in ARRAYS:
        assert np.array_equal(getattr(found.state, name), getattr(expected.state, name)), name
    assert found.state.picks_made == expected.state.picks_made
    assert np.array_equal(found.spec.limits, expected.spec.limits)  # type: ignore[arg-type]
    assert found.universe.player_ids == expected.universe.player_ids
    assert np.array_equal(found.universe.list_order, expected.universe.list_order)  # type: ignore[arg-type]
    assert found.unknown_players_drafted == expected.unknown_players_drafted
    assert found.log_posteriors.keys() == expected.log_posteriors.keys()
    for team, belief in expected.log_posteriors.items():
        assert np.array_equal(found.log_posteriors[team], belief), team


def held(memo: RebuildMemo) -> LiveState:
    assert memo._held is not None
    return memo._held.live


def look(live: LivePredictor, engine: DraftEngine, memo: RebuildMemo, **kwargs: Any) -> None:
    """Predict with the memo, and check report and state against a fresh rebuild."""
    seed = 7
    found = live.predict(engine, "m1", rng=np.random.default_rng(seed), memo=memo, **kwargs)
    fresh = live.predict(engine, "m1", rng=np.random.default_rng(seed), **kwargs)
    assert found == fresh
    assert_same(
        held(memo),
        LivePredictor.rebuild(live, engine, kwargs.get("priors"), kwargs.get("room_list")),
    )


def test_new_picks_are_added_without_a_rebuild_and_nothing_stored_changes() -> None:
    context = context_for()
    live, memo = spy(), RebuildMemo()
    engine = engine_with(context, PLAYERS[:3])
    live.predict(engine, "m1", memo=memo)
    before = held(memo)
    snapshot = {name: getattr(before.state, name).copy() for name in ARRAYS}
    beliefs = {team: belief.copy() for team, belief in before.log_posteriors.items()}
    for n in range(4, 8):
        engine.apply(PickMade(pick=pick(context, n, PLAYERS[n - 1])))
        live.predict(engine, "m1", memo=memo)
    live.predict(engine, "m1", memo=memo)  # (no new pick at all)
    assert live.rebuilt == 1
    assert_same(held(memo), predictor().rebuild(engine))
    for name in ARRAYS:
        assert np.array_equal(getattr(before.state, name), snapshot[name]), name
    for team, belief in beliefs.items():
        assert np.array_equal(before.log_posteriors[team], belief)


def with_pick(context: DraftContext, n: int, made: DraftPick) -> DraftEngine:
    """The draft of ``PLAYERS[:7]`` with pick ``n`` replaced by ``made``."""
    engine = engine_with(context, PLAYERS[:7])
    engine.apply(PickMade(pick=made))
    return engine


def edits() -> dict[str, DraftEngine]:
    """Drafts that differ from ``PLAYERS[:7]`` in one earlier thing each."""
    context = context_for()
    old = pick(context, 3, PLAYERS[2])
    undone = engine_with(context, PLAYERS[:7])
    undone.apply(PicksInvalidated(from_pick_no=6))
    gap = engine_with(context, PLAYERS[:7])
    gap.apply(PicksInvalidated(from_pick_no=7))
    gap.apply(PickMade(pick=pick(context, 8, PLAYERS[6], manager_id=context.owner_of_pick(7))))
    moved = old.model_copy(update={"player": make_player(PLAYERS[2], Position.TE)})
    return {
        "an undo": undone,
        "a pick number": gap,
        "a team": with_pick(context, 3, pick(context, 3, PLAYERS[2], manager_id="m4")),
        "a player": with_pick(context, 3, pick(context, 3, "p020")),
        "a position": with_pick(context, 3, moved),
        "the account flag": with_pick(
            context, 3, old.model_copy(update={"account_recorded": False})
        ),
        "a keeper flag": with_pick(context, 3, pick(context, 3, PLAYERS[2], is_keeper=True)),
        "the context": engine_with(context.model_copy(update={"season": "2026"}), PLAYERS[:7]),
    }


@pytest.mark.parametrize("what", edits())
def test_an_edit_behind_rebuilds(what: str) -> None:
    live, memo = spy(), RebuildMemo()
    look(live, engine_with(context_for(), PLAYERS[:7]), memo)
    live.rebuilt = 0
    engine = edits()[what]
    live.predict(engine, "m1", memo=memo)
    assert live.rebuilt == 1
    assert_same(held(memo), predictor().rebuild(engine))


def test_a_new_keeper_pick_rebuilds() -> None:
    """A rebuild seats every keeper before the first pick; carrying on could not."""
    context = context_for()
    live, memo = spy(), RebuildMemo()
    engine = engine_with(context, PLAYERS[:5])
    look(live, engine, memo)
    live.rebuilt = 0
    engine.apply(PickMade(pick=pick(context, 9, "p030", is_keeper=True)))
    live.predict(engine, "m1", memo=memo)
    assert live.rebuilt == 1
    assert_same(held(memo), predictor().rebuild(engine))


def test_a_limit_broken_by_a_new_pick_rebuilds() -> None:
    context = limited(context_for(), 1)
    live, memo = spy(), RebuildMemo()
    engine = engine_with(context, ["p000"])  # m1's running back
    look(live, engine, memo)
    assert held(memo).spec.limits is not None
    live.rebuilt = 0
    engine.apply(PickMade(pick=pick(context, 8, "p006")))  # and a second one
    live.predict(engine, "m1", memo=memo)
    assert live.rebuilt == 1
    assert held(memo).spec.limits is None
    assert_same(held(memo), predictor().rebuild(engine))


LISTED = RoomList(
    [
        ListedPlayer(player_id=f"p{i:03d}", name=f"P{i}", position=Position.WR, place=40.0 - i)
        for i in range(40)
    ]
)


@pytest.mark.parametrize(
    ("changed", "arguments"),
    [
        ({"model": follower(8.0)}, {}),
        ({"adp": make_table(key="2027/ppr")}, {}),
        ({"max_rounds": 31}, {}),  # (the default is 30)
        ({"team_range": (2, 20)}, {}),
        ({}, {"priors": {"m2": np.log([0.9, 0.1])}}),
        ({}, {"room_list": LISTED}),
        ({}, {"room_list": {"p001": 1.0, "p000": 2.0}}),
    ],
    ids=["model", "table", "rounds", "league sizes", "priors", "room list", "plain list"],
)
def test_something_else_to_read_the_draft_by_rebuilds(
    changed: dict[str, Any], arguments: dict[str, Any]
) -> None:
    engine = engine_with(context_for(), PLAYERS[:7])
    memo = RebuildMemo()
    spy().predict(engine, "m1", memo=memo)
    live = spy(**changed)
    live.predict(engine, "m1", memo=memo, **arguments)
    assert live.rebuilt == 1
    # and then the same again is carried forward
    live.predict(engine, "m1", memo=memo, **arguments)
    assert live.rebuilt == 1
    look(live, engine, memo, **arguments)


@pytest.mark.parametrize("seed", range(40))
def test_random_drafts(seed: int) -> None:
    """Picks, undos, edits, keepers, priors, a room list and broken limits, in any order."""
    chance = random.Random(seed)  # noqa: S311 - a repeatable test
    context = context_for(
        keepers=(
            Keeper(manager_id="m2", player_platform_id="p011", round=chance.choice([3, None])),
        )
        if seed % 3 == 0
        else ()
    )
    if seed % 2 == 0:
        context = limited(context, 2)
    engine = DraftEngine(context)
    live, memo = spy(), RebuildMemo()
    kwargs: dict[str, Any] = {}
    steps = carried = 0
    for _ in range(14):
        made = {p.pick_no for p in engine.picks}
        action = chance.choices(
            ["pick", "undo", "edit", "priors", "list", "keeper"], [10, 2, 2, 1, 1, 1]
        )[0]
        free = [
            f"p{i:03d}"
            for i in range(40)
            if f"p{i:03d}" not in {p.player.platform_id for p in engine.picks}
        ]
        if action == "undo" and made:
            engine.apply(PicksInvalidated(from_pick_no=chance.choice(sorted(made))))
        elif action == "edit" and made:
            engine.apply(
                PickMade(pick=pick(context, chance.choice(sorted(made)), chance.choice(free)))
            )
        elif action == "priors":
            share = chance.random()
            kwargs["priors"] = {"m3": np.log([share, 1 - share])}
        elif action == "list":
            kwargs["room_list"] = LISTED
        else:
            for _ in range(chance.randint(1, 3)):
                n = engine.current_pick_no()
                if n is None:
                    break
                free = [p for p in free if p not in {q.player.platform_id for q in engine.picks}]
                made_pick = pick(context, n, chance.choice(free), is_keeper=action == "keeper")
                engine.apply(PickMade(pick=made_pick))
        before = live.rebuilt
        look(live, engine, memo, **kwargs)
        steps += 1
        carried += live.rebuilt - before == 1  # (only the fresh report's own rebuild)
    assert carried or steps == 0
