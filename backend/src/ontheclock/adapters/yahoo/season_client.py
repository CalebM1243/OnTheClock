"""One person's Yahoo leagues behind the interface the season pages read Sleeper with.

:class:`YahooLeagueClient` *is* a :class:`~ontheclock.adapters.sleeper.client.SleeperClient`
to its callers. What it is asked about a league, a user or a draft it answers from Yahoo,
in Sleeper's shape (:mod:`ontheclock.adapters.yahoo.season`); everything that isn't the
league's (projections, the NFL's week, schedules, who is added most) goes on to the
server's own Sleeper client.

Yahoo's answers are kept in memory for the times below and never written down. One client
belongs to one account and is dropped, with all it kept, when the account disconnects
Yahoo, is deleted, or hasn't been seen for a while (:mod:`ontheclock.yahoo_accounts`).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any
from weakref import WeakSet, WeakValueDictionary

from ontheclock.adapters.errors import (
    AdapterError,
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.shared import wants_fresh
from ontheclock.adapters.yahoo import playoffs, season
from ontheclock.adapters.yahoo.answers import as_dict, as_dicts, flag, text, whole
from ontheclock.adapters.yahoo.players import KEY_PREFIX, CatalogPlayer, position_of
from ontheclock.adapters.yahoo.players import YahooPlayerResolver as Resolver
from ontheclock.adapters.yahoo.season_api import (
    ATTEMPTS,
    Token,
    YahooApi,
    YahooError,
    YahooNotFoundError,
    YahooPayloadError,
)
from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import normalize_team

LIVE_SECONDS = 20.0
"""Rosters and the running week: as long as a Sleeper league's are kept."""
SETTINGS_SECONDS = 120.0
PAST_SECONDS = 900.0
"""Weeks that are over, moves and the draft."""
MOVES_WAIT_SECONDS = 1.5
"""How long the tags wait for the season's moves: half of what the Waivers page gives them
(``api/yahoo_addable.py``), so there is time left to ask about the players we know."""
FRESH_SECONDS = 3.0
"""A Refresh takes nothing older than this (its own reads share what each other read)."""
MAX_KEPT = 120
"""Answers kept per account; a league's whole season is about 40."""
MAX_PERSON_BYTES = 6_000_000
"""What one account's answers may come to, as JSON. In memory they are about four times
as large."""
MAX_ALL_BYTES = 25_000_000
"""The same for everybody's together."""
PLAYER_FIELDS = frozenset(
    {
        "player_key", "player_id", "name", "display_position", "editorial_team_abbr",
        "selected_position", "player_points", "transaction_data", "ownership",
    }
)  # fmt: skip
"""What is kept of a player: only what the pages read (:mod:`~.season` and this module)."""
PLAYERS_AT_ONCE = 25
"""Players Yahoo sends per page."""
MAX_LEAGUES = 50

Index = Callable[[], Awaitable[SleeperIndex | None]]

_LEAGUE = re.compile(r"/league/(\d{10,13})(/.*)?")
_WEEK = re.compile(r"/(matchups|transactions)/(\d{1,2})")
_DRAFT = re.compile(r"/draft/(\d{10,13})(/picks)?")
_USER = re.compile(r"/user/[^/?#]+")


class Tape:
    """Yahoo's answers held for work to be done again (:func:`replaying`). What tapes hold
    counts in the :class:`Shelf`'s one limit."""

    def __init__(self) -> None:
        self.answers: dict[str, dict[str, Any]] = {}
        self.size = 0
        """Of the answers, in bytes as JSON."""


_TAPE: ContextVar[Tape | None] = ContextVar("yahoo_tape", default=None)


@contextmanager
def replaying(tape: Tape) -> Iterator[None]:
    """Answer Yahoo reads from ``tape``, and write onto it what it doesn't have yet: work
    done again later then costs no further call, while everything that isn't Yahoo's
    (Sleeper's numbers and injury news) is read as it is then."""
    token = _TAPE.set(tape)
    try:
        yield
    finally:
        _TAPE.reset(token)


@dataclass(frozen=True)
class _Answer:
    found: dict[str, Any]
    at: float
    until: float
    size: int
    """In bytes, as JSON."""


