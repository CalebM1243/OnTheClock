"""The report card for a live Sleeper league: read the league's season to date, then
grade it (:mod:`ontheclock.transactions.grade`)."""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.seasons import last_week, obj, to_league_season
from ontheclock.adapters.sleeper.team_names import read_team_names
from ontheclock.adapters.sleeper.weeks import read_week
from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import normalize_position
from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.luck.compute import Standing, luck_of
from ontheclock.story.facts import story_of
from ontheclock.transactions.draft import DraftCard, grade_draft, picks_of
from ontheclock.transactions.grade import grade_season
from ontheclock.transactions.regret import regret_of
from ontheclock.transactions.report import Card, card_of
from ontheclock.transactions.season import season_input, sleeper_pairings, sleeper_schedule
from ontheclock.transactions.whatif import whatif_of
from ontheclock.waivers.replay import ReplayError


def sleeper_photo(player: str) -> str:
    """Sleeper's headshot for a player ("" for a defense, whose id is a team code)."""
    return (
        f"https://sleepercdn.com/content/nfl/players/thumb/{player}.jpg"
        if player.isdecimal()
        else ""
    )


MAX_WEEK = 18
KEEP_SECONDS = 600.0
"""A graded league is kept this long (a read is about 35 Sleeper calls)."""
MAX_KEPT = 50
_SEASON = re.compile(r"\d{4}")


def finished_through(season: str, upto: int, state: Mapping[str, Any]) -> int:
    """The last week of the league's season that is over. In the regular NFL season the
    week Sleeper names is still being played, so the one before it is the last finished;
    for a past season (or after the regular season) every week read is."""
    week = state.get("week")
    live = str(state.get("season")) == season and state.get("season_type") == "regular"
    if live and isinstance(week, int):
        return max(0, min(upto, week - 1))
    return upto


class TransactionsNotReadyError(ValueError):
    """The league has no played week yet, or can't be graded."""


@dataclass(frozen=True)
class _Kept:
    card: Card
    at: float


def _standings(season: LeagueSeason) -> dict[int, Standing]:
    return {
        r.roster_id: Standing(r.wins, r.losses, r.ties or 0, r.points_for, r.points_against)
        for r in season.rosters
        if r.wins is not None and r.losses is not None
    }


class TransactionService:
    def __init__(
        self, client: SleeperClient, *, monotonic: Callable[[], float] = time.monotonic
    ) -> None:
        self._client = client
        self._monotonic = monotonic
        self._kept: dict[str, _Kept] = {}
        self._lock = asyncio.Lock()
        self._reading: dict[str, asyncio.Future[Card]] = {}
        self._names: tuple[Mapping[str, str], Mapping[str, Position]] | None = None
        self._names_season = ""
        self._drafts: dict[str, DraftCard | None] = {}

    async def report(self, league_id: str) -> Card:
        kept = self._kept.get(league_id)
        if kept is not None and self._monotonic() - kept.at < KEEP_SECONDS:
            return kept.card
        running = self._reading.get(league_id)
        if running is not None:  # someone is reading this league: share the answer
            return await asyncio.shield(running)
        future: asyncio.Future[Card] = asyncio.get_running_loop().create_future()
        self._reading[league_id] = future
        try:
            card = await self._read(league_id)
        except Exception as exc:
            future.set_exception(exc)
            future.exception()  # seen: nobody else may be waiting
            raise
        except BaseException:
            future.cancel()  # the reader was cancelled: waiters must not hang
            raise
        finally:
            del self._reading[league_id]
        future.set_result(card)
        if len(self._kept) >= MAX_KEPT:
            self._kept.pop(next(iter(self._kept)))
        self._kept[league_id] = _Kept(card, self._monotonic())
        return card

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

    async def _read(self, league_id: str) -> Card:
        league = obj(await self._client.get_raw(f"/league/{league_id}"))
        season = str(league.get("season") or "")
        if not _SEASON.fullmatch(season):
            raise UnexpectedPayloadError(f"not a season: {season!r}")
        state = obj(await self._client.get_raw_nfl_state())
        week = state.get("week")
        upto = last_week(league, max_week=MAX_WEEK)
        if str(state.get("season")) == season and isinstance(week, int):
            upto = min(upto, week) if state.get("season_type") == "regular" else upto
        rosters = await self._client.get_raw(f"/league/{league_id}/rosters")
        if not isinstance(rosters, list):
            raise UnexpectedPayloadError("rosters are not a list")
        weeks: dict[int, tuple[Any, Any]] = {}
        for number in range(1, upto + 1):
            matchups = await self._week(league_id, "matchups", number, league, state)
            moves = await self._week(league_id, "transactions", number, league, state)
            if not isinstance(matchups, list) or not isinstance(moves, list):
                raise UnexpectedPayloadError("a week is not a list")
            weeks[number] = (matchups, moves)
        draft, picks = await self._draft_of(league_id)
        try:
            league_season = to_league_season(
                league, rosters, weeks, hasher=lambda x: x, draft=draft, picks=picks
            )
        except ValueError as exc:
            raise TransactionsNotReadyError(str(exc)) from exc
        team_names = await read_team_names(self._client, league_id, rosters)
        names, positions = await self._players(season)
        try:
            data, moves_in = await asyncio.to_thread(season_input, league_season, positions)
        except ReplayError as exc:
            raise TransactionsNotReadyError(str(exc)) from exc
        if not data.rosters:
            raise TransactionsNotReadyError("no week has been played yet")
        draft = league_season.draft
        graded = None
        async with self._lock:  # one league graded at a time (the reads are not held)
            report = await asyncio.to_thread(grade_season, data, moves_in)
            if draft is not None:
                graded = await asyncio.to_thread(
                    grade_draft, data, picks_of(draft), names, auction=draft.type == "auction"
                )
        schedule = sleeper_schedule(league_season)
        whatif = await asyncio.to_thread(whatif_of, data, moves_in, schedule, names)
        regret = await asyncio.to_thread(regret_of, data, names, schedule)
        story = await asyncio.to_thread(
            story_of,
            data,
            schedule,
            names,
            team_names,
            season=int(season),
            finished_through=finished_through(season, upto, state),
            upcoming=sleeper_pairings(league_season),
        )
        if len(self._drafts) >= MAX_KEPT:
            self._drafts.pop(next(iter(self._drafts)))
        self._drafts[league_id] = graded
        return card_of(
            report,
            names,
            len(data.rosters),
            team_names,
            data=data,
            photo=sleeper_photo,
            whatif=whatif,
            luck=luck_of(schedule, _standings(league_season)),
            regret=regret,
            story=story,
        )

    async def _week(self, league_id: str, kind: str, number: int, league: Any, state: Any) -> Any:
        return await read_week(
            self._client, league_id, kind, number,
            league=league, state=state, monotonic=self._monotonic,
        )  # fmt: skip

    async def _players(self, season: str) -> tuple[Mapping[str, str], Mapping[str, Position]]:
        if self._names is None or self._names_season != season:
            rows = await self._client.get_season_projections(season)
            names: dict[str, str] = {}
            positions: dict[str, Position] = {}
            for row in rows:
                player = row.player
                if player is None:
                    continue
                full = " ".join(p for p in (player.first_name, player.last_name) if p)
                names[row.player_id] = full or row.player_id
                position = normalize_position(player.position)
                if position is not None:
                    positions[row.player_id] = position
            self._names, self._names_season = (names, positions), season
        return self._names
