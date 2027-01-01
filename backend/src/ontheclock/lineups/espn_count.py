"""An ESPN league's scores between two visits to ESPN: our own running count.

ESPN's numbers reach us only when the person's browser reads the league there, so on a
game day the Lineup tab stood still from one visit to the next. Sleeper's stats of the week
move while games are on (:mod:`ontheclock.lineups.stat_lines`), the league's own scoring
rules are in the read (:func:`~ontheclock.adapters.espn.mapping.map_scoring`), and each
ESPN player can be matched to Sleeper's (:func:`~ontheclock.waivers.espn_news.sleeper_id`).
So the points of a player whose game was not yet over at the read are counted here from
the stats, in the league's scoring.

How close it is: over weeks 13 to 15 of 2026, one real league's 88 players who played
(kickers and defenses with their points-allowed and yards-allowed bands among them) came
out at ESPN's own number, every one within 0.05. A game in progress can still differ for a
moment, and a stat correction moves both. The page says the scores are our count, and
ESPN's numbers take over again at the next read.

Nothing is counted, and the read stands as it is, when the count could be wrong without
our knowing: the rules weren't sent, a rule that pays can't be read (but for
:data:`RARE_UNREAD`), a starter can't be matched for sure, or a row can't be read.

Each league checks the count for free (:func:`check`): a read also carries ESPN's own
points for the players whose game was already over, and a league whose count of those
doesn't match gets no count (:class:`Checks`).
"""

from __future__ import annotations

import logging
import math
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from ontheclock.adapters.espn.mapping import UNREAD_PREFIX, defense_team, map_scoring
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.espn.schemas import EspnScoringItem
from ontheclock.adapters.sleeper.projections import league_table
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.live import OVER, share_left
from ontheclock.waivers.espn import EspnSnapshotPlayer, EspnWaiverSnapshot
from ontheclock.waivers.espn_news import sleeper_id
from ontheclock.waivers.matchup import WeekLines

_LOG = logging.getLogger(__name__)

FRESH = timedelta(minutes=2)
"""A read newer than this is ESPN's own word: nothing is counted over it."""
RARE_UNREAD = frozenset({209})
"""An ESPN rule Sleeper's stats can't pay that is let through: the one-point safety, seen
a handful of times in the league's history. Any other unread rule that pays means no
count."""
SETTLED = timedelta(minutes=30)
"""A finished game's stats at Sleeper may still change for a few minutes: only a game over
this long is checked."""
CLOSE = 0.5
"""A player further than this from ESPN's own points is off."""
FEW_COMPARED = 5
"""Among fewer players than this, one that is off is enough to leave the count out."""
KEPT_LEAGUES = 10_000
"""The most checks remembered (one for each account's league)."""
DEFENSE_SLOT = "16"
POINTS_BANDS: tuple[tuple[int, int | None, int | None], ...] = (
    (89, None, 0), (90, 1, 6), (91, 7, 13), (92, 14, 17), (121, 18, 21), (122, 22, 27),
    (123, 28, 34), (124, 35, 45), (125, 46, None),
)  # fmt: skip
"""ESPN's rules for points a defense allowed: the rule's stat id and the band it pays,
ends included. Sleeper's bands are cut elsewhere (14-20, 21-27, 35 and up), so the band is
found here from the points themselves."""
YARDS_BANDS: tuple[tuple[int, int | None, int | None], ...] = (
    (128, None, 99), (129, 100, 199), (130, 200, 299), (131, 300, 349), (132, 350, 399),
    (133, 400, 449), (134, 450, 499), (135, 500, 549), (136, 550, None),
)  # fmt: skip
"""The same for yards allowed."""
_BAND_RULES = frozenset(rule for rule, _, _ in (*POINTS_BANDS, *YARDS_BANDS))
_BAND_KEYS = ("pts_allow_", "yds_allow_")


@dataclass(frozen=True)
class Count:
    points: Mapping[str, float]
    """By ESPN id, what our count says for each player it was made for."""
    sleeper_ids: Mapping[str, str]
    """By ESPN id, Sleeper's number of every rostered player matched for sure."""
    since: datetime
    """The ESPN read the count carries on from."""


@dataclass(frozen=True)
class Pay:
    """The league's rules as the count uses them."""

    table: Mapping[str, float]
    """Points per unit of each stat, by Sleeper's keys, the defense's bands left out."""
    bands: Mapping[int, float]
    """What each band rule pays a defense, by ESPN's stat id."""


def league_pay(snapshot: EspnWaiverSnapshot) -> Pay | None:
    """The league's rules; ``None`` when they weren't sent or one that pays can't be read."""
    if not snapshot.scoring_items:
        return None
    scoring, unread = map_scoring(
        [
            EspnScoringItem(
                statId=item.stat_id, points=item.points, pointsOverrides=item.points_overrides
            )
            for item in snapshot.scoring_items
        ]
    )
    if not scoring.raw or set(unread) - RARE_UNREAD - _BAND_RULES:
        return None
    table = {
        key: pays
        for key, pays in league_table(scoring).items()
        if not key.startswith((*_BAND_KEYS, UNREAD_PREFIX))
    }
    return Pay(table, band_pay(snapshot))