class Shelf:
    """Everybody's answers, on tapes too, which together may only take so much room."""

    def __init__(self, room: int = MAX_ALL_BYTES) -> None:
        self._room = room
        self._people: WeakSet[Kept] = WeakSet()
        self._tapes: WeakSet[Tape] = WeakSet()

    def join(self, kept: Kept) -> None:
        self._people.add(kept)

    def hold(self, tape: Tape, path: str, found: dict[str, Any]) -> None:
        """Put an answer on ``tape``. Ordinary answers make way for it; when the tapes
        alone would take more than there is, this one holds nothing, so its league is
        asked for again next time."""
        self._tapes.add(tape)
        tape.answers[path] = found
        tape.size += len(json.dumps(found, separators=(",", ":")))
        if self._on_tapes() > self._room:
            tape.answers.clear()
            tape.size = 0
        self.make_room()

    def _on_tapes(self) -> int:
        return sum(tape.size for tape in list(self._tapes))

    def tidy(self) -> None:
        """Drop every answer that is past its time."""
        for kept in list(self._people):
            kept.drop_old()

    def make_room(self) -> None:
        """While there is too much in all, whoever holds the most loses their oldest."""
        people = list(self._people)
        room = self._room - self._on_tapes()
        if sum(kept.size for kept in people) <= room:
            return
        self.tidy()
        while people and sum(kept.size for kept in people) > room:
            max(people, key=lambda kept: kept.size).drop_oldest()


class _Reading(asyncio.Lock):
    """One path being read: whoever else wants it waits here, and is told how it went."""

    def __init__(self) -> None:
        super().__init__()
        self.failures = 0
        self.error: YahooError | None = None


