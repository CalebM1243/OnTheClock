"""The league's other games this week, read from what the lineup advice already holds: no
request of its own (docs/LINEUP.md, "Around the league"). Pure: no I/O. Team names only."""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Annotated, Any

from pydantic import Field

from ontheclock.adapters.sleeper.team_names import team_names_of
from ontheclock.domain.enums import Position
from ontheclock.lineups.league import EMPTY, LONG_MATCHUP, LineupWeek, WeekGames, WeekTeam
from ontheclock.lineups.live import FEW_LEFT, Remaining, share_left
from ontheclock.lineups.odds import Spread, doubtful_spread, player_spread, win_chance
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.matchup import WeekLines

MAX_TEAMS = 32
MAX_POINTS = 1e6


class EspnWeekUpload(EspnWaiverSnapshot):
    """The extension's read with the week's games. A class of its own: the January test
    reads leagues through :class:`EspnWaiverSnapshot`, which stays as it is (#247)."""

    games: Annotated[list[tuple[int, int]], Field(max_length=MAX_TEAMS)] | None = None
    """The team numbers of each game this matchup; ``None`` from older extensions, or when
    the schedule couldn't be read."""


@dataclass(frozen=True)
class TeamScore:
    team_id: str
    name: str
    points: float | None
    left: int | None
    """Starters with some of their game left; ``None`` when one of them isn't known."""
    projected: float | None = None
    """Where its score is headed: its points and what its starters have left to score.
    ``None`` for a team in no game, and wherever the week has no win odds."""
    chance: float | None = None
    """Its chance to win its game, with the lineups as they are set."""
    last: str | None = None
    """The one starter with some of his game left, where ``left`` is 1."""


@dataclass(frozen=True)
class Around:
    games: tuple[tuple[TeamScore, TeamScore], ...]
    """My game first."""
    ranked: tuple[TeamScore, ...]
    """Teams in no known game, highest score first: a guillotine league, or an ESPN league
    whose schedule wasn't sent."""
    idle: tuple[str, ...]
    """Teams without a game this week."""
    as_of: datetime | None
    """When the scores were read; ``None``: just now."""
    before: bool = False
    """No game of the week has kicked off: the games have forecasts and no scores."""


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if abs(value) < MAX_POINTS else None  # not NaN or infinite either


def _sleeper_points(entry: Mapping[str, Any]) -> float | None:
    """The team's score; one the commissioner set by hand counts first."""
    custom = _number(entry.get("custom_points"))
    return _number(entry.get("points")) if custom is None else custom


def sleeper_games(
    matchups: object, rosters: object, users: object, *, alive: Collection[str] | None = None
) -> WeekGames | None:
    """This week's games from Sleeper's ``matchups`` answer. ``alive``: a guillotine
    league's teams still in, ranked instead of paired. ``None`` when nothing reads."""
    names = team_names_of(users, rosters)
    known = {
        r["roster_id"]
        for r in (rosters if isinstance(rosters, list) else [])
        if isinstance(r, dict) and type(r.get("roster_id")) is int
    }
    teams: dict[int, WeekTeam] = {}
    pairs: dict[int, list[WeekTeam]] = {}
    idle: list[WeekTeam] = []
    for entry in matchups[:MAX_TEAMS] if isinstance(matchups, list) else []:
        number = entry.get("roster_id") if isinstance(entry, dict) else None
        if type(number) is not int or number not in known or number in teams:
            continue
        listed = entry.get("starters")
        starters = tuple(str(p) for p in listed) if isinstance(listed, list) else None
        team = WeekTeam(
            str(number), names.get(number, f"Team {number}"), _sleeper_points(entry), starters
        )
        teams[number] = team
        pair = entry.get("matchup_id")
        if type(pair) is int:
            pairs.setdefault(pair, []).append(team)
        else:
            idle.append(team)
    if not teams:
        return None
    if alive is not None:
        return WeekGames(ranked=tuple(t for t in teams.values() if t.team_id in alive))
    games = [(two[0], two[1]) for _, two in sorted(pairs.items()) if len(two) == 2]
    idle += [t for found in pairs.values() if len(found) != 2 for t in found]
    return WeekGames(games=tuple(games), idle=tuple(idle))


def espn_games(
    snapshot: EspnWaiverSnapshot, read_at: datetime, *, alive: Collection[str] | None = None
) -> WeekGames | None:
    """The same from the extension's last read. An extension that doesn't send the week's
    games yet gives my game, and the other teams ranked."""
    if not snapshot.actuals:
        return None
    actual = {p.id: p.actual or 0.0 for p in snapshot.players}
    teams = {
        t.id: WeekTeam(
            str(t.id),
            (t.name or "").strip() or f"Team {t.id}",
            None if t.starters is None else sum(actual.get(p, 0.0) for p in t.starters),
            None if t.starters is None else tuple(str(p) for p in t.starters),
        )
        for t in snapshot.teams[:MAX_TEAMS]
    }
    if alive is not None:
        ranked = tuple(t for t in teams.values() if t.team_id in alive)
        return WeekGames(ranked=ranked, read_at=read_at)
    sent = snapshot.games if isinstance(snapshot, EspnWeekUpload) else None
    listed: Iterable[Sequence[int]] = sent or ()
    if sent is None and snapshot.opponent_team_id is not None:
        listed = [(snapshot.team_id, snapshot.opponent_team_id)]
    games: list[tuple[WeekTeam, WeekTeam]] = []
    left = dict(teams)
    for home, away in listed:
        if home != away and home in left and away in left:
            games.append((left.pop(home), left.pop(away)))
    rest = tuple(left.values())
    if sent is None:
        return WeekGames(games=tuple(games), ranked=rest, read_at=read_at)
    return WeekGames(games=tuple(games), idle=rest, read_at=read_at)


