"""One person's last result in a Sleeper league, read from that week alone.

This week asks for it on the days between two weeks (issue #1475). The week story has it
too, but that reads and grades the whole season, over 30 calls to Sleeper for a league."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.seasons import finished_week, obj, to_league_season
from ontheclock.adapters.sleeper.team_names import read_team_names, rosters_by_owner
from ontheclock.adapters.sleeper.weeks import read_week, with_set_scores
from ontheclock.inseason.seasons import LeagueKindCode, LeagueSeason, finite_numbers
from ontheclock.story.facts import ChopTeam, chop_of
from ontheclock.transactions.season import sleeper_knockout, sleeper_schedule
from ontheclock.transactions.whatif import Game
from ontheclock.waivers.season_end import LAST_NFL_WEEK, sleeper_long_matchups


@dataclass(frozen=True, slots=True)
class Chopped:
    """A guillotine week: what :func:`ontheclock.story.last_week.got_through` asks."""

    out: tuple[ChopTeam, ...]
    decided: bool
    mine: float | None
    team: int


@dataclass(frozen=True, slots=True)
class Result:
    season: int
    week: int
    """The league's newest finished week; for a two-week matchup, its second."""
    scores: tuple[float, float] | None = None
    """The person's points, then the opponent's."""
    chopped: Chopped | None = None


def _scores(
    games: tuple[Game, ...], weeks: tuple[int, ...], team: int
) -> tuple[float, float] | None:
    """The points over ``weeks``; ``None`` without a game in each."""
    mine = theirs = 0.0
    for week in weeks:
        game = next((g for g in games if g.week == week and team in (g.home, g.away)), None)
        if game is None:
            return None
        home = game.home == team
        mine += game.home_score if home else game.away_score
        theirs += game.away_score if home else game.home_score
    return round(mine, 2), round(theirs, 2)


async def _chopped(
    client: SleeperClient,
    league_id: str,
    season: LeagueSeason,
    rosters: list[Any],
    rows: list[Any],
    week: int,
    team: int,
) -> Chopped:
    scores = {
        row["roster_id"]: float(row["points"])
        for row in rows
        if isinstance(row, Mapping)
        and isinstance(row.get("roster_id"), int)
        and isinstance(row.get("points"), int | float)
    }
    names = await read_team_names(client, league_id, rosters)
    label = {
        t: names.get(t) or f"Team {t}" for t in {*scores, *(r.roster_id for r in season.rosters)}
    }
    out, decided, playing = chop_of(week, scores, label, sleeper_knockout(season))
    return Chopped(out, decided, playing.get(team), team)


async def last_result(client: SleeperClient, league_id: str, user: str) -> Result | None:
    """``user``'s newest result, by the rules of the week story; ``None`` when there is
    none to tell: no finished week, no team, or the first half of a two-week matchup."""
    league = obj(await client.get_raw(f"/league/{league_id}"))
    state = obj(await client.get_raw_nfl_state())
    week = finished_week(league, state, max_week=LAST_NFL_WEEK)
    if not 1 <= week < LAST_NFL_WEEK:
        return None
    rosters = await client.get_raw(f"/league/{league_id}/rosters")
    if not isinstance(rosters, list):
        raise UnexpectedPayloadError("rosters are not a list")
    long = sleeper_long_matchups(finite_numbers(league.get("settings")), len(rosters))
    span = long.get(week, (week,))
    team = rosters_by_owner(rosters).get((await client.get_user(user)).user_id)
    if team is None or week != span[-1]:
        return None
    weeks: dict[int, tuple[Any, Any]] = {}
    for number in span:
        rows = await read_week(client, league_id, "matchups", number, league=league, state=state)
        if not isinstance(rows, list):
            raise UnexpectedPayloadError("a week is not a list")
        weeks[number] = (with_set_scores(rows), [])
    try:
        season = to_league_season(league, rosters, weeks, hasher=lambda x: x)
    except ValueError as exc:
        raise UnexpectedPayloadError(str(exc)) from exc
    year = int(season.season)
    if season.kind is LeagueKindCode.GUILLOTINE:
        found = await _chopped(client, league_id, season, rosters, weeks[week][0], week, team)
        return Result(year, week, chopped=found)
    return Result(year, week, scores=_scores(sleeper_schedule(season).games, span, team))
