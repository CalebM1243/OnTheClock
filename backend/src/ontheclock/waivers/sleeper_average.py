"""This week's number in a Sleeper league: the average of Sleeper's and ESPN's
projection (docs/LINEUP.md, "ESPN's number"). Used by the Lineup tab and the kickoff
alert. The Waivers tab and the player view print it too (:meth:`SleeperAverage.held`), but
their advice, like trades, keeps Sleeper's number.

ESPN's projected stat line replaces Sleeper's for the stats both sites project
(:data:`~ontheclock.adapters.espn.projections.STAT_KEYS`), and the league's own scoring
pays both. Stats ESPN's line lacks count as 0; every other stat keeps Sleeper's value.
Sleeper repeats a catch as ``bonus_rec_rb`` / ``bonus_rec_wr`` / ``bonus_rec_te``: the
one the row has is set to ESPN's catches too, or a tight-end-premium league is half
wrong.

Sleeper's alone, per player, when: ESPN has no number (its total is 0 or missing: ESPN
shows 0 for anyone who isn't playing), Sleeper's is 0, there is no sure match, or the
player isn't a QB, RB, WR or TE. Everywhere, when ESPN couldn't be read in time.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace

from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.espn.projections import (
    LINEUP_POSITIONS,
    STAT_KEYS,
    EspnProjection,
    EspnProjections,
    EspnWeek,
)
from ontheclock.adapters.sleeper.projections import (
    STANDARD,
    SleeperStatRow,
    league_points,
    league_table,
)
from ontheclock.domain.models import ScoringSettings
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.waivers.live import LivePlayer

BONUS_RECEPTIONS = ("bonus_rec_rb", "bonus_rec_wr", "bonus_rec_te")
_log = logging.getLogger(__name__)


def espn_row(row: SleeperStatRow, espn: EspnProjection) -> SleeperStatRow:
    """A copy of Sleeper's ``row`` with ESPN's stat line in place of its own. ``pts_std``
    moves by what standard scoring pays for the change, so the row scores as the stats
    say (:func:`~ontheclock.adapters.sleeper.projections.league_points` starts from it)."""
    stats = dict(row.stats)
    standard = stats.get("pts_std")
    for stat_id, key in STAT_KEYS.items():
        if stat_id not in espn.stats and key not in stats:
            continue
        new = espn.stats.get(stat_id, 0.0)
        if standard is not None:
            standard += STANDARD.get(key, 0.0) * (new - stats.get(key, 0.0))
        stats[key] = new
    if standard is not None:
        stats["pts_std"] = standard
    for key in BONUS_RECEPTIONS:
        if key in stats:
            stats[key] = stats.get("rec", 0.0)
    return row.model_copy(update={"stats": stats})


def espn_by_sleeper_id(espn: EspnWeek, index: SleeperIndex) -> dict[str, EspnProjection]:
    """ESPN's players by Sleeper id: ESPN id from Sleeper's player list, then name,
    position and team (as the ESPN league's news does). A Sleeper player two ESPN players
    claim is believed for neither."""
    found: dict[str, EspnProjection] = {}
    doubled: set[str] = set()
    for projection in espn.players.values():
        match = index.by_espn_id(projection.espn_id)
        if match is None:
            match = index.by_name(projection.name, projection.position, projection.team)
        if match is None or match.position != projection.position:
            continue
        if match.player_id in found:
            doubled.add(match.player_id)
        found[match.player_id] = projection
    for player_id in doubled:
        del found[player_id]
    return found


def average_players(
    players: Mapping[str, LivePlayer],
    rows: Sequence[SleeperStatRow],
    espn: EspnWeek,
    index: SleeperIndex,
    scoring: ScoringSettings,
) -> dict[str, LivePlayer]:
    """``players`` with ``this_week`` the average of Sleeper's and ESPN's number (and
    ``averaged`` set) wherever both have one. ``players`` is not changed."""
    table = league_table(scoring)
    matched = espn_by_sleeper_id(espn, index)
    by_id = {row.player_id: row for row in rows}
    out = dict(players)
    for player_id, player in players.items():
        projection = matched.get(player_id)
        row = by_id.get(player_id)
        if (
            projection is None
            or row is None
            or player.position not in LINEUP_POSITIONS
            or not player.this_week > 0
        ):
            continue
        points = league_points(espn_row(row, projection), table)
        if points is None or not points > 0:
            continue
        out[player_id] = replace(player, this_week=(player.this_week + points) / 2, averaged=True)
    return out


class SleeperAverage:
    """Reads ESPN's week and averages it in; hands back the players as they were when
    anything is missing, slow or wrong."""

    def __init__(
        self,
        espn: EspnProjections,
        players: Callable[[], SleeperPlayerList | None],
        *,
        wait_seconds: float = 3.0,
    ) -> None:
        self._espn = espn
        self._players = players
        self._wait = wait_seconds

    async def warm(self, season: str, week: int) -> None:
        """Read ESPN's week ahead of the first page that averages it in. Never raises."""
        try:
            if season.isdecimal():
                await self._espn.week(int(season), week)
        except Exception as exc:  # an extra
            _log.info("ESPN's week could not be warmed (%s)", type(exc).__name__)

    def held(self, season: str, week: int) -> bool:
        """Whether a copy of ESPN's week is already held: a page that only prints the
        average asks first, so it never reads ESPN itself."""
        return season.isdecimal() and self._espn.held(int(season), week) is not None

    async def apply(
        self,
        players: dict[str, LivePlayer],
        rows: Sequence[SleeperStatRow],
        season: str,
        week: int,
        scoring: ScoringSettings,
        *,
        held_only: bool = False,
    ) -> dict[str, LivePlayer]:
        """Never raises. Waits at most ``wait_seconds`` for the player list, then at most
        ESPN's own wait for ESPN (the held copy is used when that runs out).
        ``held_only``: use the copy held, however soon it is due to be read again."""
        if not season.isdecimal():
            return players
        try:
            listed = self._players()
            async with asyncio.timeout(self._wait):
                index = None if listed is None else await listed.index()
            if index is None:
                return players
            # ESPN's own wait (EspnProjections.wait_seconds) bounds this: a limit around it
            # here would end first and throw away the copy it holds when ESPN is slow.
            espn = (
                self._espn.held(int(season), week)
                if held_only
                else await self._espn.week(int(season), week)
            )
            if espn is None or (espn.season, espn.week) != (int(season), week):
                return players
            return await asyncio.to_thread(average_players, players, rows, espn, index, scoring)
        except Exception as exc:  # an extra: Sleeper's number alone is the fallback
            _log.warning("ESPN's number could not be averaged in (%s)", type(exc).__name__)
            return players
