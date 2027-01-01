"""The report card for a live Sleeper league: read the league's season to date, then
grade it (:mod:`ontheclock.transactions.grade`)."""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.projections import position_of
from ontheclock.adapters.sleeper.seasons import finished_week, obj, to_league_season
from ontheclock.adapters.sleeper.team_names import read_team_names, rosters_by_owner
from ontheclock.adapters.sleeper.weeks import in_week_order, read_week, with_set_scores
from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import (
    LeagueKindCode,
    LeagueSeason,
    TransactionStatus,
    finite_numbers,
)
from ontheclock.luck.compute import Standing, luck_of
from ontheclock.luck.injuries import InjuryBase
from ontheclock.shared_read import SharedReads
from ontheclock.story.facts import story_of
from ontheclock.trades.deadline import closes_at
from ontheclock.transactions.activity import UNKNOWN_PLAYER, Activity, newest, sleeper_moves
from ontheclock.transactions.all_league import all_league_of
from ontheclock.transactions.built import built_of
from ontheclock.transactions.defenders import with_defenders
from ontheclock.transactions.draft import DraftCard, grade_draft, picks_of
from ontheclock.transactions.extras import beside_players, extras_of
from ontheclock.transactions.grade import Move, Report, SeasonData, grade_season
from ontheclock.transactions.late_start import first_week, since_start
from ontheclock.transactions.player_path import PlayerPath, paths_of
from ontheclock.transactions.regret import regret_of
from ontheclock.transactions.report import Card, CardPlayer, card_of, counted_trades
from ontheclock.transactions.season import (
    pairings_as_read,
    season_input,
    sleeper_knockout,
    sleeper_pairings,
    sleeper_schedule,
)
from ontheclock.transactions.season_gap import GapTeam, gap_of
from ontheclock.transactions.whatif import whatif_of
from ontheclock.waivers.replay import ReplayError
from ontheclock.waivers.rules import VALUED
from ontheclock.waivers.season_end import sleeper_long_matchups, sleeper_over

MAX_WEEK = 18
KEEP_SECONDS = 600.0
"""A graded league is kept this long (a read is about 35 Sleeper calls)."""
MAX_KEPT = 50
BIDDING = 2
"""Sleeper's ``waiver_type`` for waivers that go to the highest bid."""
LATEST_SECONDS = 120.0
"""How long "Lately" keeps the running week's moves."""
_SEASON = re.compile(r"\d{4}")


class TransactionsNotReadyError(ValueError):
    """The league has no played week yet, or can't be graded."""


@dataclass(frozen=True)
class _Kept:
    card: Card
    at: float


@dataclass(frozen=True)
class _Seen:
    """What the report card read of a league's moves, for "Lately"."""

    finished: tuple[Activity, ...]
    """The newest moves of the finished weeks."""
    upto: int
    bids: bool
    """Whether waivers go to the highest bid."""
    season: str


def _standings(season: LeagueSeason) -> dict[int, Standing]:
    return {
        r.roster_id: Standing(r.wins, r.losses, r.ties or 0, r.points_for, r.points_against)
        for r in season.rosters
        if r.wins is not None and r.losses is not None
    }


def _knocked_out(season: LeagueSeason) -> dict[int, int]:
    """In a guillotine league: team -> the week it went out."""
    return {r.roster_id: r.eliminated_week for r in season.rosters if r.eliminated_week}


def _sleeper_paths(
    data: SeasonData, moves: list[Move], season: LeagueSeason
) -> dict[str, PlayerPath]:
    bids = {
        (week.week, team, player): t.bid
        for week in season.weeks
        for t in week.transactions
        if t.status is TransactionStatus.COMPLETE and t.bid is not None
        for player, team in t.adds.items()
    }
    draft = season.draft
    picks = [] if draft is None else picks_of(draft)
    auction = draft is not None and draft.type == "auction"
    return paths_of(data, moves, picks, bids=bids, auction=auction)


