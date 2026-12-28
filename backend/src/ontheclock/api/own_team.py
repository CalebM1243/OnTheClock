"""Whose team it is: what is kept about an answer (the lineup advice, the advised pickups) is
kept for a person's own team only."""

from __future__ import annotations

import asyncio

from fastapi import Request

from ontheclock.alerts_push.store import PushStore
from ontheclock.api.security import Caller
from ontheclock.saved_league import SavedLeagues


def kept_under(caller: Caller) -> str:
    """Whose rows these are. Without an account ``caller.key`` is the client's address,
    which must not be written down, so the server's owner has one name."""
    return "local" if caller.account is None else caller.key


async def own_sleeper_team(request: Request, account: int, user: str) -> bool:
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
