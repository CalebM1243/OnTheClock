"""The fitted in-season form estimate on a live Sleeper league (issues #353 and #459).

Sleeper's season projection stays where it was at draft day, so
:class:`~ontheclock.waivers.live.LiveKnowledge`, which values every later week from it,
rates players in December as in August. :class:`LiveForm` is the estimate the waiver
and trade backtests use (:mod:`ontheclock.waivers.form`), built from this season's
real weekly stats. It is an :class:`~ontheclock.waivers.knowledge.Outlook`, so it
drops in wherever ``LiveKnowledge`` is read.

The live server uses it with ``sleeper_weight=1``: **this week's** number is Sleeper's
own weekly projection (the same as ``LiveKnowledge``), and **later weeks** come from
form.

How the pieces combine:

* **Points per game**: the form estimate over the weeks already played, starting from
  the season projection (the draft-day view).
* **Chance to play**: a player Sleeper tags out, IR, PUP, suspended or not active
  comes back in later weeks as such players really did
  (:data:`~ontheclock.waivers.live.RETURN_CHANCES`); doubtful and questionable take
  the tag's chance this week. Everyone else takes the fitted chance from his run of
  missed games.
* **This week's projection**: ``sleeper_weight`` blends Sleeper's weekly projection in
  (0: form only; 1: Sleeper only).

:func:`live_form` is pure: given a past week's stats, season projections and
captured weekly projections, it builds the same object for a backtest of that week.
:class:`WeeklyStatsStore` reads and keeps the weeks played from Sleeper for the live
server.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.domain.models import ScoringSettings
from ontheclock.domain.nfl import normalize_team
from ontheclock.waivers.form import chance_to_play
from ontheclock.waivers.knowledge import Estimate, Knowledge, News
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.stats import SeasonStats

MAX_WEEK = 18
LATEST_TTL_SECONDS = 6 * 3600.0
"""The latest week played is read again after this long: stat corrections come in
the days after the games. Earlier weeks are final and never read again."""
CORRECTION_WEEKS = 1
"""How many of the latest weeks played may still change (the NFL's stat corrections
are settled by the next week's games)."""
MAX_CONCURRENT_READS = 3
"""Weeks read from Sleeper at once (a season is about 17 reads the first time)."""


@dataclass(frozen=True)
class LiveForm:
    """The live league's :class:`~ontheclock.waivers.knowledge.Outlook` from the form
    estimate. ``week``: the week being decided; ``knowledge`` holds weeks before it."""

    week: int
    knowledge: Knowledge
    players: Mapping[str, LivePlayer]
    """This week's projections as Sleeper gives them now (with each player's injury
    tag and next-week game), in the league's scoring."""
    sleeper_weight: float = 0.0
    """Share of Sleeper's weekly projection in this week's expected points (0 to 1)."""
    playing: frozenset[str] | None = None
    """NFL teams with a game this week (``None``: not known, every team plays)."""
    healed: frozenset[str] = frozenset()
    """Players taken as if they had not missed a game (see :meth:`healthy`)."""
    _cache: dict[str, float] = field(default_factory=dict, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not 0.0 <= self.sleeper_weight <= 1.0:
            raise ValueError("sleeper_weight must be between 0 and 1")

    def per_game(self, player_id: str, week: int) -> float:
        """Expected points in a game he plays: the form estimate; for a player the
        season shows nothing on (no projection, no game), Sleeper's weekly projection."""
        return self._per_game(player_id)

    def _per_game(self, player_id: str, *, later: bool = False) -> float:
        known = self._seen(player_id)
        if known:
            return self.knowledge.per_game(player_id, self.week, later=later)
        player = self.players.get(player_id)
        return 0.0 if player is None else max(player.per_game, player.this_week)

    def _seen(self, player_id: str) -> bool:
        return player_id in self._known

    @cached_property
    def _known(self) -> frozenset[str]:
        """Players the season says something about: a prior or a game played."""
        stats = self.knowledge.stats
        known = set(stats.preseason)
        for w in range(1, min(self.week, stats.weeks + 1)):
            known.update(stats.week_points(w))
        return frozenset(known)

    def expected(self, player_id: str, week: int) -> float:
        """Expected points this week (``week`` is read as the week being decided)."""
        if (known := self._cache.get(player_id)) is not None:
            return known
        value = self._expected(player_id)
        self._cache[player_id] = value
        return value

    def _expected(self, player_id: str) -> float:
        player = self.players.get(player_id)
        # Not in this week's projections: no team, or out for the season (as
        # LiveKnowledge reads him).
        if player is None or player.chance == 0.0:
            return 0.0
        if self.sleeper_weight == 1.0:
            return player.this_week
        if not self._has_game(player):
            return 0.0
        form = self._chance_now(player) * self._per_game(player_id)
        return (1.0 - self.sleeper_weight) * form + self.sleeper_weight * player.this_week

    def outlook(self, player_id: str, week: int, now: int) -> float:
        """Expected points in a later ``week``, as known when deciding ``now``."""
        if week <= now:
            return self.expected(player_id, now)
        player = self.players.get(player_id)
        if player is None:
            return 0.0
        if week == now + 1 and player.plays_next_week is False:
            return 0.0
        chance = player.return_chance(week - now)
        if chance is None:
            chance = chance_to_play(*self._history(player_id, now), week - now)
        return chance * self._per_game(player_id, later=True)

    def healthy(self, players: Mapping[str, LivePlayer], player_id: str) -> LiveForm:
        """This outlook as if ``player_id`` had never been hurt: ``players`` has his
        status cleared, and the games he missed are not held against him."""
        return replace(self, players=players, healed=self.healed | {player_id}, _cache={})

    def _history(self, player_id: str, now: int) -> tuple[int | None, float]:
        if player_id in self.healed:
            return 0, 1.0
        return self.knowledge.history(player_id, now)

    def _chance_now(self, player: LivePlayer) -> float:
        if (player.injury or "").strip():
            tagged = player.chance
            if tagged < 1.0:
                return tagged
        return chance_to_play(*self._history(player.player_id, self.week), 0)

    def _has_game(self, player: LivePlayer) -> bool:
        if self.playing is None or player.team is None:
            return True
        return player.team in self.playing


def live_form(
    *,
    week: int,
    weekly: Sequence[Sequence[SleeperStatRow]],
    season: Sequence[SleeperStatRow],
    players: Mapping[str, LivePlayer],
    scoring: ScoringSettings,
    this_week: Sequence[SleeperStatRow] = (),
    sleeper_weight: float = 0.0,
) -> LiveForm:
    """The form outlook for deciding ``week``. ``weekly``: real stats rows of weeks 1
    to ``week - 1`` (week 1 first; extra weeks are ignored, so a backtest can't read
    the future); ``season``: the season projections used as the prior (see the module
    note); ``players``: this week's projections
    (:func:`~ontheclock.waivers.live.live_players`); ``this_week``: the rows
    ``players`` came from, which say which teams play this week."""
    if not 1 <= week <= MAX_WEEK:
        raise ValueError(f"not a regular-season week: {week!r}")
    played = list(weekly)[: week - 1]
    stats = SeasonStats.build(played, season, scoring)
    knowledge = Knowledge(stats, News.RESULTS, estimate=Estimate.FORM)
    playing = _teams_playing(this_week) if this_week else None
    return LiveForm(week, knowledge, players, sleeper_weight, playing or None)


def _teams_playing(rows: Sequence[SleeperStatRow]) -> frozenset[str]:
    """Teams with a player projected to score this week: a team on a bye has none."""
    teams = set()
    for row in rows:
        if row.player is None or (row.stats.get("pts_std") or 0.0) <= 0.0:
            continue
        raw = row.player_id if row.player.position == "DEF" else row.player.team
        if (team := normalize_team(raw)) is not None:
            teams.add(team)
    return frozenset(teams)


@dataclass
class _Week:
    rows: list[SleeperStatRow]
    at: float


class WeeklyStatsStore:
    """This season's real weekly stats, read from Sleeper once per week played and kept
    (about 17 reads a season). Weeks before the latest :data:`CORRECTION_WEEKS` are
    final and kept for good; the latest are read again after :data:`LATEST_TTL_SECONDS`.
    Only one season is kept: asking for another drops the old one."""

    def __init__(
        self, client: SleeperClient, *, monotonic: Callable[[], float] = time.monotonic
    ) -> None:
        self._client = client
        self._monotonic = monotonic
        self._season: str | None = None
        self._weeks: dict[int, _Week] = {}
        self._locks: dict[int, asyncio.Lock] = {}
        self._reads = asyncio.Semaphore(MAX_CONCURRENT_READS)

    async def played(self, season: str, week: int) -> list[list[SleeperStatRow]]:
        """Weeks 1 to ``week - 1`` of ``season`` (``week``: the week being decided).
        A failed or empty read raises; nothing partial is returned."""
        if not 1 <= week <= MAX_WEEK + 1:
            raise ValueError(f"not a regular-season week: {week!r}")
        if season != self._season:
            self._season, self._weeks, self._locks = season, {}, {}
        latest = week - 1
        weeks = await asyncio.gather(
            *(self._week(season, w, final=w <= latest - CORRECTION_WEEKS) for w in range(1, week))
        )
        return list(weeks)

    async def _week(self, season: str, week: int, *, final: bool) -> list[SleeperStatRow]:
        lock = self._locks.setdefault(week, asyncio.Lock())
        async with lock:
            kept = self._weeks.get(week)
            if kept is not None and (final or self._monotonic() - kept.at < LATEST_TTL_SECONDS):
                return kept.rows
            async with self._reads:
                rows = await self._client.get_week_stats(season, week, fresh=not final)
            if not rows:  # a played week always has stats: never keep an empty one
                raise UnexpectedPayloadError(f"no stats for week {week}")
            if self._season == season:
                self._weeks[week] = _Week(rows, self._monotonic())
            return rows
