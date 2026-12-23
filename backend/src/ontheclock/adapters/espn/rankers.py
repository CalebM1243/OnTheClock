"""ESPN's named analysts' own preseason draft ranks, read once a day in August.

ESPN's open default-league address carries, on each player, ``player.rankings["0"]``:
one entry per ranking list before the season starts (``"0"`` is the pre-season key; the
other keys are weeks). Each entry has ``rankType`` (``PPR``, ``STANDARD``...), ``slotId``
(the position the place is within), ``rankSourceId``, ``rank`` and ``averageRank``.

``rankSourceId`` **0 is ESPN's own average** and has ``rank`` 0: it is kept as sent and
0 is never a place. Named analysts: 3 Karabell, 5 Cockcroft, 6 Yates, 7 Clay, 9 Bowen,
10 Dopp, 11 Moody, 12 Loza. An id that is not in the table is kept too (ESPN may add
analysts). Places are **within position**: group by (``rankType``, ``slotId``), never
across them.

ESPN wipes these lists when the next season starts, so the only way to study whether the
best few rankers beat the crowd is to save each list, dated, every year. The read is the
same for everyone (no login, nothing about a user) and is not published API: it can change
without notice, so the shape is checked and a changed answer saves nothing.

The lists are for private measurement. They are never committed, shown or used by advice.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from ontheclock import __version__
from ontheclock.adapters.espn.projections import BASE_URL, read_limited

MAX_BYTES = 40_000_000
"""December's answer for 700 players was 27.4 MB, because it holds every week."""
FILTER = json.dumps(
    {"players": {"limit": 700, "sortPercOwned": {"sortAsc": False, "sortPriority": 1}}},
    separators=(",", ":"),
)
ANALYSTS = {
    3: "Karabell",
    5: "Cockcroft",
    6: "Yates",
    7: "Clay",
    9: "Bowen",
    10: "Dopp",
    11: "Moody",
    12: "Loza",
}
"""ESPN's named analysts by ``rankSourceId``; 0 is ESPN's average."""
MIN_ANALYSTS = 3
MIN_RANKED = 150
"""A shape check: at least this many analysts (not id 0) each rank this many players in PPR."""
MAX_PLAYERS = 1_000
KEPT_FIELDS = ("rankType", "slotId", "rankSourceId", "rank", "averageRank")

Fetch = Callable[[int], Awaitable[bytes]]
"""``season`` -> the body ESPN answers. Raises on any failure."""


def http_fetch(
    *, base_url: str = BASE_URL, transport: httpx.AsyncBaseTransport | None = None
) -> Fetch:
    async def fetch(season: int) -> bytes:
        url = f"{base_url}/apis/v3/games/ffl/seasons/{season}/segments/0/leaguedefaults/3"
        headers = {
            "X-Fantasy-Filter": FILTER,
            "Accept": "application/json",
            "User-Agent": f"ontheclock/{__version__}",
        }
        return await read_limited(
            url,
            params={"view": "kona_player_info", "scoringPeriodId": "0"},
            headers=headers,
            max_bytes=MAX_BYTES,
            transport=transport,
        )

    return fetch


def _int(value: Any) -> bool:
    return type(value) is int


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _entry(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    kind = raw.get("rankType")
    if not (isinstance(kind, str) and 0 < len(kind) <= 20):
        return None
    if not (_int(raw.get("slotId")) and _int(raw.get("rankSourceId"))):
        return None
    if not _int(raw.get("rank")):
        return None
    average = raw.get("averageRank")
    if average is not None and not _number(average):
        return None
    return {field: raw.get(field) for field in KEPT_FIELDS}


def parse(body: bytes) -> tuple[list[dict[str, Any]], str]:
    """The players kept (id, position id and the pre-season rank entries) and a short
    note ("8 analysts"). Raises ``ValueError`` when the answer is not in the shape this
    reads, or too few analysts rank enough players: nothing is then kept."""
    payload = json.loads(body)
    listed = payload.get("players") if isinstance(payload, dict) else None
    if not isinstance(listed, list) or not listed:
        raise ValueError("ESPN's answer lists no players")
    kept: list[dict[str, Any]] = []
    ranked: dict[int, set[int]] = {}
    for row in listed[:MAX_PLAYERS]:
        if not isinstance(row, dict) or not _int(row.get("id")):
            continue
        player = row.get("player")
        rankings = player.get("rankings") if isinstance(player, dict) else None
        entries = rankings.get("0") if isinstance(rankings, dict) else None
        if not isinstance(entries, list):
            continue
        made = [e for e in map(_entry, entries) if e is not None]
        if not made:
            continue
        position = player.get("defaultPositionId") if isinstance(player, dict) else None
        kept.append(
            {
                "id": row["id"],
                "pos": position if _int(position) else None,
                "ranks": sorted(
                    made, key=lambda e: (e["rankType"], e["slotId"], e["rankSourceId"], e["rank"])
                ),
            }
        )
        for entry in made:
            if entry["rankType"] == "PPR" and entry["rankSourceId"] != 0 and entry["rank"] > 0:
                ranked.setdefault(entry["rankSourceId"], set()).add(row["id"])
    enough = sorted(source for source, ids in ranked.items() if len(ids) >= MIN_RANKED)
    if len(enough) < MIN_ANALYSTS:
        raise ValueError(
            f"only {len(enough)} analysts rank {MIN_RANKED} players or more in PPR "
            f"(need {MIN_ANALYSTS})"
        )
    kept.sort(key=lambda p: p["id"])
    return kept, f"{len(enough)} analysts"
