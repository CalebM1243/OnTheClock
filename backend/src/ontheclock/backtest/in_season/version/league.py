"""One league's share of question 7: each competitive seat under each version, as rows
that can be saved and read back. Which leagues can be replayed and which seats count
are decided here."""

from __future__ import annotations

import json
from collections import Counter, OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.backtest.in_season.version.knowledge import (
    AtLook,
    Dealt,
    Forecasted,
    Predictions,
)
from ontheclock.backtest.in_season.version.replay import Seat, Version, World
from ontheclock.backtest.in_season.version.tables import WEEKS, Table
from ontheclock.backtest.scoring import league_scoring
from ontheclock.backtest.whole_attention import COMPETITIVE, behaviour, is_in
from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.trades.finder_backtest import regular_weeks
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Knowledge, News
from ontheclock.waivers.live import live_players
from ontheclock.waivers.matchup import Game
from ontheclock.waivers.replay import ReplayError, ReplayLeague
from ontheclock.waivers.reports import SeasonReports
from ontheclock.waivers.stats import SeasonStats

OLD = Helper(min_gain=6.0, max_moves=2)
"""The advice questions 1 and 5 test: a floor of 6 points, up to 2 moves a look."""
NEW = Helper(min_gain=2.0, max_moves=4)
"""The new version's floor and moves (issue #724)."""

WED, SUN, VERSION, OWN = "WED", "SUN", "SUN+both", "own SUN+both"
NOTHING, REAL, DUMMY, LIVE = "no moves", "real", "dummy", "SUN+both live forecast"
NO_FORECAST = "SUN+both no forecast"
"""The version's floor, moves and Sunday look on Wednesday's plain numbers: reported only,
so that what the forecast adds can be read (issue #1845)."""
ARMS = (WED, SUN, VERSION, OWN, DUMMY, LIVE, NOTHING, REAL, NO_FORECAST)

SLOTS = frozenset(
    ["QB", "RB", "WR", "TE", "FLEX", "SUPER_FLEX", "WRRB_FLEX", "REC_FLEX", "K", "DEF", "BN", "IR"]
)
MIN_TEAMS, MAX_TEAMS = 8, 14
MIN_REGULAR, MAX_REGULAR = 12, 16
LEG_OFFSET = 1
POINTS_OFF = 0.15
"""A league whose own points differ from ours by more than this on average isn't
replayed: its scoring isn't what we read."""
JUDGED_WEEKS = 11
CACHED_SCORINGS = 2


@dataclass(frozen=True)
class Forecasts:
    """The Wednesday forecast's rows: ``(player, week decided, weeks ahead)``."""

    app: Predictions
    """The app's own number, which the forecast corrects."""
    new: Predictions


@dataclass(frozen=True)
class Season:
    """What every league of the season shares."""

    year: str
    table: Table
    weekly: list[list[SleeperStatRow]]
    preseason: list[SleeperStatRow]
    projections: Mapping[int, Sequence[SleeperStatRow]]
    """Sleeper's stored weekly numbers."""
    reports: SeasonReports
    lines: Mapping[tuple[int, str], Mapping[str, Game]]
    """``(week, look)``: the betting lines as they stood."""
    forecast: Forecasts
    """With the 2025-only form weights in its inputs: the one the verdict reads."""
    live: Forecasts | None = None
    """With the page's weights: reported only."""
    weights: Mapping[Any, Any] | None = None
    """The form weights every arm's own estimate uses."""


def unfit(league: LeagueSeason, year: str) -> str | None:
    """Why this league can't be replayed, or ``None``."""
    if league.season != year or league.kind != "redraft" or league.best_ball:
        return "not a redraft league of the season"
    if set(league.roster_positions) - SLOTS:
        return "a slot the replay doesn't know"
    draft = league.draft
    if draft is None or draft.type != "snake":
        return "not a snake draft"
    if not MIN_TEAMS <= league.teams <= MAX_TEAMS:
        return "size"
    if any(p.is_keeper for p in draft.picks):
        return "keepers"
    ids = {p.player_id for p in draft.picks}
    if len(ids) != len(draft.picks) or any(p.roster_id is None for p in draft.picks):
        return "draft incomplete"
    if league.settings.get("start_week", 1) != 1:
        return "started late"
    regular = int(league.settings.get("playoff_week_start") or 15) - 1
    if not MIN_REGULAR <= regular <= MAX_REGULAR:
        return "playoff format"
    if not set(range(1, regular + 1)) <= {w.week for w in league.weeks}:
        return "weeks missing"
    if not any(p != "0" for t in league.weeks[0].teams for p in t.starters):
        return "not played"
    return None


