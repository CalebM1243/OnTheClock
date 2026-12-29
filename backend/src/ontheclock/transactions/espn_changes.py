"""ESPN's own corrections to a finished week's score (#2270).

The extension's history read carries ESPN's score of every matchup, and an older read was
replaced without a look. So the scores of the last read are kept here, and a new read is
compared with them. Only weeks that were over when the older read was made count: a week
still being played changes by itself. A difference of a tenth of a point or more is kept
for the season, with the players whose points moved where both reads name them. A
commissioner can change a score by hand, so nothing here says who did it.

What is kept is scores by team number, team names and starters' names and points, for one
person's own read (two people in a league each compare what they sent). It is saved
sealed with the other league copies (:mod:`ontheclock.league_copies`), deleted with the
account, and replaced by the next season's.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from ontheclock.config import MAX_ACCOUNTS_LIMIT
from ontheclock.keep_seconds import SEASON_OVER_SECONDS
from ontheclock.league_memory import LeagueMemory
from ontheclock.transactions.espn import (
    MAX_ROSTER,
    MAX_TEAMS,
    MAX_WEEKS,
    EspnHistorySnapshot,
    league_name,
    sent_team,
    team_names,
)

CENTRAL = ZoneInfo("America/Chicago")
SETTLED_HOUR = 6
"""A week is over for good on the Tuesday after it, from this hour Central."""
SMALLEST = 0.1
SMALLEST_PLAYER = 0.05
MOST_CHANGES = 200
MOST_MATCHUPS = MAX_WEEKS * MAX_TEAMS // 2
"""Server limits: matchups kept for a season, and players named in one change."""
MOST_PLAYERS = 2 * MAX_ROSTER
MAX_LEAGUES_PER_CALLER = 10
MAX_CALLERS = MAX_ACCOUNTS_LIMIT


class Scored(BaseModel):
    """One team's side of a matchup, as one read had it."""

    team: int
    score: float
    players: dict[str, tuple[str, float]] = {}
    """Starters by ESPN id: name and points (every week of the matchup added up)."""


class Matchup(BaseModel):
    week: int
    """ESPN's matchup period (the NFL week, unless matchups last longer)."""
    last_nfl_week: int
    home: Scored
    away: Scored | None = None


class Side(BaseModel):
    team: int
    before: float
    after: float


class PlayerChange(BaseModel):
    team: int
    name: str
    before: float
    after: float


class Change(BaseModel):
    """A finished matchup whose score ESPN changed: ``before`` is the first seen."""

    week: int
    last_nfl_week: int
    home: Side
    away: Side | None = None
    players: list[PlayerChange] = []
    seen_at: datetime


class Read(BaseModel):
    """What is kept of one person's league: the last read's scores and the changes."""

    season: int
    read_at: datetime
    name: str | None = None
    team: int | None = None
    team_names: dict[int, str] = {}
    matchups: list[Matchup] = []
    changes: list[Change] = []


def settled_from(season: int, nfl_week: int) -> datetime:
    """The Tuesday 6 AM Central after ``nfl_week``. Week 1 opens the Thursday after Labor
    Day (the first Monday of September)."""
    september = date(season, 9, 1)
    labor_day = september + timedelta(days=(7 - september.weekday()) % 7)
    tuesday = labor_day + timedelta(days=8 + 7 * (nfl_week - 1))
    return datetime.combine(tuesday, time(SETTLED_HOUR), tzinfo=CENTRAL)


class _Lineups:
    """Each team's starters, week by week, as a read had them."""

    def __init__(self, snapshot: EspnHistorySnapshot) -> None:
        names = {p.id: p.full_name for p in snapshot.players}
        self._weeks: dict[tuple[int, int], dict[str, tuple[str, float]]] = {}
        for week in snapshot.weeks:
            for team in week.teams:
                if team.starters:
                    self._weeks[(week.week, team.id)] = {
                        str(p): (names.get(p) or str(p), team.points.get(str(p), 0.0))
                        for p in team.starters
                    }

    def of(self, weeks: list[int], team: int) -> dict[str, tuple[str, float]]:
        """Empty unless every one of the weeks is in the read."""
        out: dict[str, tuple[str, float]] = {}
        for week in weeks:
            held = self._weeks.get((week, team))
            if held is None:
                return {}
            for player, (name, points) in held.items():
                out[player] = (name, round(out.get(player, (name, 0.0))[1] + points, 2))
        return out


def matchups_of(snapshot: EspnHistorySnapshot) -> list[Matchup]:
    """The matchups with ESPN's scores; a read that sends none (an older extension) has
    each team's starters added up, week by week."""
    lineups = _Lineups(snapshot)

    def side(team: int, score: float, weeks: list[int]) -> Scored:
        return Scored(team=team, score=round(score, 2), players=lineups.of(weeks, team))

    out = []
    for game in snapshot.games:
        weeks = sorted(snapshot.matchup_weeks.get(game.week, [game.week]))
        if game.home_score == 0 and game.away_score == 0:
            continue
        out.append(
            Matchup(
                week=game.week,
                last_nfl_week=weeks[-1],
                home=side(game.home, game.home_score, weeks),
                away=side(game.away, game.away_score, weeks),
            )
        )
    if snapshot.games:
        return out
    for week in snapshot.weeks:
        for team in week.teams:
            players = lineups.of([week.week], team.id)
            if players:
                total = sum(points for _, points in players.values())
                out.append(
                    Matchup(
                        week=week.week,
                        last_nfl_week=week.week,
                        home=side(team.id, total, [week.week]),
                    )
                )
    return out


