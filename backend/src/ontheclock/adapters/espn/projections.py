"""ESPN's public projections for one NFL week, read by the server itself.

Where it comes from: ESPN's own fantasy site serves the numbers its apps show for every
player, with no login, from the default-league endpoint (the same one
:mod:`ontheclock.adapters.espn.rankings` mentions)::

    GET https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/<season>
        /segments/0/leaguedefaults/3?view=kona_player_info

with an ``X-Fantasy-Filter`` header that asks for week ``<season><week>``'s projected
stat lines (``statSourceId`` 1 is the projection, ``statSplitTypeId`` 1 is a single
week). Read on 23 December 2026 the answer for 600 players was 9 MB. It is **not**
published API: it can change or stop without notice, so everything here is checked and
nothing here may ever raise into a page (:meth:`EspnProjections.week` returns ``None``).

The read is one shared one for every league: kept ten minutes, one read at a time, a
size limit, a timeout, and no new try for a minute after a failure. A caller waits at
most :data:`WAIT_SECONDS` for it; a slower read carries on and serves the next ask. A
copy older than :data:`USABLE_SECONDS` is not used. No user or league data is sent: the
request is the same for everyone.

ESPN reads 0 for a player who isn't playing, so a total of 0 means *not known*; such a
row is left out here and the caller keeps Sleeper's number.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, TypeGuard

import httpx

from ontheclock import __version__, outside
from ontheclock.adapters.espn.mapping import POSITIONS, nfl_team
from ontheclock.adapters.read_status import ReadStatus
from ontheclock.domain.enums import Position
from ontheclock.sessions.tasks import looked_at

BASE_URL = "https://lm-api-reads.fantasy.espn.com"
"""ESPN's read-only fantasy host (no login)."""
MAX_BYTES = 40_000_000
"""The answer for 600 players was 9 MB; four times that is not this answer."""
MAX_PLAYERS = 1_000
"""The most players asked for and read."""
READ_SECONDS = 30.0
"""The longest the whole read may take, however many callers are waiting."""
WAIT_SECONDS = 3.0
"""The longest any caller waits for ESPN before using Sleeper's number alone."""
KEEP_SECONDS = 10 * 60.0
"""How long a read is served without asking ESPN again."""
USABLE_SECONDS = 6 * 3600.0
"""A copy older than this (a re-read keeps failing) is not used."""
RETRY_SECONDS = 60.0
"""After a failed read, how long answers go without asking ESPN again."""
KEPT_WEEKS = 3
"""Weeks held at once (a week changes on Tuesday; two or three is plenty)."""

LINEUP_POSITIONS = frozenset({Position.QB, Position.RB, Position.WR, Position.TE})

STAT_KEYS: Mapping[int, str] = MappingProxyType(
    {
        0: "pass_att",
        1: "pass_cmp",
        2: "pass_inc",
        3: "pass_yd",
        4: "pass_td",
        19: "pass_2pt",
        20: "pass_int",
        64: "pass_sack",
        211: "pass_fd",
        23: "rush_att",
        24: "rush_yd",
        25: "rush_td",
        26: "rush_2pt",
        212: "rush_fd",
        53: "rec",
        42: "rec_yd",
        43: "rec_td",
        44: "rec_2pt",
        58: "rec_tgt",
        213: "rec_fd",
        68: "fum",
        72: "fum_lost",
    }
)
"""ESPN's stat id -> Sleeper's key, for the stats both sites project (the ones tested,
docs/LINEUP.md). Not here, on purpose: ESPN's yardage bonuses (17, 18, 37, 38, 56, 57),
which Sleeper doesn't project, so only one side would be paid for them."""

_log = logging.getLogger(__name__)

Fetch = Callable[[int, int], Awaitable[bytes]]
"""``(season, week)`` -> the body ESPN answers. Raises on any failure."""


@dataclass(frozen=True, slots=True)
class EspnProjection:
    """One player's projected line for the week, as ESPN lists it."""

    espn_id: int
    name: str
    position: Position
    team: str | None
    total: float
    """ESPN's own total in its default scoring (always above 0 here)."""
    stats: Mapping[int, float]
    """Projected amount by ESPN stat id."""


