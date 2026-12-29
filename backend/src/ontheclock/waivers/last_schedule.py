"""An ESPN read that came without its schedule, filled in from the league's last read (#1762).

The extension reads a league and its schedule in two requests. When ESPN doesn't give the
second one, the read still arrives with the rosters and scores, but names no opponent, and
would replace the last one. Who plays whom doesn't change within a week, so the opponent of
the last read of the same week stays. A bye has no opponent in either read, so it stays a
bye. Pure: no I/O.
"""

from __future__ import annotations

import json


def with_last_opponent(sent: bytes, last: bytes) -> bytes:
    """``sent``, with ``last``'s opponent when it names none. Both are uploads that were
    already checked; ``last`` is empty when there is none to go by."""
    if not last:
        return sent
    new, before = json.loads(sent), json.loads(last)
    other = before.get("opponentTeamId")
    same = all(new[key] == before[key] for key in ("season", "period", "teamId"))
    if not same or other is None or new.get("opponentTeamId") is not None:
        return sent
    if other not in {team["id"] for team in new["teams"]}:
        return sent
    new["opponentTeamId"] = other
    if before.get("matchupWeeks") is not None:
        new["matchupWeeks"] = before["matchupWeeks"]
    return json.dumps(new, separators=(",", ":")).encode()