class Kept:
    """Yahoo's answers to one account's reads, and the players seen in them."""

    def __init__(
        self,
        api: YahooApi,
        token: Token,
        index: Index,
        hasher: season.Hasher,
        *,
        shelf: Shelf | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._api = api
        self._token = token
        self._index = index
        self.hasher = hasher
        self._monotonic = monotonic
        self._answers: OrderedDict[str, _Answer] = OrderedDict()
        self.size = 0
        """Of all the answers, in bytes as JSON."""
        self._shelf = shelf or Shelf()
        self._shelf.join(self)
        self._reading: WeakValueDictionary[str, _Reading] = WeakValueDictionary()
        self._catalog: dict[int, CatalogPlayer] = {}
        self._matched_with: SleeperIndex | None = None
        self._resolver = Resolver(None, self._catalog)

    async def read(self, path: str, seconds: float, attempts: int = ATTEMPTS) -> dict[str, Any]:
        """Yahoo's answer to ``path``; people asking for the same one share a call, and
        its failure: a page that asks for the settings in two places must not wait for
        them all over again when it has already been refused."""
        tape = _TAPE.get()
        if tape is None:
            return await self._read(path, seconds, attempts)
        found = tape.answers.get(path)
        if found is None:
            found = await self._read(path, seconds, attempts)
            self._shelf.hold(tape, path, found)
        return found

    async def _read(self, path: str, seconds: float, attempts: int) -> dict[str, Any]:
        lock = self._reading.get(path)
        if lock is None:
            lock = self._reading[path] = _Reading()
        limit = min(seconds, FRESH_SECONDS) if wants_fresh() else seconds
        failures = lock.failures
        async with lock:
            kept = self._answers.get(path)
            if kept is not None and self._monotonic() - kept.at < limit:
                return kept.found
            if lock.failures != failures and lock.error is not None:
                raise type(lock.error)(*lock.error.args)
            try:
                found = await self._api.get(path, self._token, attempts)
            except YahooError as exc:
                lock.failures += 1
                lock.error = type(exc)(*exc.args)  # not exc: it holds on to this lock
                raise
            _cut_down(found, self.hasher)
            self._keep(path, found, seconds)
            return found

    def _keep(self, path: str, found: dict[str, Any], seconds: float) -> None:
        now = self._monotonic()
        self._drop(path)
        self.drop_old()
        size = len(json.dumps(found, separators=(",", ":")))
        self._answers[path] = _Answer(found, now, now + seconds, size)
        self.size += size
        while len(self._answers) > MAX_KEPT or self.size > MAX_PERSON_BYTES:
            self.drop_oldest()
        self._shelf.make_room()

    def _drop(self, path: str) -> None:
        gone = self._answers.pop(path, None)
        if gone is not None:
            self.size -= gone.size

    def drop_oldest(self) -> None:
        if self._answers:
            self._drop(next(iter(self._answers)))

    def drop_old(self) -> None:
        """Drop the answers that are past their time."""
        now = self._monotonic()
        for path in [path for path, answer in self._answers.items() if answer.until <= now]:
            self._drop(path)

    def name_of(self, player_id: str) -> str | None:
        """Yahoo's name for a player who has kept his Yahoo id, else Sleeper's."""
        if not player_id.startswith(KEY_PREFIX):
            index = self._matched_with
            listed_here = None if index is None else index.players.get(player_id)
            return None if listed_here is None else listed_here.name or None
        number = player_id.removeprefix(KEY_PREFIX)
        listed = self._catalog.get(int(number)) if number.isdecimal() else None
        return listed.name or None if listed is not None else None

    async def names(self) -> Names:
        index = await self._index()
        if index is None:
            # Without it every rostered player would look like nobody's.
            raise PlatformUnavailableError("the player list can't be read")
        if index is not self._matched_with:
            self._resolver.use(index)
            self._matched_with = index
        return Names(index, self._catalog, self._resolver)


class Names:
    """Yahoo's players as the ids the pages know them by."""

    def __init__(
        self, index: SleeperIndex, catalog: dict[int, CatalogPlayer], resolver: Resolver
    ) -> None:
        self._index = index
        self._catalog = catalog
        self._resolver = resolver

    def __call__(self, player: Mapping[str, Any]) -> str:
        number = _player_number(player)
        if number is None:
            raise YahooPayloadError("a Yahoo player has no number")
        if number not in self._catalog and (made := _described(number, player)) is not None:
            self._catalog[number] = made
            self._resolver.match_again(number)
        key = self._resolver.resolve(number).player_key
        if key.startswith(KEY_PREFIX):
            return self._by_name_alone(number) or key
        return key.removeprefix("sleeper:")

    def _by_name_alone(self, number: int) -> str | None:
        """Someone Yahoo and Sleeper list at different positions (a tight end who throws):
        his name and team, when only one player fits."""
        listed = self._catalog.get(number)
        if listed is None or not listed.name or listed.team is None:
            return None
        found = {
            p.player_id
            for position in Position
            if (p := self._index.by_name(listed.name, position, listed.team)) is not None
            and p.team == listed.team
        }
        return next(iter(found)) if len(found) == 1 else None

    def numbers(self, wanted: Sequence[str]) -> list[int]:
        """Yahoo's numbers of these players, in their order: from the players Yahoo has
        named to us (on a roster, or added or dropped this season), else from Sleeper's
        record of Yahoo ids. A player neither knows is left out."""
        named = {self({"player_id": number}): number for number in list(self._catalog)}
        found = []
        for player in wanted:
            listed = self._index.players.get(player)
            number = named.get(player) or (None if listed is None else listed.yahoo_id)
            if number is not None:
                found.append(number)
        return found

    def knows(self, player: Mapping[str, Any]) -> bool:
        number = _player_number(player)
        return (
            number is None or number in self._catalog or self._index.by_yahoo_id(number) is not None
        )

    def about(self, player: Mapping[str, Any]) -> dict[str, str | None]:
        """What Sleeper sends with a pick: his name, position and team."""
        found = self._index.players.get(self(player))
        if found is not None:
            position, team, name = found.position, found.team, found.name
        else:
            known = self._resolver.resolve(_player_number(player) or 0)
            position, team, name = known.position, known.nfl_team, known.name
        return {
            "last_name": name,
            "position": None if position is None else position.value,
            "team": team,
        }

    def add(self, player: Mapping[str, Any]) -> None:
        self(player)


def _player_number(player: Mapping[str, Any]) -> int | None:
    found = whole(player, "player_id")
    if found is None:
        key = re.search(r"\.p\.(\d{1,9})$", text(player, "player_key") or "")
        found = int(key[1]) if key else None
    return found if found is not None and found > 0 else None


def _described(number: int, player: Mapping[str, Any]) -> CatalogPlayer | None:
    name = text(as_dict(player.get("name")), "full")
    if name is None:
        return None
    return CatalogPlayer(
        number,
        name[:80],
        position_of(text(player, "display_position")),
        normalize_team(text(player, "editorial_team_abbr")),
    )


class YahooLeagueClient(SleeperClient):
    """``points_only``: matchups come with the teams' points and no lineups, for the
    pages that need no more (half the calls)."""

    def __init__(self, sleeper: SleeperClient, kept: Kept, *, points_only: bool = False) -> None:
        # Not super().__init__(): this opens no connection of its own. What the inherited
        # methods read (addresses, limits) is the Sleeper client's.
        self.__dict__.update(sleeper.__dict__)
        self._owns_http = False
        self._sleeper = sleeper
        self._yahoo = kept
        self._points_only = points_only

    def name_of(self, player_id: str) -> str | None:
        return self._yahoo.name_of(player_id)

    async def aclose(self) -> None:
        """Nothing to close: the Sleeper client belongs to the server."""

    # ------------------------------------------------------------------ transport

    async def _get_json(
        self,
        path: str,
        *,
        base_url: str | None = None,
        max_bytes: int | None = None,
        off_loop: bool = False,
        fresh: bool = False,
        fields: frozenset[str] | None = None,
    ) -> Any:
        if base_url is None and path.startswith(("/league/", "/user/", "/draft/")):
            return await self._from_yahoo(path)
        return await self._sleeper._get_json(
            path,
            base_url=base_url,
            max_bytes=max_bytes,
            off_loop=off_loop,
            fresh=fresh,
            fields=fields,
        )

    async def _from_yahoo(self, path: str) -> Any:
        if _USER.fullmatch(path):
            return {"user_id": season.ME, "username": season.ME}
        if (found := _DRAFT.fullmatch(path)) is not None:
            key = _key(found[1])
            return await (self._picks(key, found[1]) if found[2] else self._draft(key, found[1]))
        found = _LEAGUE.fullmatch(path)
        if found is None:
            raise YahooNotFoundError("Yahoo has nothing there")
        key, rest = _key(found[1]), found[2] or ""
        if rest == "":
            return season.league_of(*await self._league_and_teams(key))
        if rest == "/rosters":
            return await self._rosters(key)
        if rest == "/users":
            _, teams = await self._league_and_teams(key)
            return season.users_of(teams, self._yahoo.hasher)
        if rest == "/drafts":
            return await self._drafts(key, found[1])
        if rest == "/winners_bracket":
            return await self._bracket(key)
        week = _WEEK.fullmatch(rest)
        if week is None:
            raise YahooNotFoundError("Yahoo has nothing there")
        number = int(week[2])
        if week[1] == "matchups":
            return await self._matchups(key, number)
        return (await self._transactions(key)).get(number, [])

    # --------------------------------------------------------------------- reads

    async def _league(self, key: str) -> dict[str, Any]:
        answer = await self._yahoo.read(f"/league/{key}/settings", SETTINGS_SECONDS)
        league = as_dict(answer.get("league"))
        if text(league, "game_code") not in (None, "nfl"):
            raise YahooNotFoundError("that is not a football league")
        return league

    async def _league_and_teams(self, key: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        league, answer = await asyncio.gather(
            self._league(key), self._yahoo.read(f"/league/{key}/standings", LIVE_SECONDS)
        )
        standings = as_dict(as_dict(answer.get("league")).get("standings"))
        teams = as_dicts(standings.get("teams"))
        if not teams:
            raise YahooPayloadError("the Yahoo league lists no teams")
        return league, teams

    async def _rosters(self, key: str) -> list[dict[str, Any]]:
        (league, standings), answer, names = await asyncio.gather(
            self._league_and_teams(key),
            self._yahoo.read(f"/league/{key}/teams/roster", LIVE_SECONDS),
            self._yahoo.names(),
        )
        made = season.league_of(league, standings)
        slots, _ = season.slots_of(as_dict(league.get("settings")))
        return season.rosters_of(
            _teams(answer),
            standings,
            slots,
            made["settings"].get("waiver_budget"),
            names,
            self._yahoo.hasher,
        )

    async def _matchups(self, key: str, week: int) -> list[dict[str, Any]]:
        league = await self._league(key)
        if not 1 <= week <= _end_week(league):
            return []
        board = self._board(key, league, week)
        slots, _ = season.slots_of(as_dict(league.get("settings")))
        if self._points_only:
            rows = season.matchups_of(_games(await board), None, slots, _nobody)
            if _a_team_is_off(league, week, rows):
                rows += await self._idle(key, league, week, rows, slots)
            return sorted(rows, key=lambda row: row["roster_id"])
        answer, rosters, names = await asyncio.gather(
            board, self._week_rosters(key, league, week), self._yahoo.names()
        )
        return season.matchups_of(_games(answer), _teams(rosters), slots, names)

    def _board(self, key: str, league: Mapping[str, Any], week: int) -> Awaitable[dict[str, Any]]:
        return self._yahoo.read(f"/league/{key}/scoreboard;week={week}", _seconds(league, week))

    def _week_rosters(
        self, key: str, league: Mapping[str, Any], week: int
    ) -> Awaitable[dict[str, Any]]:
        """Every team's roster that week, with what each player scored."""
        return self._yahoo.read(
            f"/league/{key}/teams/roster;week={week}/players/stats;type=week;week={week}",
            _seconds(league, week),
        )

    async def _idle(
        self,
        key: str,
        league: Mapping[str, Any],
        week: int,
        playing: Sequence[Mapping[str, Any]],
        slots: Sequence[tuple[str, str]],
    ) -> list[dict[str, Any]]:
        """The points of the teams with a week off; none of them when they can't be read
        (the week then counts without them)."""
        try:
            answer = await self._week_rosters(key, league, week)
        except (PlatformUnavailableError, UnexpectedPayloadError, NotFoundError):
            return []
        return season.idle_of(_teams(answer), playing, slots)

    async def _bracket(self, key: str) -> list[dict[str, Any]]:
        """The playoff bracket from the standings' seeds and the playoff weeks' games."""
        (league, teams) = await self._league_and_teams(key)
        settings = as_dict(league.get("settings"))
        start = whole(settings, "playoff_start_week")
        field = whole(settings, "num_playoff_teams") or 0
        if not flag(settings, "uses_playoff") or start is None or not 2 <= field <= len(teams):
            raise YahooNotFoundError("the league has no playoffs")
        current = _end_week(league) if flag(league, "is_finished") else _current_week(league)
        weeks = range(max(start, 1), min(current, _end_week(league)) + 1)
        boards = await asyncio.gather(*(self._board(key, league, week) for week in weeks))
        return playoffs.bracket_of(
            teams,
            {week: _games(board) for week, board in zip(weeks, boards, strict=True)},
            playoffs.Format(
                start,
                field,
                two_week_final=flag(settings, "has_multiweek_championship"),
                reseed=flag(settings, "uses_playoff_reseeding"),
                over_before=current + 1 if flag(league, "is_finished") else current,
            ),
        )

    async def _transactions(self, key: str) -> dict[int, list[dict[str, Any]]]:
        league, answer, names = await asyncio.gather(
            self._league(key),
            self._yahoo.read(f"/league/{key}/transactions", SETTINGS_SECONDS),
            self._yahoo.names(),
        )
        calendar = season.Calendar.of(league)
        if calendar is None:
            raise YahooPayloadError("the Yahoo league doesn't say when it starts")
        items = as_dicts(as_dict(answer.get("league")).get("transactions"))
        return season.transactions_of(items, calendar, names)

    async def _drafts(self, key: str, league_id: str) -> list[dict[str, Any]]:
        league = await self._league(key)
        if (text(league, "draft_status") or "").lower() != "postdraft":
            return []
        return [await self._draft(key, league_id)]

    async def _draft(self, key: str, draft_id: str) -> dict[str, Any]:
        (league, teams), results = await asyncio.gather(
            self._league_and_teams(key), self._results(key)
        )
        rounds = max((whole(r, "round") or 0 for r in results), default=0)
        seats = season.seats_of(results, len(teams))
        return {
            **season.draft_of(league, draft_id, rounds),
            "league_id": draft_id,
            **season.order_of(seats, teams, self._yahoo.hasher),
        }

    async def _picks(self, key: str, draft_id: str) -> list[dict[str, Any]]:
        league, results, names = await asyncio.gather(
            self._league(key), self._results(key), self._yahoo.names()
        )
        # A pick is only a number: ask for the ones no roster has told us about.
        unknown = sorted({text(r, "player_key") or "" for r in results if not names.knows(r)})
        pages = [
            unknown[at : at + PLAYERS_AT_ONCE] for at in range(0, len(unknown), PLAYERS_AT_ONCE)
        ]
        for answer in await asyncio.gather(
            *(
                self._yahoo.read(f"/league/{key}/players;player_keys={','.join(p)}", PAST_SECONDS)
                for p in pages
            )
        ):
            for player in as_dicts(as_dict(answer.get("league")).get("players")):
                names.add(player)
        auction = flag(as_dict(league.get("settings")), "is_auction_draft")
        seats = season.seats_of(results, whole(league, "num_teams") or 0)
        made = season.picks_of(results, names, auction=auction)
        listed = {names(r): names.about(r) for r in results}
        return [
            {
                **pick,
                "draft_id": draft_id,
                "draft_slot": seats.get(pick["roster_id"], 0),
                "metadata": {**listed[pick["player_id"]], **pick.get("metadata", {})},
            }
            for pick in made
        ]

    async def _results(self, key: str) -> list[dict[str, Any]]:
        answer = await self._yahoo.read(f"/league/{key}/draftresults", PAST_SECONDS)
        results = as_dicts(as_dict(answer.get("league")).get("draft_results"))
        return [r for r in results if re.fullmatch(r"\d+\.p\.\d+", text(r, "player_key") or "")]

    async def ownership(self, league_id: str, wanted: Sequence[str]) -> dict[str, str]:
        """Yahoo's word on each of these players (``freeagents``, ``waivers`` or ``team``),
        for the first :data:`PLAYERS_AT_ONCE` it has a number for, in one call that is not
        tried again. A player who comes back as someone else is left out."""
        key, names = _key(league_id), await self._yahoo.names()
        numbers = names.numbers(wanted)
        if len(numbers) < len(wanted):
            # The season's moves name more players. The Waivers page itself reads them only
            # when they change its answer. Without them, ask about those we do know.
            with contextlib.suppress(AdapterError, TimeoutError):
                async with asyncio.timeout(MOVES_WAIT_SECONDS):
                    await self._transactions(key)
                numbers = names.numbers(wanted)
        numbers = sorted(numbers[:PLAYERS_AT_ONCE])
        if not numbers:
            return {}
        game = key.split(".", 1)[0]
        players = ",".join(f"{game}.p.{n}" for n in numbers)
        answer = await self._yahoo.read(
            f"/league/{key}/players;player_keys={players}/ownership", LIVE_SECONDS, attempts=1
        )
        said = {
            names(player): (text(as_dict(player.get("ownership")), "ownership_type") or "").lower()
            for player in as_dicts(as_dict(answer.get("league")).get("players"))
            if _player_number(player) is not None
        }
        return {player: said[player] for player in wanted if said.get(player)}

    # ------------------------------------------------------------- the person's own

    async def my_leagues(self) -> list[dict[str, Any]]:
        """The person's football leagues of the newest season Yahoo lists for them."""
        answer = await self._yahoo.read(
            "/users;use_login=1/games;game_codes=nfl/leagues", SETTINGS_SECONDS
        )
        leagues = [
            league
            for user in as_dicts(answer.get("users"))
            for game in as_dicts(user.get("games"))
            for league in as_dicts(game.get("leagues"))
            if text(league, "game_code") in (None, "nfl")
            and season.league_number(text(league, "league_key")) is not None
        ]
        newest = max((whole(league, "season") or 0 for league in leagues), default=0)
        return [league for league in leagues if (whole(league, "season") or 0) == newest][
            :MAX_LEAGUES
        ]

    async def team_of_a_past_season(
        self, league_id: str, *, auction: bool
    ) -> tuple[str, list[str], list[dict[str, Any]]] | None:
        """The season, the person's players at its end and its draft picks, in three
        calls; ``None``: they had no team in it. The team is found by Yahoo's own mark
        (numbers change from year to year) and picks are matched by the player's number
        (the prefix is the season's)."""
        key = _key(league_id)
        league, answer, results, names = await asyncio.gather(
            self._league(key),
            self._yahoo.read(f"/league/{key}/teams/roster", PAST_SECONDS),
            self._results(key),
            self._yahoo.names(),
        )
        hasher = self._yahoo.hasher
        mine = [team for team in _teams(answer) if season.owner_of(team, hasher) == season.ME]
        if not mine:
            return None
        # The roster first: it names the players, and a pick is only a number.
        held = [names(player) for player in season.players_of(mine[0])]
        picks = season.picks_of(results, names, auction=auction)
        return text(league, "season") or "", held, picks

    async def settings_of(self, league_id: str) -> dict[str, Any]:
        """The league with its settings, as Yahoo sends them (one call)."""
        return await self._league(_key(league_id))

    async def setup_facts(self, league_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """The league and its draft in Sleeper's shape, for the draft prep pages."""
        league, teams = await self._league_and_teams(_key(league_id))
        return (
            {**season.league_of(league, teams), "my_team_name": season.my_team_name(teams)},
            season.draft_ahead_of(league, teams, league_id, self._yahoo.hasher),
        )

    async def unmatched(self, league_id: str) -> list[str]:
        """The names of rostered players none of our numbers are for."""
        key = _key(league_id)
        answer, names = await asyncio.gather(
            self._yahoo.read(f"/league/{key}/teams/roster", LIVE_SECONDS), self._yahoo.names()
        )
        return sorted(
            {
                text(as_dict(player.get("name")), "full") or "A player Yahoo doesn't name"
                for team in _teams(answer)
                for player in season.players_of(team)
                if names(player).startswith(KEY_PREFIX)
            }
        )


def _cut_down(node: Any, hasher: season.Hasher) -> None:
    """Take out of an answer, before it is kept, everything Yahoo says about a league's
    people (nicknames, email addresses, pictures), the league's password, and what no page
    reads of a player (most of the answer). Of a manager what stays is a mark that only
    matches itself, and whether it is the reader."""
    if isinstance(node, list):
        for part in node:
            _cut_down(part, hasher)
    if not isinstance(node, dict):
        return
    node.pop("password", None)
    node.pop("guid", None)
    for name, part in node.items():
        if name == "players":
            node[name] = [_player_kept(player) for player in as_dicts(part)]
            continue
        if name != "managers":
            _cut_down(part, hasher)
            continue
        node[name] = [
            {
                "guid": hasher(guid) if (guid := text(m, "guid")) and guid.strip("-") else None,
                "is_current_login": m.get("is_current_login"),
            }
            for m in as_dicts(part)
        ]


def _player_kept(player: Mapping[str, Any]) -> dict[str, Any]:
    kept = {name: part for name, part in player.items() if name in PLAYER_FIELDS}
    if "name" in kept:
        kept["name"] = {"full": text(as_dict(kept["name"]), "full")}
    if "ownership" in kept:
        kept["ownership"] = {"ownership_type": text(as_dict(kept["ownership"]), "ownership_type")}
    return kept


def _current_week(league: Mapping[str, Any]) -> int:
    return whole(league, "current_week") or 1


def _end_week(league: Mapping[str, Any]) -> int:
    return whole(league, "end_week") or season.LAST_WEEK


def _seconds(league: Mapping[str, Any], week: int) -> float:
    """How long a week's answers are kept: longer once it is over."""
    over = flag(league, "is_finished") or week < _current_week(league)
    return PAST_SECONDS if over else LIVE_SECONDS


def _a_team_is_off(league: Mapping[str, Any], week: int, rows: Sequence[Mapping[str, Any]]) -> bool:
    """Whether a playoff week that has begun is missing a team."""
    settings = as_dict(league.get("settings"))
    start = whole(settings, "playoff_start_week")
    if not flag(settings, "uses_playoff") or start is None or week < start:
        return False
    begun = flag(league, "is_finished") or week <= _current_week(league)
    return begun and len(rows) < (whole(league, "num_teams") or 0)


def _key(league_id: str) -> str:
    key = season.league_key(league_id)
    if key is None:
        raise YahooNotFoundError("that is not a Yahoo league")
    return key


def _teams(answer: Mapping[str, Any]) -> Sequence[dict[str, Any]]:
    return as_dicts(as_dict(answer.get("league")).get("teams"))


def _games(answer: Mapping[str, Any]) -> Sequence[dict[str, Any]]:
    return as_dicts(as_dict(as_dict(answer.get("league")).get("scoreboard")).get("matchups"))


def _nobody(_: Mapping[str, Any]) -> str:
    raise AssertionError("points only: no player is looked at")
