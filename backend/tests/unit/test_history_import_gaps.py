"""Pins found by mutation testing the league-history import: which drafts are read,
whose seat is whose, and what an account's kept drafts show."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from ontheclock.adapters.espn.history import EspnPastSeason, past_season_draft
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.history import load_league_history
from ontheclock.domain.enums import Platform
from ontheclock.imports import IMPORTS_FILE, RETENTION, ImportsClosedError, ImportStore
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import PICK_ORDER, espn_past_season, owner_key
from tests.unit import test_sessions_history, test_sleeper_history
from tests.unit.test_league_imports import LEAGUE as ESPN_LEAGUE
from tests.unit.test_league_imports import age, draft
from tests.unit.test_sessions_history import Reader
from tests.unit.test_sleeper_history import LAST_YEAR, LEAGUE, SCENARIO, THREE_BACK, TWO_BACK

# Fixtures shared with the files these tests sit beside.
models_dir = test_sessions_history.models_dir
reader = test_sessions_history.reader
fake = test_sleeper_history.fake

# ------------------------------------------------------------------------------- ESPN


def test_seats_follow_the_board_not_the_listed_pick_order() -> None:
    """ESPN's ``pickOrder`` is only the fallback: the order can be changed after it."""
    season = espn_past_season()
    season["league"]["settings"]["draftSettings"]["pickOrder"] = list(reversed(PICK_ORDER))
    kept = past_season_draft(EspnPastSeason.model_validate(season), None, league_id=ESPN_LEAGUE)
    assert kept.team_managers[1] == owner_key(PICK_ORDER[0])


def test_the_leagues_scoring_table_is_kept() -> None:
    assert draft().scoring_table


# ---------------------------------------------------------------------------- Sleeper


async def test_a_season_that_links_to_itself_is_read_once(
    fake: FakeSleeperAPI,
    sleeper_client: SleeperClient,
) -> None:
    fake.add_past_season(SCENARIO, league_id=LAST_YEAR, season="2026", previous_league_id=LAST_YEAR)
    history = await load_league_history(sleeper_client, LEAGUE)
    assert [d.season for d in history.drafts] == ["2026"]


async def test_three_seasons_are_read_unless_asked_otherwise(
    fake: FakeSleeperAPI,
    sleeper_client: SleeperClient,
) -> None:
    older = "700000000000000001"
    links = [LAST_YEAR, TWO_BACK, THREE_BACK, older]
    for n, league in enumerate(links):
        previous = links[n + 1] if n + 1 < len(links) else None
        fake.add_past_season(
            SCENARIO, league_id=league, season=str(2026 - n), previous_league_id=previous
        )
    history = await load_league_history(sleeper_client, LEAGUE)
    assert [d.season for d in history.drafts] == ["2026", "2025", "2024"]


async def test_of_two_equal_drafts_the_later_one_counts(
    fake: FakeSleeperAPI,
    sleeper_client: SleeperClient,
) -> None:
    """A redone draft: same size, started later."""
    first = fake.add_past_season(SCENARIO, league_id=LAST_YEAR, season="2026")
    full = fake.responses[f"/draft/{first}"] | {"start_time": 1_000}
    redo = full | {"draft_id": "999", "start_time": 2_000}
    fake.responses[f"/draft/{first}"] = full
    fake.responses["/draft/999"] = redo
    fake.responses["/draft/999/picks"] = fake.responses[f"/draft/{first}/picks"]
    for listed in ([full, redo], [redo, full]):
        fake.responses[f"/league/{LAST_YEAR}/drafts"] = listed
        history = await load_league_history(sleeper_client, LEAGUE)
        assert history.drafts[0].draft_hash == "999"


async def test_why_a_season_is_missing_reaches_the_report(
    fake_sleeper: FakeSleeperAPI,
    reader: Reader,
) -> None:
    fake_sleeper.load_scenario(SCENARIO)  # last year's league is gone
    _, report = await reader.read()
    assert "an earlier season of this league could not be found" in report.notes


async def test_the_sleeper_reader_leaves_other_platforms_alone(
    fake_sleeper: FakeSleeperAPI,
    reader: Reader,
) -> None:
    fake_sleeper.load_scenario(SCENARIO)
    context = (await reader.context()).model_copy(update={"platform": Platform.ESPN})
    fake_sleeper.calls.clear()
    priors, report = await reader.read(context)
    assert priors == {}
    assert report.notes == ("past drafts are read for Sleeper leagues only",)
    assert fake_sleeper.calls == []


# ------------------------------------------------------------------------ kept drafts


def test_expired_seasons_are_never_exported(tmp_path: Path) -> None:
    path = tmp_path / IMPORTS_FILE
    with ImportStore(path) as store:
        store.add("1", "espn", ESPN_LEAGUE, [draft("2024")])
        age(path, "2024", RETENTION + timedelta(days=1))
        assert list(store.export()) == []


def test_a_league_shows_when_it_was_last_imported(tmp_path: Path) -> None:
    path = tmp_path / IMPORTS_FILE
    with ImportStore(path) as store:
        store.add("1", "espn", ESPN_LEAGUE, [draft("2025"), draft("2026")])
        (fresh,) = store.leagues("1")
        age(path, "2025", timedelta(days=30))
        (mixed,) = store.leagues("1")
        assert mixed.added_at == fresh.added_at
        age(path, "2026", timedelta(days=60))
        (older,) = store.leagues("1")
        assert fresh.added_at - older.added_at < timedelta(days=31)


def test_listing_needs_a_readable_store(tmp_path: Path) -> None:
    with ImportStore.for_deletion(tmp_path / IMPORTS_FILE) as store:
        with pytest.raises(ImportsClosedError, match="only be deleted"):
            store.leagues("1")
        with pytest.raises(ImportsClosedError, match="only be deleted"):
            list(store.export())


def test_the_store_makes_its_folder(tmp_path: Path) -> None:
    with ImportStore(tmp_path / "not" / "there" / IMPORTS_FILE) as store:
        assert len(store) == 0
