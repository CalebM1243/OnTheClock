"""A live Sleeper league's week for one team: the league, its rosters, this week's
matchups and the projections the waiver service keeps. Read-only."""

from __future__ import annotations

import math
from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import replace
from datetime import datetime
from typing import Any, TypedDict

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.adapters.sleeper.shared import reading_fresh
from ontheclock.adapters.sleeper.whole import check_lineups
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.lineups.around import sleeper_games
from ontheclock.lineups.espn import GUILLOTINE, KNOCKED_OUT
from ontheclock.lineups.league import (
    EMPTY,
    LONG_MATCHUP,
    Knockout,
    LineupTeam,
    LineupWeek,
    Playoffs,
)
from ontheclock.lineups.playoffs import Brackets, PlayoffWeek
from ontheclock.lineups.subs import valid_max_subs
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.sleeper import sleeper_league
from ontheclock.waivers.elimination_sleeper import elimination_state, is_guillotine, league_over
from ontheclock.waivers.live import MAX_SEATS, LivePlayer
from ontheclock.waivers.roster_size import OverRoster
from ontheclock.waivers.rules import IDP_SLOTS
from ontheclock.waivers.season_end import sleeper_long_matchups, two_week_matchup
from ontheclock.waivers.service import (
    LeagueNotReadyError,
    WaiverService,
    settled,
    value,
)

NO_OPPONENT = "No opponent this week."
NEVER_AN_OPPONENT = "Teams in this league don't play each other."


def _why_no_opponent(
    entries: Mapping[int, Mapping[str, Any]], settings: Mapping[str, Any], week: int
) -> str:
    """A regular-season week in which nobody has an opponent is no bye: this league has none.
    In the playoffs that can be the weeks after the final."""
    start = settings.get("playoff_week_start") or 0
    regular = not start or week < start
    paired = any(entry.get("matchup_id") is not None for entry in entries.values())
    return NEVER_AN_OPPONENT if regular and entries and not paired else NO_OPPONENT