def read_of(snapshot: EspnHistorySnapshot, read_at: datetime) -> Read:
    return Read(
        season=snapshot.season,
        read_at=read_at,
        name=league_name(snapshot),
        team=sent_team(snapshot),
        team_names=team_names(snapshot),
        matchups=matchups_of(snapshot),
    )


def _key(week: int, home: int, away: int | None) -> tuple[int, frozenset[int]]:
    return week, frozenset({home} if away is None else {home, away})


def _players(old: Scored, new: Scored) -> list[PlayerChange]:
    """Who moved, when both reads name the team's starters."""
    if not old.players or not new.players:
        return []
    out = []
    for player in sorted({*old.players, *new.players}):
        name, before = old.players.get(player, ("", 0.0))
        other, after = new.players.get(player, ("", 0.0))
        if abs(after - before) >= SMALLEST_PLAYER:
            out.append(PlayerChange(team=new.team, name=other or name, before=before, after=after))
    return out


def _compared(old: Matchup, new: Matchup, seen_at: datetime) -> Change | None:
    now = {s.team: s for s in (new.home, new.away) if s is not None}
    pairs = [(s, now[s.team]) for s in (old.home, old.away) if s is not None and s.team in now]
    if not any(abs(after.score - before.score) >= SMALLEST - 1e-9 for before, after in pairs):
        return None
    sides = [Side(team=b.team, before=b.score, after=a.score) for b, a in pairs]
    return Change(
        week=old.week,
        last_nfl_week=old.last_nfl_week,
        home=sides[0],
        away=sides[1] if len(sides) > 1 else None,
        players=[one for before, after in pairs for one in _players(before, after)][:MOST_PLAYERS],
        seen_at=seen_at,
    )


def _merged(kept: list[Change], found: list[Change]) -> list[Change]:
    """A matchup changed again keeps its first ``before``; one changed back is dropped."""
    by = {_key(c.week, c.home.team, c.away.team if c.away else None): c for c in kept}
    for change in found:
        key = _key(change.week, change.home.team, change.away.team if change.away else None)
        first = by.pop(key, None)
        kept_change = change if first is None else _since(first, change)
        if kept_change is not None:
            by[key] = kept_change
    return sorted(by.values(), key=lambda c: (c.week, c.home.team))[-MOST_CHANGES:]


def _since(first: Change, latest: Change) -> Change | None:
    began = {s.team: s.before for s in (first.home, first.away) if s is not None}
    sides = [
        s.model_copy(update={"before": began.get(s.team, s.before)})
        for s in (latest.home, latest.away)
        if s is not None
    ]
    if all(abs(s.after - s.before) < SMALLEST - 1e-9 for s in sides):
        return None
    players = {(p.team, p.name): p for p in first.players}
    for player in latest.players:
        old = players.get((player.team, player.name))
        before = player.before if old is None else old.before
        players[(player.team, player.name)] = player.model_copy(update={"before": before})
    return latest.model_copy(
        update={
            "home": sides[0],
            "away": sides[1] if len(sides) > 1 else None,
            "players": [p for p in players.values() if abs(p.after - p.before) >= SMALLEST_PLAYER][
                :MOST_PLAYERS
            ],
        }
    )


def next_read(old: Read | None, new: Read) -> Read | None:
    """What to keep once ``new`` has come in after ``old``; ``None``: ``new`` is older
    than what is kept, so nothing changes."""
    if old is None or old.season < new.season:
        newest = sorted(new.matchups, key=lambda m: m.week, reverse=True)[:MOST_MATCHUPS]
        return new.model_copy(update={"matchups": newest})
    if old.season > new.season:
        return None
    later = {_key(m.week, m.home.team, m.away.team if m.away else None): m for m in new.matchups}
    found = []
    held: dict[tuple[int, frozenset[int]], Matchup] = {}
    for matchup in old.matchups:
        key = _key(matchup.week, matchup.home.team, matchup.away.team if matchup.away else None)
        held[key] = matchup
        same = later.get(key)
        if same is None or old.read_at < settled_from(old.season, matchup.last_nfl_week):
            continue
        change = _compared(matchup, same, new.read_at)
        if change is not None:
            found.append(change)
    # A week this read lacks stays as it was last seen.
    held.update(later)
    # Past the limit the newest read's go first, then the latest weeks.
    keys = sorted(held, key=lambda k: (k in later, k[0]), reverse=True)[:MOST_MATCHUPS]
    return new.model_copy(
        update={"matchups": [held[k] for k in keys], "changes": _merged(old.changes, found)}
    )


class KeptRead:
    def __init__(self, read: Read, at: float, keep: float) -> None:
        self.read = read
        self.at = at
        self.keep = keep


class ChangeStore(LeagueMemory[KeptRead]):
    def _limits(self) -> tuple[int, int]:
        return MAX_LEAGUES_PER_CALLER, MAX_CALLERS

    def put(self, caller: str, league_id: str, read: Read, age: float = 0.0) -> None:
        self._keep(caller, league_id, KeptRead(read, self._monotonic() - age, SEASON_OVER_SECONDS))

    def get(self, caller: str, league_id: str) -> Read | None:
        kept = self._entry(caller, league_id)
        return None if kept is None else kept.read

    def leagues(self, caller: str) -> list[tuple[str, Read]]:
        self._expire(caller)
        return [(league, kept.read) for league, kept in self._by_caller.get(caller, {}).items()]
