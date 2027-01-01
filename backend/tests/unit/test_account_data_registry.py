"""Every class that keeps data per account is registered, so deleting an account drops it.

``DELETE /api/v1/account`` (and the operator's delete) forgets what each registered
holder keeps (``main._add_account_data``; ``ontheclock.account_data``). A new feature that
keeps something per account and is not registered there would survive the person's
"delete my data": a promise the privacy notice and the Chrome Web Store listing make.
Each feature thread adds its own store, so nothing but this test notices a missing one.

The test finds every class that defines a way of removing one account's data. The
method name is the contract: ``forget``, ``delete_account`` or ``end_client`` (a wider
match on names like ``delete`` would also catch the accounts file's own and the
operator's tools, which are not stores). A new store names its remover one of those
three. It fails on any class found that is not in
:data:`HOLDERS` (with the holder that covers it) or :data:`NOT_ACCOUNT_DATA` (with the
reason). It then checks that every holder named there is registered in the app and that
each answers a count for an account with nothing kept.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

import ontheclock
from ontheclock.config import Settings
from ontheclock.league_memory import LeagueMemory
from ontheclock.lineups.record_store import WeekStore
from ontheclock.main import create_app

REMOVERS = ("forget", "delete_account", "end_client")

# class -> the holder (account_data name) that forgets it.
HOLDERS: dict[str, str] = {
    "ontheclock.adapters.espn.source.EspnFeeds": "espn-live-drafts",
    "ontheclock.adapters.yahoo.source.YahooFeeds": "yahoo-live-drafts",
    "ontheclock.alerts_push.yahoo.YahooReader": "phone-alerts",
    "ontheclock.alerts_push.store.PushStore": "phone-alerts",
    "ontheclock.board.notes.NoteStore": "board-notes",
    "ontheclock.connector.store.ConnectorStore": "claude-connector",
    "ontheclock.followed.FollowStore": "followed-players",
    "ontheclock.career.store.CareerStore": "career",
    "ontheclock.picks.PickStore": "game-picks",
    "ontheclock.lineups.chance_store.ChanceStore": "chance-lines",
    "ontheclock.called.CalledStore": "called-picks",
    "ontheclock.called.CalledService": "called-picks",
    "ontheclock.playoffodds.champions.ChampionStore": "espn-champions",
    "ontheclock.lineups.record_store.RecordStore": "advice-record",
    "ontheclock.waivers.record_store.PickupStore": "pickup-record",
    "ontheclock.draft_readings.DraftReadings": "draft-reading",
    "ontheclock.imports.ImportStore": "league-imports",
    "ontheclock.league_copies.LeagueCopies": "espn-league-copies",
    "ontheclock.league_copies.Restorer": "espn-league-copies",
    "ontheclock.lineups.espn.LineupStore": "espn-lineups",
    "ontheclock.lineups.espn_count.Checks": "espn-lineups",
    "ontheclock.playoffodds.store.OddsStore": "espn-playoff-odds",
    "ontheclock.prize_store.PrizeStore": "prizes",
    "ontheclock.lineup_orders.LineupOrderStore": "lineup-orders",
    "ontheclock.season_preview_store.SeasonPreviewStore": "season-previews",
    "ontheclock.past_year.kept.PastDrafts": "past-years",
    "ontheclock.powerrank.store.PowerStore": "espn-power-rankings",
    "ontheclock.practice.monday_store.MondayStore": "monday-mocks",
    "ontheclock.practice.drafts.PracticeDrafts": "practice-drafts",
    "ontheclock.practice.espn.EspnPracticeLeagues": "practice-espn-leagues",
    "ontheclock.problems.store.ProblemStore": "problem-reports",
    "ontheclock.rewind.service.RewindService": "draft-rewinds",
    "ontheclock.rivalry.store.RivalryStore": "espn-rivalries",
    "ontheclock.saved_league.SavedLeagues": "saved-league",
    "ontheclock.scouting.store.ReportStore": "espn-scouting",
    "ontheclock.sessions.predictions.PredictionService": "autopick-marks",
    "ontheclock.trades.offers.OfferStore": "trade-offers",
    "ontheclock.trades.store.TradeLeagueStore": "espn-trades",
    "ontheclock.usage.store.UsageStore": "usage-days",
    "ontheclock.story.shared.SharedStore": "shared-recaps",
    "ontheclock.story.writer.StoryWriter": "week-recaps",
    "ontheclock.transactions.store.CardStore": "espn-transactions",
    "ontheclock.transactions.espn_changes.ChangeStore": "espn-score-changes",
    "ontheclock.waivers.espn_numbers.EspnNumbers": "espn-season-numbers",
    "ontheclock.waivers.espn_store.EspnWaiverStore": "espn-waivers",
    "ontheclock.yahoo_accounts.YahooAccounts": "yahoo-sign-in",
    "ontheclock.yahoo_accounts.YahooStore": "yahoo-sign-in",
}

# holder -> why no class of its own keeps it.
PART_OF: dict[str, str] = {
    "espn-last-season": "one kind of copy in LeagueCopies, counted and deleted by itself",
}

# class -> why it is not a store of someone's data.
NOT_ACCOUNT_DATA: dict[str, str] = {
    "ontheclock.account_data.AccountDataHolders": "the registry itself",
    "ontheclock.trades.store.CallerLeagues": "the base of the trade and lineup stores below",
    "ontheclock.league_memory.LeagueMemory": "the base of the four result stores above",
    "ontheclock.lineups.record_store.WeekStore": "the base of RecordStore and PickupStore",
    "ontheclock.api.security.DraftAllowance": "a count of drafts followed, not content",
}


def every_class_with_a_remover() -> Iterator[str]:
    for module in pkgutil.walk_packages(ontheclock.__path__, "ontheclock."):
        loaded = importlib.import_module(module.name)
        for name, cls in inspect.getmembers(loaded, inspect.isclass):
            # A store built on the shared league memory or week store inherits its remover.
            own = [cls, *(base for base in cls.__mro__ if base in (LeagueMemory, WeekStore))]
            if cls.__module__ == module.name and any(
                m in b.__dict__ for b in own for m in REMOVERS
            ):
                yield f"{cls.__module__}.{name}"


def test_every_class_that_can_forget_an_account_is_accounted_for() -> None:
    found = set(every_class_with_a_remover())
    unknown = sorted(found - set(HOLDERS) - set(NOT_ACCOUNT_DATA))
    assert unknown == [], (
        f"{unknown} can remove an account's data but is not in HOLDERS: register a "
        "holder in main._add_account_data so deleting an account drops it, and list "
        "it here (or list it in NOT_ACCOUNT_DATA, with the reason)"
    )
    gone = sorted((set(HOLDERS) | set(NOT_ACCOUNT_DATA)) - found)
    assert gone == [], f"listed here but no longer a class with a remover: {gone}"


@pytest.fixture
def app(tmp_path: Path) -> Iterator[FastAPI]:
    settings = Settings(
        environment="test",
        api_token=SecretStr("s3cret-token"),
        accounts_db=tmp_path / "accounts.db",
        data_key=SecretStr("k" * 44),
        import_salt=SecretStr("ab" * 20),
    )
    server = create_app(settings)
    with TestClient(server):
        yield server


def test_every_holder_named_here_is_registered_and_counts_an_empty_account(app: FastAPI) -> None:
    holders = app.state.account_data
    registered = set(holders.names)
    named = set(HOLDERS.values()) | set(PART_OF)
    assert named <= registered, f"not registered in the app: {sorted(named - registered)}"
    # A holder nobody maps to a class: still fine, but say so, so the table stays whole.
    assert registered <= named, (
        f"registered but not in HOLDERS (add the class that keeps it): {sorted(registered - named)}"
    )
    counts = holders.counts(987654)
    assert counts == {name: 0 for name in registered}, counts


def test_deleting_an_account_asks_every_holder(app: FastAPI) -> None:
    result = app.state.account_data.forget(987654)
    assert result.failed == ()