def _points_off(league: LeagueSeason, table: Table, regular: int) -> float | None:
    """Our points for the league's players against the league's own, on average."""
    gaps = [
        abs(table.points(w.week, player, league.scoring) - value)
        for w in league.weeks
        if w.week <= min(regular, WEEKS)
        for team in w.teams
        for player, value in team.player_points.items()
        if player in table.index
    ]
    return sum(gaps) / len(gaps) if gaps else None


def competitive(
    league: LeagueSeason, season: Season, stats: SeasonStats, initial: Mapping[int, object]
) -> list[int]:
    """The seats of :data:`~ontheclock.backtest.whole_attention.COMPETITIVE` managers
    that have a draft and a lineup every week they are judged on."""
    regular = regular_weeks(league)
    held = {(t.roster_id, w.week): t for w in league.weeks for t in w.teams}
    out = []
    for team in league.rosters:
        seat = team.roster_id
        if seat not in initial or team.owner_hash is None:
            continue
        judged = range(1, min(JUDGED_WEEKS, regular) + 1)
        if not all((t := held.get((seat, w))) and t.starters for w in judged):
            continue
        signals = behaviour(league, seat, season.reports, stats.positions, regular)
        if is_in(signals, COMPETITIVE):
            out.append(seat)
    return out


@dataclass(frozen=True)
class Scoring:
    """What depends on the league's scoring only, shared by leagues with the same."""

    stats: SeasonStats
    wed: AtLook
    sun: AtLook
    own: AtLook
    new: Forecasted
    live: Forecasted | None
    number: Mapping[int, Mapping[str, float]]


class Scorings:
    """The knowledge of each scoring table, built once."""

    def __init__(self, season: Season) -> None:
        self.season = season
        self._built: OrderedDict[str, Scoring] = OrderedDict()
        self._ppr: Knowledge | None = None

    def _knowledge(self, stats: SeasonStats) -> Knowledge:
        season = self.season
        return Knowledge(stats, News.REPORTS, reports=season.reports, form_weights=season.weights)

    def __call__(self, league: LeagueSeason) -> Scoring:
        key = json.dumps(league.scoring, sort_keys=True)
        if key in self._built:
            self._built.move_to_end(key)
            return self._built[key]
        season = self.season
        scoring = league_scoring(
            league.scoring.get("rec", 0.0),
            league.scoring.get("bonus_rec_te", 0.0),
            table=league.scoring,
        )
        stats = SeasonStats.build(season.weekly, season.preseason, scoring)
        number = {
            w: {p: v.this_week for p, v in live_players(rows, None, (), scoring).items()}
            for w, rows in season.projections.items()
        }
        if self._ppr is None:
            full = SeasonStats.build(season.weekly, season.preseason, league_scoring(1.0))
            self._ppr = self._knowledge(full)
        weekly = self._knowledge(stats)

        def look(name: str, own: bool = False) -> AtLook:
            return AtLook(season.table, weekly, number, name, season.reports, own)

        wed = look("wed")
        built = Scoring(
            stats,
            wed,
            look("sun"),
            look("sun", own=True),
            Forecasted(wed, season.forecast.new, season.forecast.app, self._ppr),
            None
            if season.live is None
            else Forecasted(wed, season.live.new, season.live.app, self._ppr),
            number,
        )
        self._built[key] = built
        if len(self._built) > CACHED_SCORINGS:
            self._built.popitem(last=False)
        return built


Plan = Callable[[Scoring], "tuple[Callable[..., Seat], list[Version]]"]
"""The kind of seat and the arms to replay it with, in one league's scoring."""


def versions(found: Scoring, season: Season) -> list[Version]:
    dealt_wed = Dealt(found.new, found.wed.started, found.stats)
    dealt_sun = Dealt(found.sun, found.sun.started, found.stats)
    out = [
        Version(WED, OLD, found.wed),
        Version(SUN, OLD, found.wed, found.sun),
        Version(VERSION, NEW, found.new, found.sun),
        Version(OWN, NEW, found.new, found.own),
        Version(DUMMY, NEW, dealt_wed, dealt_sun),
    ]
    if found.live is not None:
        out.append(Version(LIVE, NEW, found.live, found.sun))
    out.append(Version(NOTHING, OLD, None))
    out.append(Version(NO_FORECAST, NEW, found.wed, found.sun))  # last: the others' rows stay
    return out