def band_pay(snapshot: EspnWaiverSnapshot) -> dict[int, float]:
    """What each points-allowed and yards-allowed rule pays a defense, by ESPN's stat id."""
    return {
        item.stat_id: item.points_overrides.get(DEFENSE_SLOT, item.points)
        for item in snapshot.scoring_items or ()
        if item.stat_id in _BAND_RULES
    }


def matched_ids(
    players: Mapping[str, EspnSnapshotPlayer], index: SleeperIndex | None
) -> dict[str, str]:
    """By ESPN id, Sleeper's number: a defense is its club, anyone else a sure match."""
    found: dict[str, str] = {}
    for espn_id, player in players.items():
        club = defense_team(player.id)
        key = club if club is not None else None if index is None else sleeper_id(player, index)
        if key is not None:
            found[espn_id] = key
    return found


def _band(bands: tuple[tuple[int, int | None, int | None], ...], amount: float, pay: Pay) -> float:
    for rule, low, high in bands:
        if (low is None or amount >= low) and (high is None or amount <= high):
            return pay.bands.get(rule, 0.0)
    return 0.0


def _stats(row: Mapping[str, Any] | None) -> dict[str, float] | None:
    """The row's numbers; ``None`` for a row that isn't one."""
    if row is None:
        return {}
    stats = row.get("stats")
    if not isinstance(stats, dict):
        return None
    numbers: dict[str, float] = {}
    for key, value in stats.items():
        if isinstance(value, bool) or not isinstance(value, int | float):
            return None
        if not math.isfinite(value):
            return None
        numbers[str(key)] = float(value)
    return numbers


def row_points(row: Mapping[str, Any] | None, pay: Pay, *, defense: bool) -> float | None:
    """What a player's row counts for in the league: each stat times what the league pays
    for it, and for a defense the bands its points and yards allowed fall in (with no row
    yet it has allowed nothing, as on ESPN at kickoff). ``None``: the row can't be read."""
    stats = _stats(row)
    if stats is None:
        return None
    points = math.fsum(pays * stats.get(key, 0.0) for key, pays in pay.table.items())
    if defense:
        points += _band(POINTS_BANDS, stats.get("pts_allow", 0.0), pay)
        points += _band(YARDS_BANDS, stats.get("yds_allow", 0.0), pay)
    return round(points, 2)


def _rostered(week: LineupWeek) -> set[str]:
    teams = [t for t in (week.mine, week.opponent) if t is not None]
    return {p for t in teams for p in (*t.active, *t.ir)}


def _starters(week: LineupWeek) -> set[str]:
    teams = [t for t in (week.mine, week.opponent) if t is not None]
    return {p for t in teams for p in (t.starters or ())}


def running_count(
    week: LineupWeek,
    snapshot: EspnWaiverSnapshot,
    index: SleeperIndex | None,
    rows: Mapping[str, Mapping[str, Any]],
    games: WeekLines | None,
    now: datetime,
) -> Count | None:
    """Our count for the two teams' players whose game has started and was not over when
    ESPN was read; ``None`` when ESPN's own numbers stand (see the module's last paragraph,
    and: a fresh read, no stats, no game on since the read)."""
    read_at = week.scored_at
    if read_at is None or now - read_at <= FRESH or games is None or not rows:
        return None
    pay = league_pay(snapshot)
    if pay is None:
        return None
    rostered = _rostered(week)
    by_id = {str(p.id): p for p in snapshot.players if str(p.id) in rostered}
    ids = matched_ids(by_id, index)
    starters = _starters(week)
    points: dict[str, float] = {}
    for espn_id in rostered:
        player = week.players.get(espn_id)
        game = None if player is None or player.team is None else games.games.get(player.team)
        if game is None or game.kickoff > now or share_left(game.kickoff, read_at) <= 0.0:
            continue  # still to start, or over at the read: ESPN's number is the last word
        key = ids.get(espn_id)
        defense = defense_team(by_id[espn_id].id) is not None if espn_id in by_id else False
        counted = None if key is None else row_points(rows.get(key), pay, defense=defense)
        if counted is not None:
            points[espn_id] = counted
        elif espn_id in starters:
            return None
    return Count(points, ids, read_at) if points else None


@dataclass(frozen=True)
class Check:
    """Our count against ESPN's own points, for players whose game was over at the read."""

    compared: int
    off: int
    """How many are more than :data:`CLOSE` apart."""
    largest: float
    """The largest difference, in points."""

    @property
    def league_off(self) -> bool:
        """One off among many is most often a stat correction: the count stays."""
        return self.off >= 2 or (self.off == 1 and self.compared < FEW_COMPARED)