class LineupService:
    def __init__(self, waivers: WaiverService, *, espn_for_all: bool = True) -> None:
        """``espn_for_all``: whether every account's numbers are averaged with ESPN's. Off
        once sign-up is open: then only the operator's own page and alert are."""
        self._waivers = waivers
        self._espn_for_all = espn_for_all
        self._brackets: Brackets | None = None

    async def week(
        self,
        league_id: str,
        username: str,
        *,
        owner: bool = False,
        drops: bool = True,
        game_day: bool = False,
        fresh: bool = False,
        operator: bool = False,
    ) -> LineupWeek:
        """The person's week. ``drops``: for a team over its roster limit, also work out whom
        to drop (a second read); without it only how many. ``game_day``: for the alerts, a
        league in which nobody has a lineup is an answer with something missing, not a league
        of empty lineups. ``fresh``: who plays where is read anew, not from a kept copy (the
        page is looking for a change the person has just made)."""
        client = self._waivers.client
        # Side by side; their errors are raised in the order the reads used to run.
        league_r, rosters_r, users_r, state_r, who_r = await settled(
            client.get_raw(f"/league/{league_id}"),
            self._seats_read(f"/league/{league_id}/rosters", fresh),
            client.get_raw(f"/league/{league_id}/users"),
            client.get_raw_nfl_state(),
            client.get_user(username),
        )
        league, rosters = obj(value(league_r)), value(rosters_r)
        users, state = value(users_r), obj(value(state_r))
        week = state.get("week")
        season = str(league.get("season") or "")
        week = await self._waivers.week_for(
            state, league, rosters, "lineup advice is for the regular season"
        )
        if over := league_over(league, rosters, week):
            raise LeagueNotReadyError(over)
        user_id = value(who_r).user_id
        matchups_r, players_r = await settled(
            self._seats_read(f"/league/{league_id}/matchups/{week}", fresh),
            self._waivers.league_players(
                league,
                season,
                week,
                rosters,
                owner=owner,
                average=self._espn_for_all or operator,
            ),
        )
        try:
            matchups = value(matchups_r)
        except NotFoundError as exc:  # its league was just read: Sleeper's trouble
            raise PlatformUnavailableError(str(exc)) from exc
        players, read_at, _, _, source = value(players_r)
        made = sleeper_week(
            league=league, rosters=rosters, users=users, matchups=matchups, week=week,
            players=players, projections_at=read_at, user_id=user_id,
        )  # fmt: skip
        starts_defenders = not IDP_SLOTS.isdisjoint(made.seats)
        if game_day:
            check_lineups(league, rosters, matchups, len(made.seats))
        return replace(
            made,
            defenders=await self._waivers.defenders(season, week) if starts_defenders else {},
            weekly_source=source,
            averaged=any(p.averaged for p in players.values()),
            league_name=str(league.get("name") or ""),
            playoffs=await self._playoffs(league_id, league, rosters, made),
            around=sleeper_games(matchups, rosters, users, alive=_alive(league, rosters, week)),
            over=await self._over(league_id, username, league, rosters, made, owner, drops),
        )

    async def _seats_read(self, path: str, fresh: bool) -> Any:
        with reading_fresh() if fresh else nullcontext():
            return await self._waivers.client.get_raw(path)

    async def _over(
        self,
        league_id: str,
        username: str,
        league: Mapping[str, Any],
        rosters: object,
        made: LineupWeek,
        owner: bool,
        drops: bool,
    ) -> OverRoster | None:
        """The team holding more players than the league allows; ``None`` once it is out."""
        if made.out or not isinstance(rosters, list):
            return None
        number = int(made.mine.team_id)
        mine = next(
            (r for r in rosters if isinstance(r, dict) and r.get("roster_id") == number), None
        )
        if mine is None:
            return None
        return await self._waivers.over_roster(
            league_id, username, league, mine, owner=owner, names=drops
        )

    @property
    def waivers(self) -> WaiverService:
        """The service whose projections these lineups are made from."""
        return self._waivers

    async def _playoffs(
        self, league_id: str, league: Mapping[str, Any], rosters: Any, made: LineupWeek
    ) -> Playoffs | None:
        settings = finite_numbers(league.get("settings"))
        start = settings.get("playoff_week_start", 0)
        if is_guillotine(league) or not 1 < start <= made.week:
            return None
        if self._brackets is None:
            self._brackets = Brackets(self._waivers.client)
        listed = [r.get("roster_id") for r in rosters if isinstance(r, dict)] if rosters else []
        at = PlayoffWeek(settings, [t for t in listed if type(t) is int], made.week)
        return await self._brackets.label(league_id, int(made.mine.team_id), at)

    async def team_weeks(self, league_id: str, *, owner: bool = False) -> dict[int, LineupWeek]:
        """Every team's week, each as that team's own Lineup tab would read it, keyed by
        roster id (a roster without an owner has none).

        Raises :class:`LeagueNotReadyError` outside the league's own season."""
        client = self._waivers.client
        league_r, rosters_r, users_r, state_r = await settled(
            client.get_raw(f"/league/{league_id}"),
            client.get_raw(f"/league/{league_id}/rosters"),
            client.get_raw(f"/league/{league_id}/users"),
            client.get_raw_nfl_state(),
        )
        league, rosters = obj(value(league_r)), value(rosters_r)
        users, state = value(users_r), obj(value(state_r))
        week = state.get("week")
        season = str(league.get("season") or "")
        week = await self._waivers.week_for(
            state, league, rosters, "lineup advice is for the regular season"
        )
        matchups_r, players_r = await settled(
            client.get_raw(f"/league/{league_id}/matchups/{week}"),
            self._waivers.league_players(
                league, season, week, rosters, owner=owner, average=self._espn_for_all
            ),
        )
        matchups = value(matchups_r)
        players, read_at, _, _, source = value(players_r)
        out: dict[int, LineupWeek] = {}
        for roster in rosters if isinstance(rosters, list) else []:
            owner_id = _owner_of(roster)
            number = roster.get("roster_id") if isinstance(roster, dict) else None
            if owner_id is None or type(number) is not int:
                continue
            made = sleeper_week(
                league=league, rosters=rosters, users=users, matchups=matchups, week=week,
                players=players, projections_at=read_at, user_id=owner_id,
            )  # fmt: skip
            out[number] = replace(
                made,
                weekly_source=source,
                averaged=any(p.averaged for p in players.values()),
                league_name=str(league.get("name") or ""),
            )
        return out


def _alive(league: Mapping[str, Any], rosters: object, week: int) -> frozenset[str] | None:
    """A guillotine league's teams still in; ``None`` for any other league."""
    if not is_guillotine(league):
        return None
    state = elimination_state(league, rosters if isinstance(rosters, list) else [], week=week)
    return frozenset() if state is None else frozenset(str(t.roster_id) for t in state.alive)


def _owner_of(roster: object) -> str | None:
    """A roster's owner (or a co-owner), by Sleeper user id."""
    if not isinstance(roster, dict):
        return None
    for candidate in (roster.get("owner_id"), *(roster.get("co_owners") or [])):
        if isinstance(candidate, str) and candidate:
            return candidate
    return None


