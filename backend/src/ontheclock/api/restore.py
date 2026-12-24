"""Working a saved ESPN league read out again after a restart
(:mod:`ontheclock.league_copies`): the same steps as the route that took it."""

from __future__ import annotations

from fastapi import FastAPI

from ontheclock.api import practice, rivalries, scouting, transactions, waivers
from ontheclock.league_copies import Apply, Copy, Kind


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
    }[copy.kind]
    return await work(app, caller, copy, age)
