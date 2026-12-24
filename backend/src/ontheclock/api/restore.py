"""Working a saved ESPN league read out again after a restart
(:mod:`ontheclock.league_copies`): the same steps as the route that took it."""

from __future__ import annotations

from fastapi import FastAPI

from ontheclock.api import (
    playoff_odds,
    powerrank,
    practice,
    rivalries,
    scouting,
    transactions,
    waivers,
)
from ontheclock.league_copies import Apply, Copy, Kind
from ontheclock.lineups.espn import get_lineup_store_of
from ontheclock.trades.store import get_trade_store_of


async def restore_read(app: FastAPI, caller: str, copy: Copy, age: float) -> Apply:
    work = {
        Kind.WAIVERS: waivers.restore_waivers,
        Kind.HISTORY: transactions.restore_history,
        Kind.HISTORY_OVER: transactions.restore_history,
        Kind.RIVALRIES: rivalries.restore_rivalries,
        Kind.SCOUTING: scouting.restore_scouting,
        Kind.PRACTICE: practice.restore_practice,
    }[copy.kind]
    return await work(app, caller, copy, age)


def release_league(app: FastAPI, caller: str, league_id: str) -> None:
    """Take one ESPN league out of every per-page memory store (issue #1122). It comes
    back through :func:`restore_read` from the saved copies."""
    waivers.get_espn_store_of(app).drop_league(caller, league_id)
    transactions.get_card_store_of(app).drop_league(caller, league_id)
    powerrank.get_store_of(app).drop_league(caller, league_id)
    playoff_odds.get_odds_store_of(app).drop_league(caller, league_id)
    get_trade_store_of(app).drop_league(caller, league_id)
    rivalries.get_rivalry_store_of(app).drop_league(caller, league_id)
    scouting.get_report_store_of(app).drop_league(caller, league_id)
    get_lineup_store_of(app).drop_league(caller, league_id)
    drafts = getattr(app.state, "practice_drafts", None)
    if drafts is not None:
        drafts.espn_leagues.drop_league(caller, league_id)
