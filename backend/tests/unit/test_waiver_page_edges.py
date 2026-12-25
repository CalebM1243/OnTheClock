"""What the ESPN Waivers page does when an extra read is missing, late or odd: edges no
other test noticed when the code was broken on purpose."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.keep_seconds import WEEK_SECONDS
from ontheclock.playoffodds.espn_title import get_lines_store_of
from ontheclock.playoffodds.lineup_basis import TeamLine
from ontheclock.waivers.espn_inputs import EspnInputs
from ontheclock.waivers.espn_store import EspnWaiverStore, Kept
from ontheclock.waivers.live import LiveAdvice
from tests.unit import test_espn_injury_news as espn
from tests.unit import test_espn_projection_average as averages
from tests.unit.test_espn_injury_news import KICKER, SNAPSHOT, League
from tests.unit.test_espn_injury_news import LEAGUE as ROUTE

league = espn.league
"""The kept ESPN league with a made-up Sleeper, as its own fixture there."""
READ = datetime(2026, 12, 20, 12, tzinfo=UTC)
LEAGUE_ID = ROUTE.rsplit("/", 1)[1]
NOTHING = EspnInputs(None, None, None, None, None, frozenset())


def test_an_injury_already_known_stays_when_sleeper_goes_down(league: League) -> None:
    league.post()
    league.sleeper.says(KICKER, "Out")
    assert str(KICKER) not in league.get()["starters"]

    league.sleeper.down = True
    after = league.get()

    assert str(KICKER) not in after["starters"]
    kicker = next(p for p in after["roster"] if p["playerId"] == str(KICKER))
    assert (kicker["injury"], kicker["statusChanged"]) == ("Out", True)


def _title_and_lineup(client: TestClient) -> tuple[TeamLine, float]:
    """My team's lineup as the title odds count it, and its points on the Lineup tab."""
    app: Any = client.app
    kept = get_lines_store_of(app).get("testclient", LEAGUE_ID)
    assert kept is not None
    tab = client.get(f"{ROUTE}/lineup").json()
    return kept.lines[SNAPSHOT["teamId"]], tab["pointsSet"]


def test_the_title_odds_hear_the_injury_news_the_lineup_tab_has(league: League) -> None:
    league.post()
    line, tab = _title_and_lineup(league.client)
    assert line.this_week == pytest.approx(tab, abs=0.06)

    league.sleeper.says(KICKER, "Out")
    league.get()
    line, tab = _title_and_lineup(league.client)
    assert line.this_week == pytest.approx(tab, abs=0.06)
    [hole] = line.holes
    assert "(Out)" in hole


def test_the_title_odds_average_with_sleeper_as_the_lineup_tab_does() -> None:
    client, _ = averages._client(espn_projection_average=True)
    with client:
        assert any(p["averaged"] for p in averages._post(client)["roster"])
        line, tab = _title_and_lineup(client)
        assert line.this_week == pytest.approx(tab, abs=0.06)


def _put(store: EspnWaiverStore, week: int, at: datetime) -> Kept:
    advice = LiveAdvice(week, (), (), (), None, None, season=2026)
    store.put("me", "1", 2026, advice, at, upload=b"{}", period=week)
    kept = store.get("me", "1")
    assert kept is not None
    return kept


def test_news_worked_out_for_an_older_read_never_replaces_a_newer_one() -> None:
    # The league is read again on ESPN while the injury news is being applied to the last read.
    store = EspnWaiverStore()
    old = _put(store, 14, READ)
    new = _put(store, 15, READ + timedelta(minutes=5))
    late = replace(old.advice, budget_left=3)
    assert store.update("me", old, late, frozenset({"7"}), NOTHING) is None
    store.refreshed("me", old, late, frozenset({"7"}), NOTHING)
    assert store.get("me", "1") is new

    better = replace(new.advice, budget_left=9)
    applied = store.update("me", new, better, frozenset({"7"}), NOTHING)
    assert applied is not None
    assert applied is store.get("me", "1")
    assert (applied.advice.budget_left, applied.started) == (9, frozenset({"7"}))
    assert store.update("somebody else", applied, late, frozenset(), NOTHING) is None


def test_a_read_put_back_after_a_restart_keeps_its_age() -> None:
    # Six days old when the server restarted: it goes a day later, not a week later.
    clock = 1_000_000.0
    store = EspnWaiverStore(lambda: clock)
    advice = LiveAdvice(14, (), (), (), None, None, season=2026)
    day = 24 * 3600.0
    store.put("me", "1", 2026, advice, READ, age=6 * day)
    kept = store.get("me", "1")
    assert kept is not None
    assert store.age(kept) == 6 * day
    clock += WEEK_SECONDS - 6 * day + 1
    assert store.get("me", "1") is None