def check(
    week: LineupWeek,
    snapshot: EspnWaiverSnapshot,
    index: SleeperIndex | None,
    rows: Mapping[str, Mapping[str, Any]],
    games: WeekLines | None,
    now: datetime,
) -> Check | None:
    """:func:`row_points` against ESPN's points for every matched player of the two teams
    whose game was over when ESPN was read, and has been for :data:`SETTLED`; ``None``
    when nothing can be compared. A player ESPN shows no score for is left out."""
    read_at = week.scored_at
    if read_at is None or games is None or not rows or not snapshot.actuals:
        return None
    pay = league_pay(snapshot)
    if pay is None:
        return None
    rostered = _rostered(week)
    by_id = {str(p.id): p for p in snapshot.players if str(p.id) in rostered}
    ids = matched_ids(by_id, index)
    apart: list[float] = []
    for espn_id, key in ids.items():
        theirs = by_id[espn_id].actual
        player = week.players.get(espn_id)
        game = None if player is None or player.team is None else games.games.get(player.team)
        if theirs is None or game is None or share_left(game.kickoff, read_at) > 0.0:
            continue
        if now - game.kickoff < OVER + SETTLED:
            continue
        defense = defense_team(by_id[espn_id].id) is not None
        ours = row_points(rows.get(key), pay, defense=defense)
        if ours is not None:
            apart.append(round(abs(ours - theirs), 2))
    if not apart:
        return None
    return Check(len(apart), sum(gap > CLOSE for gap in apart), max(apart))


def paying_rules(snapshot: EspnWaiverSnapshot) -> frozenset[int]:
    """ESPN's numbers of the scoring rules this league pays anything for."""
    return frozenset(
        item.stat_id
        for item in snapshot.scoring_items or ()
        if item.points or any(item.points_overrides.values())
    )


@dataclass
class _Seen:
    season: int
    week: int
    off: bool
    rules: frozenset[int]


class Checks:
    """What the last check of each account's read of a league said, since this server
    started. In memory only, and kept apart by account like the reads themselves, so one
    account's read never switches the count off for another. Nothing about a team or a
    player, and no account or league is ever said in the summary or the log."""

    def __init__(self) -> None:
        self._seen: dict[tuple[str, str], _Seen] = {}
        """By account and league."""
        self._warned: dict[tuple[str, int, int], None] = {}
        """The leagues and weeks a warning line was written for."""

    def note(
        self,
        caller: str,
        league_id: str,
        season: int,
        week: int,
        found: Check | None,
        rules: frozenset[int],
    ) -> bool:
        """Takes in one read's check and says whether this account's week of the league is
        off. With nothing compared, what was last found for the week stands."""
        key = (caller, league_id)
        seen = self._seen.get(key)
        if found is None:
            return seen is not None and (seen.season, seen.week) == (season, week) and seen.off
        if seen is None and len(self._seen) >= KEPT_LEAGUES:
            del self._seen[next(iter(self._seen))]
        self._seen[key] = _Seen(season, week, found.league_off, rules)
        if found.league_off:
            self._warn((league_id, season, week), found)
        return found.league_off

    def _warn(self, league_week: tuple[str, int, int], found: Check) -> None:
        if league_week in self._warned:
            return
        if len(self._warned) >= KEPT_LEAGUES:
            del self._warned[next(iter(self._warned))]
        self._warned[league_week] = None
        _LOG.warning(
            "espn count: a league's finished games don't match ESPN's (%d of %d off, "
            "up to %.2f points); its count is left out",
            found.off,
            found.compared,
            found.largest,
        )

    def count(self, caller: str) -> int:
        return sum(kept == caller for kept, _ in self._seen)

    def forget(self, caller: str) -> int:
        """Drop everything kept for ``caller`` (their account was deleted)."""
        gone = [key for key in self._seen if key[0] == caller]
        for key in gone:
            del self._seen[key]
        return len(gone)

    def summary(self) -> dict[str, Any]:
        """Leagues checked, leagues off (for any account), and by rule number how many off
        leagues pay for a rule that no matching league pays for."""
        checked = {league for _, league in self._seen}
        off: dict[str, frozenset[int]] = {}
        for (_, league), seen in self._seen.items():
            if seen.off:
                off[league] = off.get(league, frozenset()) | seen.rules
        right = frozenset().union(
            *(seen.rules for (_, league), seen in self._seen.items() if league not in off)
        )
        only = Counter(rule for rules in off.values() for rule in rules - right)
        return {
            "checked": len(checked),
            "off": len(off),
            "rules": {str(rule): only[rule] for rule in sorted(only)},
        }


def counted_week(week: LineupWeek, count: Count) -> LineupWeek:
    """``week`` with the count in place of the read's scores for the players it covers, as
    scores read just now."""
    return replace(week, scored={**(week.scored or {}), **count.points}, scored_at=None)
