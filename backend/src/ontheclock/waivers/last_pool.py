"""An ESPN read that came without free agents, filled in from the league's last read.

The extension reads a league and its free agents in two requests. When ESPN doesn't give the
second one, the read still arrives with the rosters, and would replace the last one with a
league in which nobody can be picked up. The rosters are the news in it: the free agents of
the last read of the same week stay, without anyone who is on a team now. What ESPN said of
them then (free, or on waivers until when) is brought up to now, because the read they are put
in counts as new. Pure: no I/O.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from ontheclock.adapters.espn.mapping import defense_team, nfl_team
from ontheclock.waivers.addable import Add, espn_addable
from ontheclock.waivers.espn import MAX_PLAYERS
from ontheclock.waivers.matchup import WeekLines


def _ids_on_teams(read: dict[str, Any]) -> set[int]:
    return {player for team in read["teams"] for player in team["players"]}


def _free(read: dict[str, Any]) -> list[dict[str, Any]]:
    taken = _ids_on_teams(read)
    return [player for player in read["players"] if player["id"] not in taken]


def _up_to_now(
    pool: list[dict[str, Any]], read_at: datetime, now: datetime, games: WeekLines | None
) -> list[dict[str, Any]]:
    """``pool``, as read at ``read_at``, with who can be added as of ``now``: free once his
    waivers have run, and not known once his game has started."""
    facts = {
        str(p["id"]): (
            p.get("status"),
            p.get("waiverProcessDate"),
            defense_team(p["id"]) or nfl_team(p.get("proTeamId")),
        )
        for p in pool
    }
    found = espn_addable(facts, read_at, now, games)
    status = {Add.NOW: "FREEAGENT", Add.UNKNOWN: None}
    return [
        p if (add := found[str(p["id"])]) not in status else p | {"status": status[add]}
        for p in pool
    ]


def with_last_pool(
    sent: bytes, last: bytes, read_at: datetime, now: datetime, games: WeekLines | None
) -> bytes:
    """``sent``, with ``last``'s free agents when it has none of its own. Both are uploads
    that were already checked; ``last``, read at ``read_at``, is empty when there is none to
    go by. ``games``: the week's schedule."""
    if not last:
        return sent
    new, before = json.loads(sent), json.loads(last)
    if (new["season"], new["period"]) != (before["season"], before["period"]) or _free(new):
        return sent
    known = _ids_on_teams(new) | {player["id"] for player in new["players"]}
    pool = [player for player in _free(before) if player["id"] not in known]
    if not pool:
        return sent
    new["players"] = [*new["players"], *_up_to_now(pool, read_at, now, games)][:MAX_PLAYERS]
    return json.dumps(new, separators=(",", ":")).encode()
