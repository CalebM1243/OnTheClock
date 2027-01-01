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
from ontheclock.league_copies import Apply, Copy, Kind, family
from ontheclock.lineups.espn import get_lineup_store_of
from ontheclock.trades.store import get_trade_store_of


async def restore_read(app: FastAPI, caller: str, copy: Copy, age: float) -> Apply:
    work = {
        Kind.WAIVERS: waivers.restore_waivers,
        Kind.WAIVERS_PRE: waivers.restore_waivers,
        Kind.HISTORY: transactions.restore_history,
        Kind.HISTORY_OVER: transactions.restore_history,
        Kind.RIVALRIES: rivalries.restore_rivalries,
        Kind.RIVALRIES_OVER: rivalries.restore_rivalries,
        Kind.SCOUTING: scouting.restore_scouting,
        Kind.SCOUTING_PRE: scouting.restore_scouting,
        Kind.PRACTICE: practice.restore_practice,
        Kind.SCORES: transactions.restore_scores,
        Kind.RULES: waivers.restore_rules,
        # LAST_SEASON never comes here: it is read from the file (api/last_season.py).
    }[copy.kind]
    return await work(app, caller, copy, age)


def release_league(app: FastAPI, caller: str, league_id: str, kinds: frozenset[Kind]) -> None:
    """Take what these kinds of read put in the memory stores out of them (issue #1122).
    It comes back through :func:`restore_read` from the saved copies. A league's other
    kinds stay: they may age at other times."""
    kinds = frozenset(one for kind in kinds for one in family(kind))  # one upload, one place
    if Kind.WAIVERS in kinds:
        waivers.get_espn_store_of(app).drop_league(caller, league_id)
        get_lineup_store_of(app).drop_league(caller, league_id)
        get_trade_store_of(app).drop_league(caller, league_id, events=False)
    if Kind.HISTORY in kinds or Kind.HISTORY_OVER in kinds:
        transactions.get_card_store_of(app).drop_league(caller, league_id)
        powerrank.get_store_of(app).drop_league(caller, league_id)
        playoff_odds.get_odds_store_of(app).drop_league(caller, league_id)
        get_trade_store_of(app).drop_events(caller, league_id)
    if Kind.RIVALRIES in kinds:
        rivalries.get_rivalry_store_of(app).drop_league(caller, league_id)
    if Kind.SCOUTING in kinds:
        scouting.get_report_store_of(app).drop_league(caller, league_id)
    if Kind.SCORES in kinds:
        transactions.get_change_store_of(app).drop_league(caller, league_id)
    if Kind.RULES in kinds:
        waivers.get_espn_store_of(app).drop_rules(caller, league_id)
    if Kind.PRACTICE in kinds:
        drafts = getattr(app.state, "practice_drafts", None)
        if drafts is not None:
            drafts.espn_leagues.drop_league(caller, league_id)