async def _gap(
    data: SeasonData,
    moves: list[Move],
    season: LeagueSeason,
    last_week: int,
    names: Mapping[str, str],
    about: Callable[[str], tuple[str | None, str | None]],
) -> tuple[GapTeam, ...] | None:
    """What each team could have started (:mod:`.season_gap`); none in best ball, where
    there is no lineup to set."""
    if season.best_ball:
        return None
    return await asyncio.to_thread(
        gap_of,
        data,
        moves,
        [] if season.draft is None else picks_of(season.draft),
        last_week=last_week,
        dynasty=season.kind is LeagueKindCode.DYNASTY,
        names=names,
        about=about,
        first_week=first_week(season),
    )


def trades_closed(league: Mapping[str, Any], finished: int) -> bool:
    """Whether a Sleeper league takes no more trades once ``finished`` weeks are over:
    trades are switched off, the deadline week has passed (0 or 99: no deadline), or the
    day has (Yahoo gives one in place of a week)."""
    settings = obj(league.get("settings"))
    if settings.get("disable_trades") == 1:
        return True
    closes = closes_at(settings)
    if closes is not None:
        return datetime.now(UTC) > closes
    deadline = settings.get("trade_deadline")
    return isinstance(deadline, int) and 1 <= deadline <= min(finished, MAX_WEEK)


