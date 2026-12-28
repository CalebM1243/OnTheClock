"""Two edges of what ESPN and the server hold drafts to: how many drafts one account is
advised in at once, and the last place of ESPN's ranking that is read."""

from __future__ import annotations

from ontheclock.adapters.espn.rankings import MAX_PLACE, PPR, room_places
from ontheclock.sessions.advice import AdviceLimits
from ontheclock.sessions.places import PER_ACCOUNT, AdvicePlaces
from tests.unit.test_espn_rankings import ranked, resolver


def test_one_account_holds_five_places_and_its_sixth_takes_its_oldest() -> None:
    times = iter(range(1, 100))
    places = AdvicePlaces(20, clock=lambda: float(next(times)))
    assert PER_ACCOUNT == 5  # three followed drafts and two practice drafts

    for n in range(6):
        assert places.claim(f"d{n}", "account:1")

    assert [places.holds(f"d{n}") for n in range(6)] == [False, True, True, True, True, True]


def test_the_shortest_waits_are_allowed() -> None:
    places = AdvicePlaces(1, idle_seconds=0.5, retry_seconds=0.5)

    assert (places.idle_seconds, places.retry_seconds) == (0.5, 0.5)


def test_the_last_place_of_the_ranking_is_still_read() -> None:
    players = ranked({4429795: {"PPR": MAX_PLACE}})

    assert dict(room_places(players, resolver(players), PPR)) == {"9221": float(MAX_PLACE)}


def test_advice_may_be_set_to_queue_nothing() -> None:
    assert AdviceLimits(max_queued=0).max_queued == 0
