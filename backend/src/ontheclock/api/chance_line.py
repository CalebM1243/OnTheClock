"""Keeping a person's chance to win as the games go (issue #2182).

The Lineup answer keeps it after it has been sent, and the phone alerts keep what they
work out. Nothing is worked out just for this. Only a person's own team, as for the advice
record (:mod:`ontheclock.api.advice_record`).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from fastapi import BackgroundTasks, FastAPI, Request

from ontheclock.account_data import caller_key, forget_if_deleted
from ontheclock.alerts_push.store import League
from ontheclock.api.advice_record import kept_under, own_sleeper_team
from ontheclock.api.security import Caller
from ontheclock.api.waivers import get_game_lines
from ontheclock.lineups.advice import Advice
from ontheclock.lineups.chance_line import Reading, in_game_window, with_reading
from ontheclock.lineups.chance_store import ChanceStore
from ontheclock.lineups.league import LineupWeek

if TYPE_CHECKING:
    from ontheclock.api.lineup import LineupOut

log = logging.getLogger(__name__)

READ_NOW = timedelta(minutes=5)
"""An alert's ESPN read older than this has points behind the page's, so isn't kept."""

ChanceKeeper = Callable[[int, League, LineupWeek, Advice, Mapping[str, datetime], datetime], None]


def get_chances_of(app: FastAPI) -> ChanceStore:
    store: ChanceStore | None = getattr(app.state, "chance_lines", None)
    if store is None:
        store = app.state.chance_lines = ChanceStore(None)
    return store


def _keep_reading(
    store: ChanceStore,
    account: str,
    platform: str,
    league_id: str,
    week: LineupWeek,
    reading: Reading,
    now: datetime,
) -> None:
    if week.opponent is None or week.out or not week.season:
        return
    store.update(
        account,
        platform,
        league_id,
        week.season,
        week.week,
        lambda kept: with_reading(kept, week, reading, now),
        now.date(),
    )


def alert_keeper(app: FastAPI) -> ChanceKeeper:
    """What the phone alerts call with each league they work out. Blocks: call in a thread."""

    def keep(
        account: int,
        league: League,
        week: LineupWeek,
        advice: Advice,
        kickoffs: Mapping[str, datetime],
        now: datetime,
    ) -> None:
        board, chance = advice.scoreboard, advice.odds_set
        if league.platform not in ("sleeper", "espn") or chance is None:
            return
        if board is None or board.opponent_points is None or not board.known:
            return
        stale = week.scored_at is not None and now - week.scored_at > READ_NOW
        if stale or not in_game_window(kickoffs.values(), now):
            return
        reading = Reading(board.points, board.opponent_points, chance)
        _keep_reading(
            get_chances_of(app),
            caller_key(account),
            league.platform,
            league.league_id,
            week,
            reading,
            now,
        )

    return keep


async def _keep(
    request: Request,
    platform: str,
    league_id: str,
    week: LineupWeek,
    out: LineupOut,
    user: str | None,
) -> None:
    caller = getattr(request.state, "caller", None)
    live = out.live
    if not isinstance(caller, Caller) or live is None or not live.known:
        return
    if out.odds_set is None or live.opponent_points is None:
        return
    account = caller.account
    try:
        lines = get_game_lines(request)
        games = await lines.week(week.season, week.week)
        now = lines.now()
        if games is None or not in_game_window((g.kickoff for g in games.games.values()), now):
            return
        someone_elses = (
            user is not None
            and account is not None
            and not await own_sleeper_team(request, account.id, user)
        )
        if someone_elses:
            return
        reading = Reading(live.points, live.opponent_points, out.odds_set)
        store = get_chances_of(request.app)
        await asyncio.to_thread(
            _keep_reading, store, kept_under(caller), platform, league_id, week, reading, now
        )
        await forget_if_deleted(request.app, account)
    except Exception as exc:
        # The answer is already sent; a full disk or a slow read must not fail anything.
        log.warning("the chance line wasn't kept (%s)", type(exc).__name__)


def chance_after(
    request: Request,
    background: BackgroundTasks,
    platform: str,
    league_id: str,
    week: LineupWeek,
    out: LineupOut,
    user: str | None = None,
) -> None:
    """Keep ``out``'s chance once it has been sent. ``user``: the Sleeper name asked for."""
    background.add_task(_keep, request, platform, league_id, week, out, user)
