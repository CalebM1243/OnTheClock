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
* **Back this week**: a player with no tag whom Sleeper projects to score this week is
  not held to the games he just missed in later weeks (his share of games played still
  counts). Without this a starter activated this week is valued as still missing.
* **Chance to play**: a player Sleeper tags out, IR, PUP, suspended or not active
  comes back in later weeks as such players really did
  (:data:`~ontheclock.waivers.live.RETURN_CHANCES`; on reserve, by games missed and
  injury, :mod:`ontheclock.waivers.reserve`); doubtful and questionable take
  the tag's chance this week. Everyone else takes the fitted chance from his run of
  missed games.
* **This week's projection**: ``sleeper_weight`` blends Sleeper's weekly projection in
  (0: form only; 1: Sleeper only).
* **This week's role in later weeks**: for an untagged QB, RB, WR or TE with a
  projection this week, later weeks' points per game mix it into form by
  :data:`~ontheclock.waivers.form.THIS_WEEK_SHARE`. A new starter's old games say
  nothing about his bigger role; this week's projection already does.

:func:`live_form` is pure: given a past week's stats, season projections and
captured weekly projections, it builds the same object for a backtest of that week.
:class:`WeeklyStatsStore` reads and keeps the weeks played from Sleeper for the live
server.
"""

from __future__ import annotations

import asyncio
import time
from array import array
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property, partial
from typing import NamedTuple

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.projections import SleeperStatPlayer, SleeperStatRow
from ontheclock.domain.models import ScoringSettings
from ontheclock.domain.nfl import normalize_team
from ontheclock.waivers.form import THIS_WEEK_SHARE, chance_to_play
from ontheclock.waivers.knowledge import Estimate, Knowledge, News
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.shown import shown_stats
from ontheclock.waivers.stats import SeasonStats

MAX_WEEK = 18
SEASON_OVER = MAX_WEEK + 1
"""The week to ask for once the regular season is over: weeks 1 to 18 are behind it."""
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
    mix_this_week: bool = True
    """Mix this week's projection into later weeks. Off for a stand-in's numbers, which
    that was never tested with."""
    healed: frozenset[str] = frozenset()
    """Players taken as if they had not missed a game (see :meth:`healthy`)."""
    _cache: dict[str, float] = field(default_factory=dict, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not 0.0 <= self.sleeper_weight <= 1.0:
            raise ValueError("sleeper_weight must be between 0 and 1")

    def per_game(self, player_id: str, week: int) -> float:
        """Expected points in a game he plays in a later week: the form estimate with
        this week's projection mixed in (see :meth:`_later_per_game`); for a player the
        season shows nothing on (no projection, no game), Sleeper's weekly projection."""
        return self._later_per_game(player_id, later=False)

    def _later_per_game(self, player_id: str, *, later: bool) -> float:
        """:meth:`_per_game` with this week's projection mixed in by
        :data:`~ontheclock.waivers.form.THIS_WEEK_SHARE`. Left as it is when the
        projection says nothing about later weeks: a tagged player's was not measured, a
        bye or no projection is 0, and a player taken as healthy (:meth:`healthy`) has
        a made-up one."""
        form = self._per_game(player_id, later=later)
        player = self.players.get(player_id)
        if (
            not self.mix_this_week
            or player is None
            or player.position is None
            or player.status
            or player.this_week <= 0.0
            or player_id in self.healed
            or not self._seen(player_id)
        ):
            return form
        share = THIS_WEEK_SHARE.get(player.position, 0.0)
        return (1.0 - share) * form + share * player.this_week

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
            return player.counted
        if not self._has_game(player):
            return 0.0
        form = self._chance_now(player) * self._per_game(player_id)
        return (1.0 - self.sleeper_weight) * form + self.sleeper_weight * player.counted

    def play_chance(self, player_id: str) -> float:
        """Chance he plays this week: 0 without a game or when ruled out."""
        player = self.players.get(player_id)
        if player is None or player.chance == 0.0 or not self._has_game(player):
            return 0.0
        return self._chance_now(player)

    def outlook(self, player_id: str, week: int, now: int) -> float:
        """Expected points in a later ``week``, as known when deciding ``now``."""
        if week <= now:
            return self.expected(player_id, now)
        if (chance := self.later_chance(player_id, week, now)) == 0.0:
            return 0.0
        return chance * self._later_per_game(player_id, later=True)

    def later_chance(self, player_id: str, week: int, now: int) -> float:
        """Chance he plays a ``week`` after ``now``, as known when deciding ``now``."""
        player = self.players.get(player_id)
        if player is None or player.no_game(week, now):
            return 0.0
        chance = player.return_chance(week - now, self._missed(player_id, now))
        if chance is None:
            streak, share = self._history(player_id, now)
            if streak and not player.status and player.this_week > 0:
                streak = 0  # back: Sleeper expects him to play this week
            chance = chance_to_play(streak, share, week - now)
        return chance

    def healthy(self, players: Mapping[str, LivePlayer], player_id: str) -> LiveForm:
        """This outlook as if ``player_id`` had never been hurt: ``players`` has his
        status cleared, and the games he missed are not held against him."""
        return replace(self, players=players, healed=self.healed | {player_id}, _cache={})

    def _history(self, player_id: str, now: int) -> tuple[int | None, float]:
        if player_id in self.healed:
            return 0, 1.0
        return self.knowledge.history(player_id, now)

    def _missed(self, player_id: str, now: int) -> int | None:
        """Games he has just missed, for the reserve fit; ``None`` when this season's
        stats don't say (in week 1 nobody has missed one)."""
        streak, _ = self._history(player_id, now)
        return 0 if streak is None and now == 1 else streak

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
    stats = form_stats(week, weekly, season, scoring)
    return form_outlook(week, stats, players, this_week, sleeper_weight)