def replayable(league: LeagueSeason, season: Season, stats: SeasonStats) -> bool:
    """Whether the replay can run this league. ``stats``: any scoring's, for the weeks."""
    if unfit(league, season.year) is not None:
        return False
    regular = int(league.settings.get("playoff_week_start") or 15) - 1
    off = _points_off(league, season.table, regular)
    if off is None or off > POINTS_OFF:
        return False
    try:
        ReplayLeague.build(league, stats, leg_offset=LEG_OFFSET)
    except (ReplayError, ValueError):
        return False
    return True


def league_rows(
    league: LeagueSeason, season: Season, scorings: Scorings, plan: Plan | None = None
) -> dict[str, Any]:
    """``{"seats": [...]}`` for a league with competitive seats, else ``{"skipped": why}``.
    A seat holds, for each arm, each starter's points a week and number of starts.
    ``plan``: other arms than question 7's."""
    if (why := unfit(league, season.year)) is not None:
        return {"skipped": why}
    regular = int(league.settings.get("playoff_week_start") or 15) - 1
    off = _points_off(league, season.table, regular)
    if off is None or off > POINTS_OFF:
        return {"skipped": "points don't match"}
    found = scorings(league)
    try:
        replay = ReplayLeague.build(league, found.stats, leg_offset=LEG_OFFSET)
    except (ReplayError, ValueError):
        return {"skipped": "season can't be read"}
    seats = competitive(league, season, found.stats, replay.initial)
    if not seats:
        return {"skipped": "no competitive seat"}
    weeks = tuple(range(1, min(regular, WEEKS) + 1))
    world = World(league, season.table)
    held = {(t.roster_id, w.week): t for w in league.weeks for t in w.teams}
    scored: dict[tuple[int, str], float] = {}

    def points(week: int, player: str) -> float:
        if (value := scored.get((week, player))) is None:
            value = scored[week, player] = found.stats.week_points(week).get(player, 0.0)
        return value

    make, arms_of = (Seat, versions(found, season)) if plan is None else plan(found)
    out = []
    for seat in seats:
        team = make(
            season.table, world, replay, seat, weeks,
            reports=season.reports, lines=season.lines, number=found.number,
        )  # fmt: skip
        real = {
            w: {p for p in t.starters if p != "0"}
            if (t := held.get((seat, w))) and t.starters
            else set()
            for w in weeks
        }
        played = [w for w in weeks if real[w]]
        if not played:
            continue
        arms: dict[str, dict[str, float]] = {}
        starts: dict[str, dict[str, int]] = {}
        moves: dict[str, Counter[str]] = {}
        for version in arms_of:
            moves[version.name] = Counter()
            started = team.play(version, _counting(moves[version.name]))
            arms[version.name], starts[version.name] = _season(started, played, points)
        arms[REAL], starts[REAL] = _season(real, played, points)
        players = sorted({p for a in starts.values() for p in a})
        out.append(
            {
                "seat": seat,
                "weeks": len(played),
                "arms": arms,
                "starts": starts,
                "positions": {
                    p: q.value for p in players if (q := found.stats.positions.get(p)) is not None
                },
                "moves": {k: sum(v.values()) for k, v in moves.items()},
                "bids": replay.season.faab_budget is not None,
            }
        )
    return {"seats": out}


def _counting(made: Counter[str]) -> Callable[[str], None]:
    def add(look: str) -> None:
        made[look] += 1

    return add


def _season(
    started: Mapping[int, set[str]], played: Sequence[int], points: Any
) -> tuple[dict[str, float], dict[str, int]]:
    """Each starter's points a week over ``played`` and how often he started."""
    total: dict[str, float] = {}
    count: dict[str, int] = {}
    for week in played:
        for player in started[week]:
            total[player] = total.get(player, 0.0) + points(week, player)
            count[player] = count.get(player, 0) + 1
    return (
        {p: total[p] / len(played) for p in sorted(total)},
        {p: count[p] for p in sorted(count)},
    )
