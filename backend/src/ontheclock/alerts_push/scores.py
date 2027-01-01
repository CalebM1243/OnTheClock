"""Phone alerts for touchdowns (issue #2276, docs/ALERTS.md): a check of its own, every
minute while games are on. The week's stats are read once for everybody; each league's two
lineups are read once after each kickoff.

Off until switched on. Kept per account, sealed: each tracked starter's touchdowns as last
told, when the last messages went out, and what waits to be joined into one. What is kept is
saved before a message goes, so a restart can't send it twice.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from ontheclock.alerts_push.score_plays import (
    Play,
    Scorer,
    Side,
    Starter,
    Stats,
    Told,
    line,
    paired,
    sides_of,
    step,
    tens_of,
    title,
    touchdowns,
)
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.live import OVER
from ontheclock.waivers.matchup import Slate, WeekLines

if TYPE_CHECKING:
    from ontheclock.alerts_push.loop import Read

log = logging.getLogger(__name__)

EVERY_SECONDS = 60.0
RUN_SECONDS = 50.0
"""A run that takes longer is given up; the next one starts from what was kept."""
READS_AT_ONCE = 4
AFTER_GAME = timedelta(minutes=30)
"""Stats go on settling a while after a game is over."""
STALE_STATS = timedelta(minutes=3)
MOST, WITHIN = 4, timedelta(minutes=10)
"""At most this many messages in this long; more are joined into one."""
HELD_FOR = timedelta(hours=1)
LIVES = timedelta(hours=3)
MAX_LINES = 8


@dataclass(frozen=True)
class EspnView:
    """What an ESPN league's read needs for Sleeper's stats to be its own."""

    ids: Mapping[str, str]
    """Sleeper's id by ESPN's."""
    score: Scorer | None
    totals: Callable[[LineupWeek, Mapping[str, Stats], datetime], Mapping[str, float] | None]
    """Each player's points now, by ESPN's id; ``None`` when they can't be counted."""


@dataclass(frozen=True)
class ScoreHooks:
    slate: Callable[[], Awaitable[Slate | None]]
    lines: Callable[[int, int], Awaitable[WeekLines | None]]
    read: Callable[[int, League, Slate], Awaitable[Read | None]]
    stats: Callable[[int, int], Awaitable[tuple[Mapping[str, Stats], datetime | None]]]
    """The week's totals by Sleeper's id, and when they were read."""
    espn: Callable[[int, League, LineupWeek], Awaitable[EspnView | None]]
    names: Callable[[int], Awaitable[dict[tuple[str, str], str] | None]]
    send: Callable[[int, dict[str, object], datetime], Awaitable[bool]]
    link: Callable[[list[League], str], str]
    active: Callable[[int], bool]


@dataclass(frozen=True)
class _Read:
    side: Side | None
    week: LineupWeek
    espn: EspnView | None


