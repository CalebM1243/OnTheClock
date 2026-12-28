"""Keeping what the lineup advice told a person to do for their own team (issue #2142).

The Lineup answer keeps it after it has been sent, so nobody waits for it; the phone
alerts keep what they work out too. Only a person's own team: for Sleeper, the username
their account has saved; an ESPN league is read by their own browser.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import TYPE_CHECKING

from fastapi import BackgroundTasks, FastAPI, Request

from ontheclock.account_data import caller_key, forget_if_deleted
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.api.security import Caller
from ontheclock.api.waivers import get_game_lines
from ontheclock.lineups.advice import Advice
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.record import Advised, Man, advised
from ontheclock.lineups.record_store import RecordStore
from ontheclock.saved_league import SavedLeagues

if TYPE_CHECKING:
    from ontheclock.api.lineup import LineupOut, LineupPlayerOut, LineupSwapOut

log = logging.getLogger(__name__)

AlertKeeper = Callable[[int, League, LineupWeek, Advice, Mapping[str, datetime], datetime], None]


def get_record_of(app: FastAPI) -> RecordStore:
    store: RecordStore | None = getattr(app.state, "advice_record", None)
    if store is None:
        store = app.state.advice_record = RecordStore(None)
    return store


def alert_keeper(app: FastAPI) -> AlertKeeper:
    """What the phone alerts call with each league they work out. Blocks: call in a thread."""

    def keep(
        account: int,
        league: League,
        week: LineupWeek,
        advice: Advice,
        kickoffs: Mapping[str, datetime],
        now: datetime,
    ) -> None:
        if league.platform not in ("sleeper", "espn"):
            return  # nothing Yahoo says is saved
        swaps = advised(week, advice, kickoffs, now)
        get_record_of(app).keep(
            caller_key(account), league.platform, league.league_id, week, swaps, kickoffs, now
        )

    return keep


def kept_under(caller: Caller) -> str:
    """Whose rows these are. Without an account ``caller.key`` is the client's address,
    which must not be written down, so the server's owner has one name."""
    return "local" if caller.account is None else caller.key


def _man(player: LineupPlayerOut) -> Man:
    return Man(player.player_id, player.name, player.position, player.team)


def _from_answer(
    out: LineupOut, kickoffs: Mapping[str, datetime], now: datetime
) -> tuple[Advised, ...]:
    """:func:`~ontheclock.lineups.record.advised`, read from the answer that was sent."""
    fixes: list[tuple[LineupSwapOut, bool]] = [(h.fix, True) for h in out.holes if h.fix]
    found: list[Advised] = []
    for swap, fix in [*fixes, *((change, False) for change in out.changes)]:
        if swap.start is None:
            continue
        players = [p for p in (swap.start, swap.sit) if p is not None]
        times = [t for p in players if (t := kickoffs.get(p.team or "")) is not None]
        closes = min(times, default=None)
        if any(p.locked for p in players) or (closes is not None and closes <= now):
            continue
        found.append(
            Advised(
                start=_man(swap.start),
                sit=None if swap.sit is None else _man(swap.sit),
                points=swap.points_change,
                out=fix,
                closes=closes,
            )
        )
    return tuple(found)


async def _own_sleeper_team(request: Request, account: int, user: str) -> bool:
    """Whether ``user`` is a Sleeper name this account saved: the league it follows, or one
    it has phone alerts for. Anyone's team can be looked up; only one's own is kept."""
    names: list[str] = []
    accounts = getattr(request.app.state, "accounts", None)
    if accounts is not None:
        choice = await asyncio.to_thread(SavedLeagues(accounts).get, account)
        if choice is not None and choice.username:
            names.append(choice.username)
    alerts: PushStore | None = getattr(request.app.state, "alerts_store", None)
    if alerts is not None:
        watched = await asyncio.to_thread(alerts.leagues, account)
        names += [league.username for league in watched if league.platform == "sleeper"]
    return user.casefold() in {name.casefold() for name in names}


async def _keep(
    request: Request,
    platform: str,
    league_id: str,
    week: LineupWeek,
    out: LineupOut,
    user: str | None,
) -> None:
    caller = getattr(request.state, "caller", None)
    if not isinstance(caller, Caller):
        return
    account = caller.account
    try:
        someone_elses = (
            user is not None
            and account is not None
            and not await _own_sleeper_team(request, account.id, user)
        )
        if someone_elses:
            return
        games = await get_game_lines(request).week(week.season, week.week)
        if games is None:
            return  # without the kickoffs, what could still be changed isn't known
        kickoffs = {team: game.kickoff for team, game in games.games.items()}
        now = get_game_lines(request).now()
        swaps = _from_answer(out, kickoffs, now)
        store = get_record_of(request.app)
        await asyncio.to_thread(
            store.keep, kept_under(caller), platform, league_id, week, swaps, kickoffs, now
        )
        await forget_if_deleted(request.app, account)
    except Exception as exc:
        # The answer is already sent; a full disk or a slow read must not fail anything.
        log.warning("lineup advice wasn't kept (%s)", type(exc).__name__)


def keep_after(
    request: Request,
    background: BackgroundTasks,
    platform: str,
    league_id: str,
    week: LineupWeek,
    out: LineupOut,
    user: str | None = None,
) -> None:
    """Keep ``out``'s advice once it has been sent. ``user``: the Sleeper name asked for."""
    background.add_task(_keep, request, platform, league_id, week, out, user)