def week_to_read(state: Mapping[str, object]) -> int | None:
    """The week whose earlier weeks are this season's games so far, from Sleeper's
    calendar; after the regular season, :data:`SEASON_OVER`. ``None`` when there is
    nothing to read: before the season, or once the calendar names the next one."""
    kind = state.get("season_type")
    if kind == "pre" or (kind == "off" and state.get("season_has_scores") is False):
        return None
    if kind != "regular":
        return SEASON_OVER
    week = state.get("week")
    return week if isinstance(week, int) and 1 <= week <= MAX_WEEK else None


def form_stats(
    week: int,
    weekly: Sequence[Sequence[SleeperStatRow]],
    season: Sequence[SleeperStatRow],
    scoring: ScoringSettings,
) -> SeasonStats:
    """What :func:`live_form` reads of the season when deciding ``week``. It depends on
    the league only through ``scoring``, so it can be kept between asks. The week after
    the last (:data:`SEASON_OVER`) reads every week."""
    if not 1 <= week <= SEASON_OVER:
        raise ValueError(f"not a regular-season week: {week!r}")
    return SeasonStats.build(list(weekly)[: week - 1], season, scoring)


def form_stats_of(
    week: int,
    held: Sequence[Sequence[_Row]],
    season: Sequence[SleeperStatRow],
    scoring: ScoringSettings,
) -> SeasonStats:
    """:func:`form_stats` from weeks as :meth:`WeeklyStatsStore.held` gives them, with
    the points a page shows for them."""
    weekly = _unpack_weeks(held)
    return shown_stats(form_stats(week, weekly, season, scoring), weekly, scoring)


def _unpack_weeks(held: Sequence[Sequence[_Row]]) -> list[list[SleeperStatRow]]:
    return [_unpack(rows, number) for number, rows in enumerate(held, start=1)]


def form_outlook(
    week: int,
    stats: SeasonStats,
    players: Mapping[str, LivePlayer],
    this_week: Sequence[SleeperStatRow] = (),
    sleeper_weight: float = 0.0,
) -> LiveForm:
    """:func:`live_form` from stats already built (:func:`form_stats`)."""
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


class _Row(NamedTuple):
    """One player's week, with only what :meth:`SeasonStats.build` reads. A parsed
    payload is several times as big, and a season of them is too much to keep."""

    player_id: str
    position: str | None
    team: str | None
    has_player: bool
    keys: tuple[str, ...]
    """Stat names, shared between rows that have the same ones."""
    values: array[float]


def _pack(
    rows: Sequence[SleeperStatRow], names: dict[tuple[str, ...], tuple[str, ...]]
) -> tuple[_Row, ...]:
    packed = []
    for row in rows:
        keys = tuple(row.stats)
        player = row.player
        packed.append(
            _Row(
                row.player_id,
                None if player is None else player.position,
                # The row's own team is the one he had that week; the player's is his
                # team now, which would give a team on a bye a game.
                row.team or (None if player is None else player.team),
                player is not None,
                names.setdefault(keys, keys),
                array("d", row.stats.values()),
            )
        )
    return tuple(packed)


def _unpack(rows: Sequence[_Row], week: int) -> list[SleeperStatRow]:
    return [
        SleeperStatRow.model_construct(
            player_id=r.player_id,
            stats=dict(zip(r.keys, r.values, strict=True)),
            player=SleeperStatPlayer.model_construct(position=r.position, team=r.team)
            if r.has_player
            else None,
            team=r.team,
            week=week,
        )
        for r in rows
    ]


