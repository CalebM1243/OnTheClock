"""A swap that spans two nearby kickoffs (a 4:05 and a 4:25 PM game) is pushed once, not
once for each (found by the week 16 rehearsal, 23 December 2026)."""

from __future__ import annotations

from datetime import timedelta

from ontheclock.alerts_push.decide import SWAP, alert_for, swap_key, swaps_told
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import League, PushStore, Told
from ontheclock.lineups.advice import advise
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import Slate
from tests.unit.test_alerts_loop import (
    World,
    at,
    device,
    player,
    slate,
    store,  # noqa: F401 - the fixture
    week,
)

FIRST = at("2027-10-03", "16:05")
SECOND = at("2027-10-03", "16:25")


def squad() -> list[LivePlayer]:
    """A starts at the first kickoff and is worth 5 points less than B at the second."""
    return [player("A", "BUF", 4.0), player("B", "MIA", 9.0)]


def pair() -> Slate:
    return slate(BUF=FIRST, MIA=SECOND)


def test_a_swap_across_two_kickoffs_is_sent_once(store: PushStore) -> None:  # noqa: F811
    world = World(store, pair(), FIRST - timedelta(minutes=80))
    world.watch("1", Read(week(squad(), ["A"])))
    world.run_to(SECOND)
    assert world.bodies == ["Start Player B over Player A (+5.0)."]


def test_a_restart_between_the_two_kickoffs_does_not_send_it_again(
    store: PushStore,  # noqa: F811
) -> None:
    world = World(store, pair(), FIRST - timedelta(minutes=80))
    world.watch("1", Read(week(squad(), ["A"])))
    world.run_to(FIRST - timedelta(minutes=35))
    assert len(world.bodies) == 1
    world.restart()
    world.run_to(SECOND)
    assert len(world.bodies) == 1


def test_the_other_kickoff_is_still_covered_when_it_has_its_own_swap(
    store: PushStore,  # noqa: F811
) -> None:
    """A different swap at the second kickoff is not hidden by the first one's."""
    world = World(store, pair(), FIRST - timedelta(minutes=80))
    mine = [
        player("A", "BUF", 4.0),
        player("B", "BUF", 9.0),
        player("C", "MIA", 3.0),
        player("D", "MIA", 8.0),
    ]
    world.watch("1", Read(week(mine, ["A", "C"])))
    world.run_to(SECOND)
    first, second = (set(body.split("\n")) for body in world.bodies)
    assert len(world.bodies) == 2
    assert second
    assert not first & second


def test_the_swap_sent_is_remembered_with_the_kickoff() -> None:
    found = week(squad(), ["A"])
    advice = advise(found)
    kickoffs = pair().kickoffs
    alert = alert_for(found, advice, kickoffs, FIRST, 40.0, Told())
    assert alert is not None
    key = swap_key(advice.changes[0])
    assert key.startswith(SWAP)
    assert swaps_told(alert.told) == {key}
    # Another kickoff's alert for the same swap is nothing; its own earlier one too.
    assert alert_for(found, advice, kickoffs, SECOND, 20.0, Told(), swaps_told(alert.told)) is None
    assert alert_for(found, advice, kickoffs, FIRST, 20.0, Told(1, alert.told.out, True)) is None


def test_a_different_swap_is_not_held_back_by_one_sent_before() -> None:
    found = week(squad(), ["A"])
    advice = advise(found)
    kickoffs = pair().kickoffs
    other = frozenset({f"{SWAP}X>Y"})
    assert alert_for(found, advice, kickoffs, SECOND, 20.0, Told(), other) is not None


def test_the_swap_keys_survive_the_store(store: PushStore) -> None:  # noqa: F811
    league = League("sleeper", "1", "someone")
    store.add(1, device("p"))
    store.watch(1, league)
    told = Told(1, frozenset({f"{SWAP}B>A", "A"}), True)
    store.tell(1, league, SECOND.timestamp(), told)
    assert swaps_told(store.told(1, league, SECOND.timestamp())) == {f"{SWAP}B>A"}