def _left(
    team: WeekTeam, week: LineupWeek, lines: WeekLines, at: datetime
) -> tuple[str, ...] | None:
    """The starters with some of their game left, by id."""
    if team.starters is None:
        return None
    found: list[str] = []
    for player_id in team.starters:
        if player_id == EMPTY:
            continue
        player = week.players.get(player_id)
        if player is None:
            return None  # a player we don't rate (a defender): his game isn't known
        game = None if player.team is None else lines.games.get(player.team)
        plays = player.chance != 0.0 and player.counted > 0.0
        if game is not None and plays and share_left(game.kickoff, at) > 0.0:
            found.append(player_id)
    return tuple(found)


Curves = list[tuple[Position | None, Spread]]


def _to_come(team: WeekTeam, week: LineupWeek, lines: WeekLines, at: datetime) -> Curves | None:
    """What each starter has still to score at ``at``, as the lineup's own win odds count
    it (``advice._Roster.left``): a game that is on counts for the share of it left, and a
    starter we don't rate counts as nothing. ``None`` without a lineup."""
    if team.starters is None:
        return None
    found: Curves = []
    for player_id in team.starters:
        player = week.players.get(player_id)
        if player is None:
            continue
        sits = player.chance == 0.0
        game = None if player.team is None else lines.games.get(player.team)
        if game is None:
            continue  # no game this week: nothing left, as "left" counts him
        if game.kickoff <= at:
            # His game is on or over: the doubt about playing is settled.
            whole = player_spread(player.position, 0.0 if sits else player.this_week)
            share = share_left(game.kickoff, at)
            left = Spread(whole.mean * share, whole.variance * share)
        else:
            points = 0.0 if sits else max(player.counted, 0.0)
            left = doubtful_spread(player.position, points, player.plays)
        if left.mean > 0.0:
            found.append((player.position, left))
    return found


def _forecast(
    pair: tuple[WeekTeam, WeekTeam], week: LineupWeek, lines: WeekLines, at: datetime
) -> tuple[tuple[float, float], float] | None:
    """(each side's projected score, the first side's chance to win), the way my own game
    is worked out: a bell curve, or each player's own curve when few are left. ``None``
    where a side has no score or no lineup."""
    sides = [(t.points, _to_come(t, week, lines, at)) for t in pair]
    (a_points, a_left), (b_points, b_left) = sides
    if a_points is None or b_points is None or a_left is None or b_left is None:
        return None
    a = Spread(a_points + math.fsum(s.mean for _, s in a_left), sum(s.variance for _, s in a_left))
    b = Spread(b_points + math.fsum(s.mean for _, s in b_left), sum(s.variance for _, s in b_left))
    if len(a_left) + len(b_left) >= FEW_LEFT:
        chance = win_chance(a, b)
    else:
        chance = Remaining().chance(a_left, b_left, a_points - b_points)
    return (a.mean, b.mean), chance


def around_league(week: LineupWeek, lines: WeekLines | None, now: datetime) -> Around | None:
    """The week's scores at ``now``, and before the week's first kickoff its games with
    their forecasts. ``None`` without a schedule to tell, for scores read before a first
    kickoff that has passed since, and before it where no other game has a forecast."""
    found = week.around
    if found is None or lines is None:
        return None
    lines = lines.as_played(now)
    at = found.read_at or now
    before = not any(game.kickoff <= at for game in lines.games.values())
    if before and any(game.kickoff <= now for game in lines.games.values()):
        return None  # read before the first kickoff, which has been since

    def score(team: WeekTeam) -> TeamScore:
        points = None if team.points is None else round(team.points, 2)
        left = _left(team, week, lines, at)
        count = None if left is None else len(left)
        last = left[0] if left is not None and count == 1 else None
        return TeamScore(team.team_id, team.name, points, count, last=last)

    def game(pair: tuple[WeekTeam, WeekTeam]) -> tuple[TeamScore, TeamScore]:
        a, b = score(pair[0]), score(pair[1])
        # Best ball counts lineups nobody set, and a two-week game has a week we don't have.
        known = None if week.best_ball or week.no_odds == LONG_MATCHUP else forecast(pair)
        if known is None:
            return a, b
        (a_ends, b_ends), chance = known
        return (
            replace(a, projected=round(a_ends, 1), chance=round(chance, 4)),
            replace(b, projected=round(b_ends, 1), chance=round(1.0 - chance, 4)),
        )

    def forecast(pair: tuple[WeekTeam, WeekTeam]) -> tuple[tuple[float, float], float] | None:
        return _forecast(pair, week, lines, at)

    mine = week.mine.team_id
    games = [game(pair) for pair in found.games]
    games = [(b, a) if b.team_id == mine else (a, b) for a, b in games]
    games.sort(key=lambda pair: pair[0].team_id != mine)
    ranked = sorted(
        (score(t) for t in found.ranked), key=lambda t: -math.inf if t.points is None else -t.points
    )
    ranked.sort(key=lambda t: t.points is None)
    idle = tuple(t.name for t in found.idle)
    if before:
        # Nobody has scored, so there is nothing to rank: only games with a forecast.
        told = [
            (
                replace(a, points=None, left=None, last=None),
                replace(b, points=None, left=None, last=None),
            )
            for a, b in games
            if a.chance is not None
        ]
        if not any(a.team_id != mine for a, _ in told):
            return None
        return Around(tuple(told), (), idle, found.read_at, before=True)
    if len(games) + len(ranked) < 2:
        return None  # nothing but my own game, which the page already shows
    return Around(tuple(games), tuple(ranked), idle, found.read_at)
