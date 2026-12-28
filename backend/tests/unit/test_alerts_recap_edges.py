"""The edges of the Tuesday week recap alert (issue #2431): the last hour it may go out,
week 1, a story with no weeks, how long it waits for a league and Yahoo's own tag."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.alerts_push import recap_day
from ontheclock.alerts_push.loop import NotYetError
from ontheclock.alerts_push.recap_day import RecapAlerts, Weekly
from ontheclock.alerts_push.store import League, PushStore
from tests.unit.test_alerts_recap_day import PHONE, Fakes, at, on, store

__all__ = ["store"]  # the fixture

CHICAGO = "America/Chicago"


@pytest.fixture
def fakes(store: PushStore) -> Fakes:
    return Fakes(store)


@pytest.mark.parametrize("day", [14, 15], ids=["Tuesday", "Wednesday"])
async def test_nine_at_night_is_too_late(store: PushStore, fakes: Fakes, day: int) -> None:
    on(store, CHICAGO)
    await fakes.alerts().tick(at(CHICAGO, day, 21))
    assert fakes.sent == []
    await fakes.alerts().tick(at(CHICAGO, day, 20, 59))
    assert len(fakes.sent) == 1


async def test_in_week_1_no_league_is_read(store: PushStore, fakes: Fakes) -> None:
    """No week has been played yet."""
    on(store, CHICAGO)
    fakes.slate = 1
    await fakes.alerts().tick(at(CHICAGO, 14, 9))
    assert fakes.reads == []
    fakes.slate = 2
    await fakes.alerts().tick(at(CHICAGO, 14, 10))
    assert len(fakes.reads) == 1


@pytest.mark.parametrize("story", [None, SimpleNamespace(season=2027, weeks={})])
def test_a_league_with_no_story_yet_has_no_week_to_tell(story: Any) -> None:
    assert recap_day.weekly_of(SimpleNamespace(story=story)) is None  # type: ignore[arg-type]


async def test_one_league_not_ready_holds_the_others_fifty_five_minutes(
    store: PushStore, fakes: Fakes
) -> None:
    on(store, CHICAGO)
    on(store, CHICAGO, "2")

    async def read(_: int, league: League) -> Weekly | None:
        if league.league_id == "2":
            raise NotYetError
        return fakes.facts

    alerts = RecapAlerts(store, fakes, fakes, {"sleeper": read}, active=lambda _: True)  # type: ignore[arg-type]
    start = at(CHICAGO, 14, 9)
    await alerts.tick(start)
    await alerts.tick(start + timedelta(minutes=55, seconds=-1))
    assert fakes.sent == []
    await alerts.tick(start + timedelta(minutes=55))
    assert [message["body"] for message in fakes.sent] == ["Week 5 recap is ready."]


async def test_yahoo_has_a_tag_of_its_own(store: PushStore, fakes: Fakes) -> None:
    """Yahoo is read later than the others: under their tag it would replace their message."""
    on(store, CHICAGO)
    alerts = RecapAlerts(
        store,
        fakes,  # type: ignore[arg-type]
        fakes,
        {"sleeper": fakes.read, "yahoo": fakes.read},
        active=lambda _: True,
    )
    await alerts.tick(at(CHICAGO, 14, 9))
    store.add(1, PHONE)
    store.watch(1, League("yahoo", "9", zone=CHICAGO, title="Omega", recap=True))
    await alerts.tick(at(CHICAGO, 14, 10))
    first, second = (message["tag"] for message in fakes.sent)
    assert first == "recap-202705"
    assert second == f"recap-202705-{store.tag_of('yahoo', '9')}"