@dataclass(frozen=True, slots=True)
class EspnWeek:
    season: int
    week: int
    players: Mapping[int, EspnProjection]
    """Quarterbacks, backs, receivers and tight ends with a projection, by ESPN id."""


@dataclass(frozen=True)
class _Kept:
    week: EspnWeek
    at: float


def filter_header(season: int, week: int) -> str:
    """The ``X-Fantasy-Filter`` value for one week: the lineup positions' slots, the
    projection (source 1) of period ``<season><week>``, most owned first (ESPN needs a
    sort with a limit)."""
    return json.dumps(
        {
            "players": {
                "filterSlotIds": {"value": [0, 2, 4, 6]},
                "filterStatsForExternalIds": {"value": [f"{season}{week}"]},
                "filterStatsForSourceIds": {"value": [1]},
                "limit": 600,
                "offset": 0,
                "sortPercOwned": {"sortAsc": False, "sortPriority": 1},
            }
        },
        separators=(",", ":"),
    )


def parse(body: bytes, season: int, week: int) -> EspnWeek:
    """The week's projections from ESPN's answer. Raises ``ValueError`` when the answer
    isn't in the shape this reads (no players at all, or none with this week's line):
    a change on ESPN's side must be loud, not a week of silent zeros."""
    payload = json.loads(body)
    listed = payload.get("players") if isinstance(payload, dict) else None
    if not isinstance(listed, list) or not listed:
        raise ValueError("ESPN's answer lists no players")
    found: dict[int, EspnProjection] = {}
    for row in listed[:MAX_PLAYERS]:
        made = _projection(row, season, week)
        if made is not None:
            found[made.espn_id] = made
    if not found:
        raise ValueError("ESPN's answer has no projection for this week")
    return EspnWeek(season, week, MappingProxyType(found))


def _projection(row: object, season: int, week: int) -> EspnProjection | None:
    if not isinstance(row, dict) or type(row.get("id")) is not int:
        return None
    player = row.get("player")
    if not isinstance(player, dict):
        return None
    position = POSITIONS.get(player.get("defaultPositionId"))  # type: ignore[arg-type]
    name = player.get("fullName")
    if position not in LINEUP_POSITIONS or not isinstance(name, str) or not name.strip():
        return None
    pro_team = player.get("proTeamId")
    for entry in player.get("stats") or ():
        if not isinstance(entry, dict) or not _is_this_week(entry, season, week):
            continue
        total, raw = entry.get("appliedTotal"), entry.get("stats")
        if not _amount(total) or total <= 0 or not isinstance(raw, dict):
            return None  # ESPN's 0 is "not known", never "worth 0"
        stats: dict[int, float] = {}
        for key, value in raw.items():
            if isinstance(key, str) and key.isdecimal() and _amount(value):
                stats[int(key)] = float(value)
        return EspnProjection(
            row["id"],
            name.strip(),
            position,
            nfl_team(pro_team) if isinstance(pro_team, int) else None,
            float(total),
            MappingProxyType({sid: stats[sid] for sid in STAT_KEYS if sid in stats}),
        )
    return None


def _is_this_week(entry: Mapping[str, Any], season: int, week: int) -> bool:
    return (
        entry.get("statSourceId") == 1
        and entry.get("statSplitTypeId") == 1
        and entry.get("scoringPeriodId") == week
        and entry.get("seasonId", season) == season
    )


def _amount(value: object) -> TypeGuard[int | float]:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


