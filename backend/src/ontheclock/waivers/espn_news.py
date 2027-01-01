"""Sleeper's part in a kept ESPN league: today's injury news (docs/WAIVERS.md, "Injury
news") and this week's projections, averaged with ESPN's ("This week's number").

An ESPN league is only as fresh as the last time it was open on ESPN, so its injury
statuses are frozen then. Sleeper's weekly projections, which the server already reads
for Sleeper leagues, carry every player's status as it is now and when news about him
last changed. Where that news is newer than the ESPN read, Sleeper's status is used.
ESPN's rosters stay. Its projections are the league's own, in its own scoring; Sleeper's
are scored by the same rules before the two are averaged.

Players are matched as the draft feed matches them (ESPN id from Sleeper's player list,
then name, position and team). No sure match, no row this week or no news since the
read: ESPN's status stays. It is an extra: a slow or failed read changes nothing.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Coroutine, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from ontheclock.adapters.espn.mapping import POSITIONS, defense_team, map_scoring, nfl_team
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.espn.schemas import EspnScoringItem
from ontheclock.adapters.sleeper.projections import SleeperStatRow, league_points, league_table
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import name_key, normalize_team
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.sessions.tasks import looked_at
from ontheclock.waivers.defenders import Defender
from ontheclock.waivers.espn import (
    AVERAGED,
    INJURY,
    EspnSnapshotPlayer,
    EspnSnapshotScoringItem,
    SleeperStatus,
)
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.live import RESERVE_STATUSES, STATUS_CHANCE
from ontheclock.waivers.service import MAX_WEEK, WaiverService

READ_SECONDS = 3.0
"""The longest an ESPN answer waits for Sleeper; a slower read carries on and serves
the next ask."""
STATE_SECONDS = 5 * 60.0
"""How long the NFL week is kept."""
RETRY_SECONDS = 60.0
"""After a failed read, how long answers go without asking Sleeper again."""
CLEAR_AFTER = timedelta(hours=24)
"""News that makes a player healthier than ESPN had him counts only this long after the
read. ``news_updated`` moves for any news (a role, a depth chart) and Sleeper's status can
lag ESPN's, and clearing an injury wrongly costs more than missing a recovery. A judgement,
not measured: there are no past weeks with both sources to measure it on."""
_log = logging.getLogger(__name__)


DEFENSIVE = frozenset({Position.DL, Position.LB, Position.DB})
WEEKS_AHEAD = 2
PAST_SEASON = 99
"""``EspnNews.week_now`` once the season is over: later than any week a league plays."""


@dataclass(frozen=True)
class News:
    moved_on: bool
    """The NFL has passed the week the league was read in: its moves are last week's."""
    rows: Mapping[str, SleeperStatRow]
    """This week's rows by Sleeper player id (empty when ``moved_on``)."""
    read_at: datetime | None
    players: SleeperIndex | None
    history: Knowledge | None = None
    """This season's games before ``week``, for who has missed how many."""
    week: int = 0