class TransactionService:
    def __init__(
        self,
        client: SleeperClient,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        listed: Callable[[], Mapping[str, SleeperPlayer]] = dict,
        name_of: Callable[[str], str | None] = lambda _player: None,
    ) -> None:
        """``listed``: Sleeper's player list as held now, for the names of players without
        a projection (defensive players). ``name_of``: the league's site's own name for a
        player neither has (Yahoo)."""
        self._name_of = name_of
        self._client = client
        self._listed = listed
        self._monotonic = monotonic
        self._kept: dict[str, _Kept] = {}
        self._seen: dict[str, _Seen] = {}
        self._latest: dict[str, tuple[tuple[Activity, ...], float]] = {}
        self._lock = asyncio.Lock()
        self._reading = SharedReads[Card]()
        self._names: tuple[Mapping[str, str], Mapping[str, Position], Mapping[str, str]] | None = (
            None
        )
        self._names_season = ""
        self._drafts: dict[str, DraftCard | None] = {}

    async def report(self, league_id: str) -> Card:
        kept = self._kept.get(league_id)
        if kept is not None and self._monotonic() - kept.at < KEEP_SECONDS:
            return kept.card
        return await self._reading.get(league_id, lambda: self._read_and_keep(league_id))

    async def _read_and_keep(self, league_id: str) -> Card:
        card = await self._read(league_id)
        if len(self._kept) >= MAX_KEPT:
            oldest = next(iter(self._kept))
            self._kept.pop(oldest)
            self._seen.pop(oldest, None)
            self._latest.pop(oldest, None)
        self._kept[league_id] = _Kept(card, self._monotonic())
        return card

    async def activity(self, league_id: str) -> tuple[Activity, ...]:
        """The league's newest moves (:mod:`.activity`): the finished weeks as the report
        card read them, and the running week, which the card does not grade, read here."""
        await self.report(league_id)
        seen = self._seen[league_id]
        if seen.upto >= MAX_WEEK:
            return seen.finished
        return newest(await self._running_week(league_id, seen), seen.finished)

    async def all_claims(self, league_id: str, league: Any, state: Any) -> tuple[Activity, ...]:
        """Every completed move of the season so far, the running week too, for the biggest
        winning bids (:mod:`ontheclock.waivers.money`). Finished weeks come from what the
        client keeps."""
        upto = min(finished_week(league, state, max_week=MAX_WEEK) + 1, MAX_WEEK)
        weeks: dict[int, Any] = {}
        for number in range(1, upto + 1):
            payload = await self._week(league_id, "transactions", number, league, state)
            if not isinstance(payload, list):
                raise UnexpectedPayloadError("a week is not a list")
            weeks[number] = payload
        about = await self._about(str(obj(league).get("season") or ""))
        return sleeper_moves(weeks, about, bids=True, every=True)

    async def _running_week(self, league_id: str, seen: _Seen) -> tuple[Activity, ...]:
        found = self._latest.get(league_id)
        if found is not None and self._monotonic() < found[1]:
            return found[0]
        week = seen.upto + 1
        payload = await self._client.get_raw(f"/league/{league_id}/transactions/{week}")
        if not isinstance(payload, list):
            raise UnexpectedPayloadError("a week is not a list")
        about = await self._about(seen.season)
        moves = sleeper_moves({week: payload}, about, bids=seen.bids)
        self._latest[league_id] = (moves, self._monotonic() + LATEST_SECONDS)
        return moves

    async def _about(self, season: str) -> Callable[[str], CardPlayer]:
        names, positions, teams = await self._named(season)
        positions = {**positions, **self._defenders()}
        return lambda player: self._player(player, names, positions, teams)

    def _player(
        self,
        player: str,
        names: Mapping[str, str],
        positions: Mapping[str, Position],
        teams: Mapping[str, str],
    ) -> CardPlayer:
        """A player of a move: the running week can name one the card has not met."""
        listed = self._listed().get(player)
        name = names.get(player) or (listed and listed.name) or self._name_of(player)
        position = positions.get(player) or (listed and listed.position)
        team = teams.get(player) or (listed and listed.team)
        return CardPlayer(player, name or UNKNOWN_PLAYER, position or None, team or None)

    async def draft(self, league_id: str) -> DraftCard | None:
        """The league's draft graded against its season (read with the report card, so
        both share one season read). ``None``: no finished draft to grade."""
        await self.report(league_id)
        return self._drafts.get(league_id)

    async def _draft_of(self, league_id: str) -> tuple[Any, Any]:
        """The league's first finished draft and its picks; ``(None, None)`` without."""
        try:
            drafts = await self._client.get_raw(f"/league/{league_id}/drafts")
            done = (
                [
                    d
                    for d in drafts
                    if isinstance(d, dict) and d.get("status") == "complete" and d.get("draft_id")
                ]
                if isinstance(drafts, list)
                else []
            )
            if not done:
                return None, None
            draft_id = str(done[0]["draft_id"])
            if not re.fullmatch(r"\d{1,25}", draft_id):
                return None, None
            return (
                await self._client.get_raw(f"/draft/{draft_id}"),
                await self._client.get_raw(f"/draft/{draft_id}/picks"),
            )
        except (NotFoundError, UnexpectedPayloadError, PlatformUnavailableError):
            return None, None  # the report card still works without the draft

    def _defenders(self) -> dict[str, Position]:
        """The players the player list gives a position we don't rate, with it: the season's
        projections, where the other positions come from, leave them out."""
        return {
            p: x.position
            for p, x in self._listed().items()
            if x.position is not None and x.position not in VALUED
        }

    async def _grade(
        self,
        data: SeasonData,
        moves: list[Move],
        season: LeagueSeason,
        names: Mapping[str, str],
        teams: Mapping[str, str],
        defenders: Mapping[str, Position],
    ) -> tuple[Report, DraftCard | None]:
        """The season's moves and its draft, graded. One league at a time (the reads are
        not held)."""
        draft = season.draft
        async with self._lock:
            report = await asyncio.to_thread(grade_season, data, moves)
            if draft is None:
                return report, None
            graded = await asyncio.to_thread(
                grade_draft,
                data,
                picks_of(draft),
                names,
                auction=draft.type == "auction",
                out=_knocked_out(season),
                others=defenders,
            )
        if graded is None:
            return report, None
        clubs = {p.player: teams[p.player] for p in graded.picks if p.player in teams}
        dynasty = season.kind is LeagueKindCode.DYNASTY
        only = season.season if dynasty else None
        return report, replace(graded, clubs=clubs, only_season=only)

    async def _coming(
        self, league_id: str, week: int, league: Any, state: Any
    ) -> dict[int, list[tuple[int, int]]]:
        """Who plays whom in the first week not finished, for the recap's next week; nothing
        once the league has played its last week, or when that week can't be read."""
        settings = finite_numbers(league.get("settings"))
        teams = int(settings.get("num_teams", 0)) or int(league.get("total_rosters") or 0)
        if league.get("status") == "complete" or week > MAX_WEEK:
            return {}
        if sleeper_over(settings, week, teams) is not None:
            return {}
        try:
            rows = await self._week(league_id, "matchups", week, league, state)
        except (NotFoundError, UnexpectedPayloadError, PlatformUnavailableError):
            return {}  # the recap leaves its next week out; the rest is still true
        return {week: pairings_as_read(rows)} if isinstance(rows, list) else {}

    async def _read(self, league_id: str) -> Card:
        league = obj(await self._client.get_raw(f"/league/{league_id}"))
        season = str(league.get("season") or "")
        if not _SEASON.fullmatch(season):
            raise UnexpectedPayloadError(f"not a season: {season!r}")
        state = obj(await self._client.get_raw_nfl_state())
        upto = finished_week(league, state, max_week=MAX_WEEK)
        if upto < 1:  # nothing to grade yet: don't read a week that nobody has played
            raise TransactionsNotReadyError("no week has been played yet")
        rosters = await self._client.get_raw(f"/league/{league_id}/rosters")
        if not isinstance(rosters, list):
            raise UnexpectedPayloadError("rosters are not a list")
        weeks = await self._weeks_of(league_id, upto, league, state)
        coming = await self._coming(league_id, upto + 1, league, state)
        draft, picks = await self._draft_of(league_id)
        try:
            league_season = to_league_season(
                league, rosters, weeks, hasher=lambda x: x, draft=draft, picks=picks
            )
        except ValueError as exc:
            raise TransactionsNotReadyError(str(exc)) from exc
        league_season = since_start(league_season)
        team_names = await read_team_names(self._client, league_id, rosters)
        names, positions, teams = await self._named(season)
        try:
            data, moves_in = await asyncio.to_thread(season_input, league_season, positions)
        except ReplayError as exc:
            raise TransactionsNotReadyError(str(exc)) from exc
        if not data.rosters:
            raise TransactionsNotReadyError("no week has been played yet")
        defenders = self._defenders()
        data = with_defenders(data, defenders)
        names = {**self._named_by_the_site(data, moves_in, league_season, names), **names}
        report, graded = await self._grade(data, moves_in, league_season, names, teams, defenders)

        def about(player: str) -> tuple[str | None, str | None]:
            return positions.get(player), teams.get(player)

        bids = obj(league.get("settings")).get("waiver_type") == BIDDING
        transactions = {number: moves for number, (_, moves) in weeks.items()}
        finished = sleeper_moves(transactions, await self._about(season), bids=bids)
        self._seen[league_id] = _Seen(finished, upto, bids, season)

        schedule = sleeper_schedule(league_season)
        extras = extras_of(league_season)
        counted = counted_trades(moves_in, data)
        whatif = await asyncio.to_thread(whatif_of, data, counted, schedule, names)
        regret = await asyncio.to_thread(regret_of, data, names, schedule, None, about)
        stars = await asyncio.to_thread(all_league_of, data, moves_in, names, schedule, None, about)
        story = await asyncio.to_thread(
            story_of,
            data,
            schedule,
            names,
            team_names,
            season=int(season),
            finished_through=upto,
            upcoming=sleeper_pairings(league_season) | coming,
            knockout=sleeper_knockout(league_season),
            long_matchups=sleeper_long_matchups(league_season.settings, league_season.teams),
            by_record=league_season.settings.get("divisions", 0) < 2,
            nfl_teams=teams,
            first_week=first_week(league_season),
        )
        if league_season.best_ball:
            regret = replace(regret, best_ball=True)
        if len(self._drafts) >= MAX_KEPT:
            self._drafts.pop(next(iter(self._drafts)))
        self._drafts[league_id] = graded
        built = await asyncio.to_thread(
            built_of,
            data,
            moves_in,
            [] if league_season.draft is None else picks_of(league_season.draft),
            last_week=schedule.regular_weeks,
            dynasty=league_season.kind is LeagueKindCode.DYNASTY,
            names=names,
            about=about,
            first_week=first_week(league_season),
        )
        card = card_of(
            report,
            names,
            len(data.rosters),
            team_names,
            data=data,
            about=about,
            whatif=whatif,
            luck=luck_of(schedule, _standings(league_season)),
            regret=regret,
            story=story,
            extras=extras,
            season=int(season),
            built=built,
            all_league=stars,
            gap=await _gap(data, moves_in, league_season, schedule.regular_weeks, names, about),
        )
        return replace(
            card,
            trades_closed=trades_closed(league, upto),
            injuries=InjuryBase(
                data, tuple(w for w in data.weeks if w <= schedule.regular_weeks), names
            ),
            paths=await asyncio.to_thread(_sleeper_paths, data, moves_in, league_season),
            whatif_extras=beside_players(counted, extras.money),
            owners=rosters_by_owner(rosters),
            long_matchups=sleeper_long_matchups(league_season.settings, league_season.teams),
        )

    async def _weeks_of(
        self, league_id: str, upto: int, league: Any, state: Any
    ) -> dict[int, tuple[Any, Any]]:
        """Each finished week's matchups and transactions."""
        weeks: dict[int, tuple[Any, Any]] = {}
        got = await in_week_order(
            self._client,
            (
                self._week(league_id, kind, number, league, state)
                for number in range(1, upto + 1)
                for kind in ("matchups", "transactions")
            ),
        )
        for number, matchups, moves in zip(range(1, upto + 1), got[::2], got[1::2], strict=True):
            if not isinstance(matchups, list) or not isinstance(moves, list):
                raise UnexpectedPayloadError("a week is not a list")
            weeks[number] = (with_set_scores(matchups), moves)
        return weeks

    async def _week(self, league_id: str, kind: str, number: int, league: Any, state: Any) -> Any:
        return await read_week(
            self._client, league_id, kind, number,
            league=league, state=state, monotonic=self._monotonic,
        )  # fmt: skip

    def _named_by_the_site(
        self,
        data: SeasonData,
        moves: Iterable[Move],
        season: LeagueSeason,
        names: Mapping[str, str],
    ) -> dict[str, str]:
        """The site's names for the season's players who have none in ``names``."""
        seen = {p for teams in data.rosters.values() for held in teams.values() for p in held}
        seen |= {p for m in moves for s in m.sides for p in (*s.gets, *s.gives)}
        if season.draft is not None:
            seen |= {pick.player for pick in picks_of(season.draft)}
        return {p: name for p in seen - names.keys() if (name := self._name_of(p))}

    async def _named(
        self, season: str
    ) -> tuple[Mapping[str, str], Mapping[str, Position], Mapping[str, str]]:
        """:meth:`_players`, with the player list's names and teams for those the season's
        projections leave out."""
        names, positions, teams = await self._players(season)
        listed = self._listed()
        names = {**{p: x.name for p, x in listed.items() if x.name}, **names}
        teams = {**{p: x.team for p, x in listed.items() if x.team}, **teams}
        return names, positions, teams

    async def _players(
        self, season: str
    ) -> tuple[Mapping[str, str], Mapping[str, Position], Mapping[str, str]]:
        if self._names is None or self._names_season != season:
            rows = await self._client.get_season_projections(season)
            names: dict[str, str] = {}
            positions: dict[str, Position] = {}
            teams: dict[str, str] = {}
            for row in rows:
                player = row.player
                if player is None:
                    continue
                full = " ".join(p for p in (player.first_name, player.last_name) if p)
                names[row.player_id] = full or row.player_id
                position = position_of(row)
                if position is not None:
                    positions[row.player_id] = position
                if player.team:
                    teams[row.player_id] = player.team
            self._names, self._names_season = (names, positions, teams), season
        return self._names