async def read_limited(
    url: str,
    *,
    params: Mapping[str, str],
    headers: Mapping[str, str],
    max_bytes: int | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bytes:
    """One GET, streamed and stopped at ``max_bytes`` (default :data:`MAX_BYTES`;
    raises ``ValueError`` past it)."""
    max_bytes = MAX_BYTES if max_bytes is None else max_bytes
    async with (
        httpx.AsyncClient(
            transport=transport,
            timeout=httpx.Timeout(READ_SECONDS, connect=10.0),
            follow_redirects=False,
        ) as client,
        client.stream("GET", url, params=dict(params), headers=dict(headers)) as response,
    ):
        response.raise_for_status()
        declared = response.headers.get("content-length", "")
        if declared.isdecimal() and int(declared) > max_bytes:
            raise ValueError("ESPN's answer is too large")
        body = bytearray()
        async for chunk in response.aiter_bytes():
            body += chunk
            if len(body) > max_bytes:
                raise ValueError("ESPN's answer is too large")
        return bytes(body)


def http_fetch(
    *, base_url: str = BASE_URL, transport: httpx.AsyncBaseTransport | None = None
) -> Fetch:
    """The real read: one GET, streamed, stopped at :data:`MAX_BYTES`."""

    async def fetch(season: int, week: int) -> bytes:
        url = f"{base_url}/apis/v3/games/ffl/seasons/{season}/segments/0/leaguedefaults/3"
        headers = {
            "X-Fantasy-Filter": filter_header(season, week),
            "Accept": "application/json",
            "User-Agent": f"ontheclock/{__version__}",
        }
        return await read_limited(
            url, params={"view": "kona_player_info"}, headers=headers, transport=transport
        )

    return fetch


class EspnProjections:
    """The week's ESPN projections, shared by every league. Never raises."""

    def __init__(
        self,
        fetch: Fetch | None = None,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        wait_seconds: float = WAIT_SECONDS,
        read_seconds: float = READ_SECONDS,
    ) -> None:
        self._fetch = fetch or http_fetch()
        self._monotonic = monotonic
        self._wait = wait_seconds
        self._read_seconds = read_seconds
        self._kept: dict[tuple[int, int], _Kept] = {}
        self._reading: dict[tuple[int, int], asyncio.Task[EspnWeek | None]] = {}
        self._failed: float | None = None
        self.status = ReadStatus(source=outside.ESPN)
        """Whether the last read worked (``/healthz``)."""
        self.reads = 0
        """How many reads were started (for tests and logs)."""

    def held(self, season: int, week: int) -> EspnWeek | None:
        """The copy held, if it is young enough to use."""
        kept = self._kept.get((season, week))
        if kept is None or self._monotonic() - kept.at >= USABLE_SECONDS:
            return None
        return kept.week

    async def week(self, season: int, week: int) -> EspnWeek | None:
        """ESPN's projections for ``week``, or ``None`` (not read, slow, failed, too old
        or changed in shape): the caller then uses Sleeper's number alone. Waits at most
        ``wait_seconds``."""
        key = (season, week)
        kept = self._kept.get(key)
        now = self._monotonic()
        if kept is not None and now - kept.at < KEEP_SECONDS:
            return kept.week
        usable = self.held(season, week)
        if self._failed is not None and now - self._failed < RETRY_SECONDS:
            return usable
        task = self._reading.get(key)
        if task is None or task.done():
            self.reads += 1
            task = asyncio.create_task(self._read(season, week), name="espn-projections")
            task.add_done_callback(looked_at)
            self._reading[key] = task
        try:
            fresh = await asyncio.wait_for(asyncio.shield(task), self._wait)
        except TimeoutError:
            _log.warning("ESPN's projections are taking long; Sleeper's numbers are used")
            return usable
        except Exception:  # _read never raises; a cancelled caller is not ours to hide
            return usable
        return fresh if fresh is not None else usable

    async def _read(self, season: int, week: int) -> EspnWeek | None:
        key = (season, week)
        try:
            body = await asyncio.wait_for(self._fetch(season, week), self._read_seconds)
            made = await asyncio.to_thread(parse, body, season, week)
        except Exception as exc:  # an extra: it must never fail a page
            _log.warning("ESPN's projections could not be read (%s)", type(exc).__name__)
            self._failed = self._monotonic()
            self.status.bad()
            return None
        finally:
            if self._reading.get(key) is asyncio.current_task():
                del self._reading[key]
        self.status.good()
        self._kept[key] = _Kept(made, self._monotonic())
        for old in sorted(self._kept, reverse=True)[KEPT_WEEKS:]:
            del self._kept[old]
        return made