class ScoreAlerts:
    def __init__(self, store: PushStore, hooks: ScoreHooks, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._hooks = hooks
        self._clock = clock
        self._reads: dict[tuple[int, str, str], tuple[datetime, _Read]] = {}
        """By account and league: the latest kickoff it was read after, and the read."""
        self._last: Mapping[str, Stats] = {}
        """The last totals seen of each player, for what a play added. Empty until the
        first read of a week, and after a restart."""
        self._week = 0

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            started = loop.time()
            try:
                async with asyncio.timeout(RUN_SECONDS):
                    await self.tick(self._clock())
            except TimeoutError:
                log.warning("phone alerts: a touchdown check ran out of time")
            except Exception:  # must not end the loop for the season
                log.exception("phone alerts: a touchdown check failed")
            await asyncio.sleep(max(1.0, EVERY_SECONDS - (loop.time() - started)))

    async def _played(self, now: datetime) -> tuple[Slate, datetime] | None:
        """The week with a game on, and its latest kickoff so far; ``None`` with none on."""
        slate = await self._hooks.slate()
        if slate is None:
            return None
        week, kickoffs = slate.week, dict(slate.kickoffs)
        if not kickoffs or min(kickoffs.values()) > now:
            # The schedule's week moves on once the last game has begun.
            week -= 1
            games = None if week < 1 else await self._hooks.lines(slate.season, week)
            if games is None:
                return None
            kickoffs = {team: game.kickoff for team, game in games.games.items()}
        begun = [k for k in kickoffs.values() if k <= now]
        if not any(now <= k + OVER + AFTER_GAME for k in begun):
            return None
        return Slate(slate.season, week, kickoffs), max(begun)

    async def _listening(self) -> list[tuple[int, list[League]]]:
        found = []
        for account in await asyncio.to_thread(self._store.listening):
            try:
                if not self._hooks.active(account):
                    continue
                leagues = await asyncio.to_thread(self._store.leagues, account)
            except Exception:
                log.exception("phone alerts: an account couldn't be read")
                continue
            if wanted := [x for x in leagues if x.wants_scores]:
                found.append((account, wanted))
        return found

    async def tick(self, now: datetime) -> None:
        played = await self._played(now)
        if played is None:
            self._reads, self._last = {}, {}
            return
        slate, kickoff = played
        accounts = await self._listening()
        if not accounts:
            return
        stamp = slate.season * 100 + slate.week
        if stamp != self._week:
            self._reads, self._last, self._week = {}, {}, stamp
        await self._read_lineups(accounts, slate, kickoff)
        rows, read_at = await self._hooks.stats(slate.season, slate.week)
        if not rows or read_at is None or now - read_at > STALE_STATS:
            return
        for account, leagues in accounts:
            try:
                await self._check(account, leagues, rows, stamp, now)
            except Exception:
                log.exception("phone alerts: an account's touchdown check failed")
        self._last = {**self._last, **rows}

    async def _read_lineups(
        self, accounts: list[tuple[int, list[League]]], slate: Slate, kickoff: datetime
    ) -> None:
        slot = asyncio.Semaphore(READS_AT_ONCE)

        async def one(account: int, league: League) -> None:
            key = (account, league.platform, league.league_id)
            held = self._reads.get(key)
            if held is not None and held[0] >= kickoff:
                return
            async with slot:
                try:
                    read = await self._read_one(account, league, slate)
                except Exception:
                    log.exception("phone alerts: a lineup wasn't read for touchdowns")
                    return
            if read is not None:
                self._reads[key] = (kickoff, read)

        await asyncio.gather(*(one(a, x) for a, leagues in accounts for x in leagues))

    async def _read_one(self, account: int, league: League, slate: Slate) -> _Read | None:
        read = await self._hooks.read(account, league, slate)
        week = None if read is None else read.week
        if week is None or (week.season, week.week) != (slate.season, slate.week):
            return None
        key = (league.platform, league.league_id)
        if league.platform == "espn":
            view = await self._hooks.espn(account, league, week)
            if view is None:
                return None
            return _Read(sides_of(week, key, view.ids, view.score), week, view)
        scoring = week.scoring
        score: Scorer | None = None
        if scoring:

            def score(_: str, stats: Stats) -> float:
                return sum(scoring.get(k, 0.0) * v for k, v in stats.items())

        return _Read(sides_of(week, key, None, score), week, None)

    async def _check(
        self,
        account: int,
        leagues: list[League],
        rows: Mapping[str, Stats],
        stamp: int,
        now: datetime,
    ) -> None:
        setting = await asyncio.to_thread(self._store.setting, account)
        reads = [
            found[1]
            for x in leagues
            if (found := self._reads.get((account, x.platform, x.league_id))) is not None
        ]
        sides = [r for r in reads if r.side is not None]
        kept = await asyncio.to_thread(self._store.score_memory, account)
        memory: dict[str, Any] = kept if isinstance(kept, dict) else {}
        same = memory.get("week") == stamp
        told: dict[str, Any] = dict(memory.get("told", {})) if same else {}
        sent = [t for t in memory.get("sent", []) if now.timestamp() - t < WITHIN.total_seconds()]
        held = [
            x
            for x in memory.get("held", [])
            if now.timestamp() - x["at"] < HELD_FOR.total_seconds()
        ]
        plays, seen = self._plays(sides, rows, told, now, theirs=setting.score_theirs,
                                  tens=setting.score_tens)  # fmt: skip
        by_key = {(x.platform, x.league_id): x for x in leagues}
        if plays:
            names = await self._hooks.names(account) or {}
            held += [self._item(play, sides, rows, names, now) for play in plays]
        going: list[dict[str, Any]] = []
        if held and len(sent) < MOST:
            going = held if len(sent) + len(held) <= MOST else [_joined(held)]
            held = []
        new = {
            "week": stamp,
            "told": seen,
            "sent": [*sent, *(now.timestamp() for _ in going)],
            "held": held,
        }
        if new != kept:
            await asyncio.to_thread(self._store.keep_score_memory, account, new)
        for i, item in enumerate(going):
            concerned = [by_key[key] for x in item["leagues"] if (key := (x[0], x[1])) in by_key]
            message: dict[str, object] = {
                "title": item["title"],
                "body": "\n".join(item["lines"][:MAX_LINES]),
                "url": self._hooks.link(concerned or leagues, "week"),
                "tag": f"touchdown-{int(now.timestamp())}-{i}",
            }
            await self._hooks.send(account, message, now + LIVES)

    def _plays(
        self,
        reads: list[_Read],
        rows: Mapping[str, Stats],
        told: Mapping[str, Any],
        now: datetime,
        *,
        theirs: bool,
        tens: bool,
    ) -> tuple[list[Play], dict[str, list[float]]]:
        """What is new, and what to keep of every starter followed. A starter with no
        stats yet in this read keeps what he had."""
        followed: dict[str, Starter] = {}
        most: dict[str, float] = {}
        for read in reads:
            side = read.side
            for who in side.starters if side is not None else ():
                if not who.mine and not theirs:
                    continue
                followed.setdefault(who.sleeper_id, who)
                if side is not None and side.score is not None and who.mine:
                    points = side.score(who.sleeper_id, rows.get(who.sleeper_id, {}))
                    most[who.sleeper_id] = max(points, most.get(who.sleeper_id, 0.0))
        plays: list[Play] = []
        seen: dict[str, list[float]] = {}
        for pid, who in followed.items():
            old = Told.of(told.get(pid))
            stats = rows.get(pid)
            if stats is None and old is not None:
                seen[pid] = old.kept()
                continue
            count = touchdowns(stats or {}, defense=who.defense)
            mark = tens_of(most.get(pid, 0.0))
            if old is not None and who.defense and pid not in self._last:
                # At kickoff a defense has points for having allowed none yet: not news.
                old = replace(old, tens=max(old.tens, mark))
            new, scored, passed = step(old, count, mark, now.timestamp())
            seen[pid] = new.kept()
            if scored:
                plays.append(Play(True, [who]))
            elif passed and tens and who.mine:
                plays.append(Play(False, [who], mark))
        passed_to = {p for p, s in rows.items() if self._added(p, s, "pass_td")}
        caught = {p for p, s in rows.items() if self._added(p, s, "rec_td")}
        return paired(plays, passed_to, caught), seen

    def _before(self, player_id: str) -> Stats | None:
        """His totals of the run before: none yet for a player who had no row in it, whose
        first catch may be a touchdown. ``None`` when nobody's are known."""
        return self._last.get(player_id, {}) if self._last else None

    def _added(self, player_id: str, stats: Stats, key: str) -> bool:
        before = self._before(player_id)
        return before is not None and stats.get(key, 0.0) > before.get(key, 0.0)

    def _item(
        self,
        play: Play,
        reads: list[_Read],
        rows: Mapping[str, Stats],
        names: Mapping[tuple[str, str], str],
        now: datetime,
    ) -> dict[str, Any]:
        """One message's title, a line for each league the play is in, and those leagues."""
        ids = {x.sleeper_id for x in play.who}
        lines, concerned = [], []
        for read in reads:
            side = read.side
            if side is None or not any(x.sleeper_id in ids for x in side.starters):
                continue
            if not play.touchdown and not any(
                x.sleeper_id in ids and x.mine for x in side.starters
            ):
                continue
            text = line(side, play, self._gained(side, rows), self._totals(read, rows, now))
            name = names.get(side.key)
            lines.append(text if name is None else f"{name}: {text}")
            concerned.append(list(side.key))
        return {
            "title": title(play, len(concerned)),
            "lines": lines,
            "leagues": concerned,
            "at": now.timestamp(),
        }

    def _gained(self, side: Side, rows: Mapping[str, Stats]) -> Callable[[Starter], float | None]:
        def gained(who: Starter) -> float | None:
            before = self._before(who.sleeper_id)
            if side.score is None or before is None:
                return None
            after = side.score(who.sleeper_id, rows.get(who.sleeper_id, {}))
            return after - side.score(who.sleeper_id, before)

        return gained

    def _totals(
        self, read: _Read, rows: Mapping[str, Stats], now: datetime
    ) -> tuple[float, float] | None:
        """Both teams' points now, or ``None`` when they can't be told."""
        side, week = read.side, read.week
        if side is None or not side.opponent or week.opponent is None:
            return None
        if read.espn is not None:
            points = read.espn.totals(week, rows, now)
            if points is None:
                return None
            teams = (week.mine, week.opponent)
            mine, theirs = (sum(points.get(p, 0.0) for p in t.starters or ()) for t in teams)
            return round(mine, 2), round(theirs, 2)
        score = side.score
        if score is None:
            return None
        totals = [
            sum(score(p, rows.get(p, {})) for p in t.starters or ())
            for t in (week.mine, week.opponent)
        ]
        return round(totals[0], 2), round(totals[1], 2)


def _joined(held: list[dict[str, Any]]) -> dict[str, Any]:
    """Several messages as one: each title with its first league's line."""
    leagues = {tuple(x) for item in held for x in item["leagues"]}
    return {
        "title": f"{len(held)} scores for your matchups",
        "lines": [f"{x['title']}. {x['lines'][0] if x['lines'] else ''}".strip() for x in held],
        "leagues": [list(x) for x in sorted(leagues)],
        "at": held[-1]["at"],
    }