class EspnNews:
    def __init__(
        self,
        waivers: WaiverService,
        players: SleeperPlayerList | None,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        read_seconds: float = READ_SECONDS,
    ) -> None:
        self._waivers = waivers
        self._players = players
        self._monotonic = monotonic
        self._read_seconds = read_seconds
        self._state: tuple[str, str, int, float] | None = None
        """``(season, season type, week, when read)``."""
        self._failed: float | None = None
        self._tasks: set[asyncio.Task[Any]] = set()

    async def read(self, season: int, week: int, max_age: float) -> News | None:
        """News for a league read in ``week`` of ``season``, the projections at most
        ``max_age`` seconds old. ``None``: Sleeper can't be had now. Never raises."""
        if self._failed is not None and self._monotonic() - self._failed < RETRY_SECONDS:
            return None
        deadline = self._monotonic() + self._read_seconds
        task = self._start(self._read(season, week, max_age), "espn-news")
        try:
            news = await asyncio.wait_for(asyncio.shield(task), self._read_seconds)
        except TimeoutError:
            _log.warning("Sleeper's injury news is taking long; ESPN's statuses are kept")
            return None
        if news is None or news.players is None:
            return news
        # The season's games come after the statuses and never cost them: a slow read
        # carries on for the next ask.
        games = self._start(self._waivers.season_history(str(season), week), "espn-history")
        try:
            history = await asyncio.wait_for(
                asyncio.shield(games), max(0.0, deadline - self._monotonic())
            )
        except TimeoutError:
            _log.warning("this season's games are taking long; reserve odds use one table")
            return news
        return replace(news, history=history, week=week)

    def _start[T](self, work: Coroutine[Any, Any, T], name: str) -> asyncio.Task[T]:
        task = asyncio.create_task(work, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        task.add_done_callback(looked_at)
        return task

    async def _read(self, season: int, week: int, max_age: float) -> News | None:
        try:
            now_season, kind, now_week = await self._nfl_state()
            if now_season.isdecimal() and int(now_season) > season:
                return News(True, {}, None, None)
            if now_season == str(season) and (
                kind == "post" or (kind == "regular" and now_week > week)
            ):
                return News(True, {}, None, None)
            if now_season != str(season) or not 1 <= week <= _last_read(kind, now_week):
                return None  # not being played yet: ESPN's own statuses are kept
            rows, read_at = await self._waivers.week_rows(str(season), week, max_age=max_age)
            players = None if self._players is None else await self._players.index()
        except Exception as exc:  # an extra: it must never fail the page
            _log.warning("Sleeper's injury news could not be read (%s)", type(exc).__name__)
            self._failed = self._monotonic()
            return None
        return News(False, {row.player_id: row for row in rows}, read_at, players)

    async def player_index(self) -> SleeperIndex | None:
        """Sleeper's players, to match ESPN's with; ``None``: they can't be had now.
        Never raises."""
        if self._players is None:
            return None
        try:
            return await asyncio.wait_for(self._players.index(), self._read_seconds)
        except Exception as exc:  # an extra: it must never fail the page
            _log.warning("Sleeper's player list could not be read (%s)", type(exc).__name__)
            return None

    async def defenders(self, season: int, week: int) -> Mapping[str, Defender]:
        """Sleeper's defensive players this week, by its ids: the copy the Sleeper leagues
        use. A read that takes long gets the last good copy (the read serves the next ask);
        empty when there is none."""
        task = self._start(self._waivers.defenders(str(season), week), "espn-defenders")
        try:
            return await asyncio.wait_for(asyncio.shield(task), self._read_seconds)
        except Exception as exc:  # an extra: it must never fail the page
            _log.warning("the defenders' news could not be read (%s)", type(exc).__name__)
            return self._waivers.kept_defenders(str(season), week)

    async def week_now(self, season: int) -> int | None:
        """The NFL week it is now in ``season``: past any league's last week once the
        playoffs are on or a later season has begun; ``None`` when Sleeper can't say."""
        try:
            now_season, kind, week = await asyncio.wait_for(self._nfl_state(), self._read_seconds)
        except Exception:  # an extra: it must never fail the page (a slow read too)
            return None
        if now_season.isdecimal() and int(now_season) > season:
            return PAST_SEASON
        if now_season != str(season):
            return None
        return PAST_SEASON if kind == "post" else week or None

    async def _nfl_state(self) -> tuple[str, str, int]:
        kept = self._state
        if kept is not None and self._monotonic() - kept[3] < STATE_SECONDS:
            return kept[0], kept[1], kept[2]
        state = obj(await self._waivers.client.get_raw_nfl_state())
        season, kind, week = str(state.get("season")), str(state.get("season_type")), 0
        if isinstance(state.get("week"), int):
            week = state["week"]
        self._state = (season, kind, week, self._monotonic())
        return season, kind, week


def _last_read(kind: str, now_week: int) -> int:
    """The last week whose news is read: ESPN's week can be ahead of Sleeper's. All of them
    while Sleeper's calendar has no week in the season."""
    if kind == "regular" and now_week == 0:
        return MAX_WEEK
    return min(now_week + WEEKS_AHEAD, MAX_WEEK)


def sleeper_id(player: EspnSnapshotPlayer, players: SleeperIndex) -> str | None:
    """The Sleeper id of this ESPN player, ``None`` when there is no sure match. Team
    defenses have no injury status and are never matched."""
    if defense_team(player.id) is not None:
        return None
    found = players.by_espn_id(player.id)
    position = POSITIONS.get(player.default_position_id)
    if found is None and position is not None and player.full_name:
        found = players.by_name(player.full_name, position, nfl_team(player.pro_team_id))
    return None if found is None else found.player_id


def newer_statuses(
    players: Sequence[EspnSnapshotPlayer], news: News, read_at: datetime
) -> dict[int, SleeperStatus]:
    """By ESPN id, Sleeper's status of every player with news since ``read_at``; a status
    that makes him healthier only with news :data:`CLEAR_AFTER` past it. Only news counts:
    a row's ``updated_at`` also moves when Sleeper merely projects him again."""
    if news.players is None:
        return {}
    newer: dict[int, SleeperStatus] = {}
    for player in players:
        key = sleeper_id(player, news.players)
        row = None if key is None else news.rows.get(key)
        if row is None or row.player is None:
            continue
        said = row.player
        projected = "pts_std" in row.stats
        if found := _newer(player, said.injury_status, said.news_updated, projected, read_at):
            newer[player.id] = found
    return newer


def _newer(
    player: EspnSnapshotPlayer,
    injury: str | None,
    news_updated: float | None,
    projected: bool,
    read_at: datetime,
) -> SleeperStatus | None:
    read_ms = read_at.timestamp() * 1000
    if news_updated is None or news_updated <= read_ms:
        return None
    status = (injury or "").strip()[:40]
    espn = INJURY.get((player.injury_status or "").upper())
    clear_ms = read_ms + CLEAR_AFTER.total_seconds() * 1000
    if _chance(status) > _chance(espn) and news_updated <= clear_ms:
        return None
    return SleeperStatus(status or None, projected=projected)


def newer_defenders(
    players: Sequence[EspnSnapshotPlayer],
    defenders: Mapping[str, Defender],
    index: SleeperIndex,
    read_at: datetime,
) -> dict[int, SleeperStatus]:
    """:func:`newer_statuses` for the defensive players (issue #1692). By Sleeper's ESPN
    id, else by the same name at the same club when one man fits: names are shared and
    clubs change more often among defenders, and a wrong match benches a healthy one."""
    named: dict[tuple[str, str], list[Defender]] = {}
    for defender in defenders.values():
        if defender.team is not None:
            key = (name_key(defender.name), normalize_team(defender.team) or "")
            named.setdefault(key, []).append(defender)
    newer: dict[int, SleeperStatus] = {}
    for player in players:
        if POSITIONS.get(player.default_position_id) not in DEFENSIVE:
            continue
        known = index.by_espn_id(player.id)
        if known is not None:
            found = defenders.get(known.player_id)
        else:
            club = nfl_team(player.pro_team_id)
            fits = named.get((name_key(player.full_name), club), []) if club else []
            found = fits[0] if len(fits) == 1 else None
        if found is None:
            continue
        # Cleared, he counts at ESPN's average whether or not Sleeper has a number for him
        # yet: ESPN's 0 was for a man who couldn't play, and Sleeper's are never used.
        status = _newer(player, found.injury, found.news_updated, True, read_at)
        if status is not None:
            newer[player.id] = status
    return newer


def week_points(
    players: Sequence[EspnSnapshotPlayer],
    scoring_items: Sequence[EspnSnapshotScoringItem] | None,
    news: News,
) -> dict[int, float]:
    """By ESPN id, Sleeper's projection this week in the league's scoring, for every
    matched QB, RB, WR and TE it projects. Empty without the league's scoring rules
    (an older extension): Sleeper's standard totals are not the league's."""
    if news.players is None or not scoring_items:
        return {}
    scoring, _ = map_scoring(
        [
            EspnScoringItem(
                statId=item.stat_id, points=item.points, pointsOverrides=item.points_overrides
            )
            for item in scoring_items
        ]
    )
    if not scoring.raw:
        return {}
    table = league_table(scoring)
    found: dict[int, float] = {}
    for player in players:
        if POSITIONS.get(player.default_position_id) not in AVERAGED:
            continue
        key = sleeper_id(player, news.players)
        row = None if key is None else news.rows.get(key)
        points = None if row is None else league_points(row, table)
        if points is not None:
            found[player.id] = points
    return found


def with_reserve_facts(
    statuses: Mapping[int, SleeperStatus], players: Sequence[EspnSnapshotPlayer], news: News
) -> dict[int, SleeperStatus]:
    """``statuses`` (:func:`newer_statuses`) with, for each player on reserve, what
    Sleeper says he hurt and how many games he has just missed: what sets the chance he
    comes back (:mod:`ontheclock.waivers.reserve`). No sure match: nothing is added."""
    found = dict(statuses)
    if news.players is None:
        return found
    for player in players:
        seen = found.get(player.id)
        status = INJURY.get((player.injury_status or "").upper()) if seen is None else seen.injury
        if (status or "").strip().lower() not in RESERVE_STATUSES:
            continue
        if (key := sleeper_id(player, news.players)) is None:
            continue
        row = news.rows.get(key)
        body = None if row is None or row.player is None else row.player.injury_body_part
        missed = None
        if news.history is not None:
            streak, _ = news.history.history(key, news.week)
            missed = 0 if streak is None and news.week == 1 else streak
        if body is None and missed is None:
            continue
        if seen is None:
            seen = SleeperStatus(None, projected=False, newer=False)
        found[player.id] = replace(seen, body_part=body and body[:40], missed=missed)
    return found


def with_sleeper_word(
    statuses: Mapping[int, SleeperStatus], players: Sequence[EspnSnapshotPlayer], news: News
) -> dict[int, SleeperStatus]:
    """``statuses`` with, for each matched player who is Questionable once the newer
    news is in, when Sleeper was read and whether it has a number above 0 for him this
    week. Sleeper's read of the inactive list then settles the doubt an old ESPN visit
    leaves (:func:`ontheclock.waivers.espn.live_player`). No sure match, no row or no
    read time: nothing is added. A row without a number counts as no number: he is not
    playing. Whether Sleeper has a number does not depend on the league's scoring."""
    found = dict(statuses)
    if news.players is None or news.read_at is None:
        return found
    for player in players:
        seen = found.get(player.id)
        if seen is not None and seen.newer:
            status = seen.injury
        else:
            status = INJURY.get((player.injury_status or "").upper())
        if (status or "").strip().lower() != "questionable":
            continue
        key = sleeper_id(player, news.players)
        row = None if key is None else news.rows.get(key)
        if row is None:
            continue
        if seen is None:
            seen = SleeperStatus(None, projected=False, newer=False)
        found[player.id] = replace(
            seen, word_at=news.read_at, number=(row.stats.get("pts_std") or 0.0) > 0
        )
    return found


def _chance(status: str | None) -> float:
    return STATUS_CHANCE.get((status or "").strip().lower(), 1.0)