@dataclass
class _Week:
    rows: tuple[_Row, ...]
    at: float
    final: bool
    """Read after its stat corrections were settled."""


class WeeklyStatsStore:
    """This season's real weekly stats, read from Sleeper and kept in a compact form.
    The latest :data:`CORRECTION_WEEKS` are read again after :data:`LATEST_TTL_SECONDS`.
    Earlier weeks are final: read once (once more if the copy held was read before the
    week was final) and kept for good. Only one season is kept: asking for another drops
    the old one."""

    def __init__(
        self, client: SleeperClient, *, monotonic: Callable[[], float] = time.monotonic
    ) -> None:
        self._client = client
        self._monotonic = monotonic
        self._season: str | None = None
        self._weeks: dict[int, _Week] = {}
        self._locks: dict[int, asyncio.Lock] = {}
        self._names: dict[tuple[str, ...], tuple[str, ...]] = {}
        self.generation = 0
        """Grows whenever a week is read, so a caller knows when to rebuild from it."""
        self._reads = asyncio.Semaphore(MAX_CONCURRENT_READS)

    async def read(self, season: str, week: int) -> None:
        """Makes sure weeks 1 to ``week - 1`` of ``season`` are held (``week``: the week
        being decided). A failed or empty read raises."""
        if not 1 <= week <= SEASON_OVER:
            raise ValueError(f"not a regular-season week: {week!r}")
        if season != self._season:
            self._season, self._weeks, self._locks, self._names = season, {}, {}, {}
        latest = week - 1
        await asyncio.gather(
            *(self._week(season, w, final=w <= latest - CORRECTION_WEEKS) for w in range(1, week))
        )

    async def played(self, season: str, week: int) -> list[list[SleeperStatRow]]:
        """:meth:`read`, then the rows of weeks 1 to ``week - 1``; nothing partial."""
        await self.read(season, week)
        return self.rows(week)

    def age(self, week: int) -> float:
        """Seconds since the copy held of ``week`` was read."""
        return self._monotonic() - self._weeks[week].at

    def unpacking(self, week: int) -> Callable[[], list[list[SleeperStatRow]]]:
        """:meth:`rows` as held now, unpacked when called: safe on a thread."""
        return partial(_unpack_weeks, self.held(week))

    def rows(self, week: int) -> list[list[SleeperStatRow]]:
        """The rows held for weeks 1 to ``week - 1`` (:meth:`read` them first)."""
        return _unpack_weeks(self.held(week))

    def stats_of(self, season: str, week: int, player_id: str) -> dict[int, dict[str, float]]:
        """One player's own stats in weeks 1 to ``week - 1`` of ``season``, by week, for
        the weeks he has a row (his first, as he was scored). Nothing when another season
        is held or a week is not: the player view only adds these to what it shows."""
        if season != self._season or any(w not in self._weeks for w in range(1, week)):
            return {}
        found: dict[int, dict[str, float]] = {}
        for number in range(1, week):
            row = next((r for r in self._weeks[number].rows if r.player_id == player_id), None)
            if row is not None:
                found[number] = dict(zip(row.keys, row.values, strict=True))
        return found

    def held_of(self, season: str, week: int) -> tuple[tuple[_Row, ...], ...]:
        """:meth:`held` for ``season``; nothing when another season is held or a week
        is not."""
        if season != self._season or any(w not in self._weeks for w in range(1, week)):
            return ()
        return self.held(week)

    def held(self, week: int) -> tuple[tuple[_Row, ...], ...]:
        """Weeks 1 to ``week - 1`` as kept. A kept week never changes, so this may be
        handed to another thread (:func:`form_stats_of`)."""
        return tuple(self._weeks[w].rows for w in range(1, week))

    async def _week(self, season: str, week: int, *, final: bool) -> None:
        lock = self._locks.setdefault(week, asyncio.Lock())
        async with lock:
            kept = self._weeks.get(week)
            if kept is not None and (
                kept.final or (not final and self._monotonic() - kept.at < LATEST_TTL_SECONDS)
            ):
                return
            # Past Sleeper's cache unless final and never read: an edge copy may be old.
            async with self._reads:
                rows = await self._client.get_week_stats(
                    season, week, fresh=not final or kept is not None
                )
            if not rows:  # a played week always has stats: never keep an empty one
                raise UnexpectedPayloadError(f"no stats for week {week}")
            if self._season == season:
                self._weeks[week] = _Week(_pack(rows, self._names), self._monotonic(), final)
                self.generation += 1