def sleeper_week(
    *,
    league: Mapping[str, Any],
    rosters: object,
    users: object,
    matchups: object,
    week: int,
    players: Mapping[str, LivePlayer],
    projections_at: datetime | None,
    user_id: str,
) -> LineupWeek:
    read: TradeLeague = sleeper_league(
        league=league, rosters=rosters, users=users, week=week, players=players,
        projections_at=projections_at, user_id=user_id,
    )  # fmt: skip
    if len(read.seats) > MAX_SEATS:
        raise UnexpectedPayloadError(f"league lineup: more than {MAX_SEATS} starting seats")
    mine = next((t for t in read.teams if t.mine), None)
    if mine is None:
        raise NotFoundError("that user has no team in this league")
    entries = {
        e["roster_id"]: e
        for e in (matchups if isinstance(matchups, list) else [])
        if isinstance(e, dict) and type(e.get("roster_id")) is int
    }
    raw = (
        {r.get("roster_id"): r for r in rosters if isinstance(r, dict)}
        if isinstance(rosters, list)
        else {}
    )
    own = entries.get(int(mine.team_id))
    other = _partner(own, entries)
    opponent = next((t for t in read.teams if other is not None and t.team_id == str(other)), None)
    settings = finite_numbers(league.get("settings"))
    no_odds = _why_no_opponent(entries, settings, week) if opponent is None else None
    if (
        no_odds is None
        and not is_guillotine(league)
        and two_week_matchup(settings, week, len(read.teams))
    ):
        no_odds = LONG_MATCHUP  # the projections cover one week of the two
    out = False
    out_week = None
    knockout = None
    if is_guillotine(league):
        # Only the lowest score goes out: there is no one team to beat.
        state = elimination_state(league, rosters if isinstance(rosters, list) else [], week=week)
        out = state is not None and int(mine.team_id) in state.out
        out_week = state.out.get(int(mine.team_id)) if state is not None else None
        opponent, no_odds = None, KNOCKED_OUT if out else GUILLOTINE
        if state is not None and not out:
            # The chance to survive takes the place of win odds.
            no_odds = None
            alive = {str(t.roster_id) for t in state.alive}
            knockout = Knockout(
                tuple(
                    _team(t, entries.get(int(t.team_id)), raw.get(int(t.team_id)))
                    for t in read.teams
                    if t.team_id in alive and t.team_id != mine.team_id
                ),
                last_week=state.week >= state.final_week,
            )
    return LineupWeek(
        week=week,
        seats=read.seats,
        players=players,
        mine=_team(mine, own, raw.get(int(mine.team_id))),
        opponent=None
        if opponent is None
        else _team(opponent, entries.get(int(opponent.team_id)), raw.get(int(opponent.team_id))),
        no_odds=no_odds,
        projections_at=projections_at,
        out=out,
        out_week=out_week,
        knockout=knockout,
        scoring=finite_numbers(league.get("scoring_settings")),
        teams=tuple(
            _team(t, entries.get(int(t.team_id)), raw.get(int(t.team_id))) for t in read.teams
        ),
        season=_season(league),
        scored=_scored(entries, own, None if opponent is None else opponent.team_id),
        max_subs=_max_subs(league),
        best_ball=_best_ball(league),
        median_game=settings.get("league_average_match") == 1,
        **_long(settings, week, len(read.teams), is_guillotine(league)),
    )


class _Long(TypedDict):
    long_matchup: bool
    first_of_two: bool | None


def _long(settings: Mapping[str, float], week: int, teams: int, guillotine: bool) -> _Long:
    pair = None if guillotine else sleeper_long_matchups(settings, teams).get(week)
    return _Long(long_matchup=pair is not None, first_of_two=pair and pair[0] == week)


def _best_ball(league: Mapping[str, Any]) -> bool:
    settings = league.get("settings")
    return isinstance(settings, Mapping) and bool(settings.get("best_ball"))


def _max_subs(league: Mapping[str, Any]) -> int | None:
    """Auto-subs, where the league has them on: never a guillotine or best ball league."""
    settings = league.get("settings")
    if is_guillotine(league) or not isinstance(settings, Mapping) or settings.get("best_ball"):
        return None
    return valid_max_subs(settings)


def _season(league: Mapping[str, Any]) -> int:
    text = str(league.get("season") or "")
    return int(text) if text.isdecimal() else 0


def _scored(
    entries: Mapping[int, Mapping[str, Any]], own: Mapping[str, Any] | None, other: str | None
) -> dict[str, float] | None:
    """What every player has scored; ``None`` when my matchup, or theirs, doesn't say."""
    needed = [own, None if other is None else entries.get(int(other))]
    if any(
        e is None or not isinstance(e.get("players_points"), dict)
        for e in (needed if other is not None else needed[:1])
    ):
        return None
    return {
        str(player): float(points)
        for e in entries.values()
        if isinstance(listed := e.get("players_points"), dict)
        for player, points in listed.items()
        if isinstance(points, int | float) and math.isfinite(points)
    }


def _partner(own: Mapping[str, Any] | None, entries: Mapping[int, Mapping[str, Any]]) -> int | None:
    """The other roster with the same ``matchup_id`` (``None``: a bye or no matchup)."""
    if own is None or own.get("matchup_id") is None:
        return None
    others = [
        number
        for number, entry in entries.items()
        if entry is not own and entry.get("matchup_id") == own["matchup_id"]
    ]
    return others[0] if len(others) == 1 else None


def _team(
    team: TradeTeam, matchup: Mapping[str, Any] | None, roster: Mapping[str, Any] | None
) -> LineupTeam:
    listed = (matchup or {}).get("starters")
    if not isinstance(listed, list):
        listed = (roster or {}).get("starters")
    starters = (
        tuple(str(p) if isinstance(p, str | int) else EMPTY for p in listed)
        if isinstance(listed, list)
        else None
    )
    reserve = (roster or {}).get("reserve")
    ir = tuple(str(p) for p in reserve) if isinstance(reserve, list) else ()
    taxi = tuple(p for p in team.reserve if p not in ir)
    return LineupTeam(
        team.team_id, team.label, team.active, starters, in_slot_order=True, ir=ir, taxi=taxi
    )
