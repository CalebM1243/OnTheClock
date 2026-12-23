"""A swap that spans two nearby kickoffs (a 4:05 and a 4:25 PM game) is pushed once, not
once for each (found by the week 16 rehearsal, 23 December 2026)."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from ontheclock.alerts_push.decide import SWAP, alert_for, swap_key, swaps_told
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import League, PushStore, Told
from ontheclock.domain.enums import RosterSlot
from ontheclock.lineups.advice import advise
from ontheclock.lineups.league import LineupWeek
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import Slate
from ontheclock.waivers.replay import lineup_seats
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


def test_both_kickoffs_due_in_the_same_check_send_it_once(store: PushStore) -> None:  # noqa: F811
    world = World(store, pair(), FIRST - timedelta(minutes=20))
    world.watch("1", Read(week(squad(), ["A"])))
    world.run_to(SECOND)
    assert world.bodies == ["Start Player B over Player A (+5.0)."]


def test_a_swap_still_too_early_is_not_marked_sent_by_an_earlier_alert(
    store: PushStore,  # noqa: F811
) -> None:
    """At 80 minutes another starter is out (sent); the swap isn't open until 45 and
    must still be sent then."""
    world = World(store, pair(), FIRST - timedelta(minutes=80))
    mine = [
        player("A", "BUF", 4.0),
        player("B", "MIA", 9.0),
        player("C", "BUF", 6.0, "Out"),
        player("D", "BUF", 5.0),
    ]
    world.watch("1", Read(week(mine, ["A", "C"])))
    world.run_to(FIRST - timedelta(minutes=50))
    assert len(world.bodies) == 1
    assert "Player C is out" in world.bodies[0]
    assert "over" not in world.bodies[0]
    world.run_to(FIRST - timedelta(minutes=10))
    assert any("Start Player D over Player A" in body for body in world.bodies[1:])
    # C's cover (B, who plays at the second kickoff) was told with C's hole: not again.
    assert not any("Start Player B over" in body for body in world.bodies)


def test_a_swap_in_this_kickoffs_own_record_is_not_named_with_a_new_hole() -> None:
    """A second alert for a new starter who is out doesn't name the swap again."""
    found = week(
        [
            player("A", "BUF", 4.0),
            player("E", "BUF", 9.0),
            player("C", "BUF", 6.0, "Out"),
            player("F", "BUF", 8.0),
        ],
        ["A", "C"],
    )
    advice = advise(found)
    kickoffs = pair().kickoffs
    first = alert_for(found, advice, kickoffs, FIRST, 40.0, Told())
    assert first is not None
    assert "Start Player F over Player A (+4.0)." in first.lines
    told = Told(1, frozenset({f"{SWAP}F>A"}), True)
    alert = alert_for(found, advice, kickoffs, FIRST, 40.0, told)
    assert alert is not None
    assert alert.lines == ("Player C is out. Start Player E (+9.0).",)


def mixed(players: list[LivePlayer], starters: list[str]) -> LineupWeek:
    """Two running back seats and a receiver seat."""
    return replace(
        week(players, starters),
        seats=lineup_seats([RosterSlot.RB, RosterSlot.RB, RosterSlot.WR]),
    )


def test_a_swap_too_early_to_name_is_not_marked_sent_by_an_alert_for_a_hole(
    store: PushStore,  # noqa: F811
) -> None:
    """At 80 minutes one starter is out (sent) and a swap isn't open yet; when a second
    starter, a receiver with no cover, is out at 40 minutes, that alert carries the swap."""
    world = World(store, slate(BUF=FIRST), FIRST - timedelta(minutes=80))
    mine = [
        player("A", "BUF", 4.0),
        player("C", "BUF", 6.0, "Out"),
        player("G", "BUF", 7.0, position="WR"),
        player("E", "BUF", 9.0),
        player("F", "BUF", 8.0),
    ]
    world.watch("1", Read(mixed(mine, ["A", "C", "G"])))
    world.run_to(FIRST - timedelta(minutes=50))
    assert len(world.bodies) == 1
    assert "over" not in world.bodies[0]
    mine[2] = player("G", "BUF", 7.0, "Out", position="WR")
    world.reads["1"] = Read(mixed(mine, ["A", "C", "G"]))
    world.run_to(FIRST - timedelta(minutes=30))
    assert len(world.bodies) == 2
    assert "Player G is out" in world.bodies[1]
    assert "over Player A" in world.bodies[1]


def test_a_swap_sent_for_a_kickoff_far_ahead_does_not_hold_it_back(
    store: PushStore,  # noqa: F811
) -> None:
    far = FIRST + timedelta(hours=5)
    world = World(store, slate(BUF=FIRST, MIA=SECOND, NYJ=far), FIRST - timedelta(minutes=80))
    squad_ = [*squad(), player("C", "NYJ", 1.0)]
    world.watch("1", Read(week(squad_, ["A"])))
    key = f"{SWAP}B>A"
    store.tell(1, League("sleeper", "1", "someone"), far.timestamp(), Told(1, frozenset({key})))
    world.run_to(SECOND)
    assert world.bodies == ["Start Player B over Player A (+5.0)."]


def test_a_swap_sent_for_a_kickoff_just_ahead_does_hold_it_back(
    store: PushStore,  # noqa: F811
) -> None:
    near = FIRST + timedelta(minutes=60)
    world = World(store, slate(BUF=FIRST, MIA=near), FIRST - timedelta(minutes=80))
    world.watch("1", Read(week(squad(), ["A"])))
    store.tell(
        1, League("sleeper", "1", "someone"), near.timestamp(), Told(1, frozenset({f"{SWAP}B>A"}))
    )
    world.run_to(FIRST)
    assert world.bodies == []


def test_a_swap_sent_for_a_kickoff_already_played_does_not_hold_it_back(
    store: PushStore,  # noqa: F811
) -> None:
    gone = FIRST - timedelta(hours=3)
    world = World(store, slate(BUF=FIRST, MIA=SECOND, NYJ=gone), FIRST - timedelta(minutes=80))
    world.watch("1", Read(week([*squad(), player("C", "NYJ", 1.0)], ["A"])))
    store.tell(
        1, League("sleeper", "1", "someone"), gone.timestamp(), Told(1, frozenset({f"{SWAP}B>A"}))
    )
    world.run_to(SECOND)
    assert world.bodies == ["Start Player B over Player A (+5.0)."]
