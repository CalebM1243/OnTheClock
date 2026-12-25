"""The league's other games this week, read from what the lineup advice already holds: no
request of its own (docs/LINEUP.md, "Around the league"). Pure: no I/O. Team names only."""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any

from pydantic import Field

from ontheclock.adapters.sleeper.team_names import team_names_of
from ontheclock.lineups.league import EMPTY, LineupWeek, WeekGames, WeekTeam
from ontheclock.lineups.live import share_left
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


def _left(team: WeekTeam, week: LineupWeek, lines: WeekLines, at: datetime) -> int | None:
    if team.starters is None:
        return None
    count = 0
    for player_id in team.starters:
        if player_id == EMPTY:
            continue
        player = week.players.get(player_id)
        if player is None:
            return None  # a player we don't rate (a defender): his game isn't known
        game = None if player.team is None else lines.games.get(player.team)
        plays = player.chance != 0.0 and player.counted > 0.0
        if game is not None and plays and share_left(game.kickoff, at) > 0.0:
            count += 1
    return count


def around_league(week: LineupWeek, lines: WeekLines | None, now: datetime) -> Around | None:
    """The week's scores at ``now``; ``None`` before the first kickoff the read could have
    seen, and without a schedule to tell."""
    found = week.around
    if found is None or lines is None:
        return None
    at = found.read_at or now
    if not any(game.kickoff <= at for game in lines.games.values()):
        return None

    def score(team: WeekTeam) -> TeamScore:
        points = None if team.points is None else round(team.points, 2)
        return TeamScore(team.team_id, team.name, points, _left(team, week, lines, at))

    mine = week.mine.team_id
    games = [(score(a), score(b)) for a, b in found.games]
    games = [(b, a) if b.team_id == mine else (a, b) for a, b in games]
    games.sort(key=lambda pair: pair[0].team_id != mine)
    ranked = sorted(
        (score(t) for t in found.ranked), key=lambda t: -math.inf if t.points is None else -t.points
    )
    ranked.sort(key=lambda t: t.points is None)
    if len(games) + len(ranked) < 2:
        return None  # nothing but my own game, which the page already shows
    return Around(tuple(games), tuple(ranked), tuple(t.name for t in found.idle), found.read_at)
