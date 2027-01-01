"""The check that sends a matchup's final score (issue #2120, docs/ALERTS.md): when to look,
what is kept, and the message. When a matchup is over and what to say are
:mod:`~ontheclock.alerts_push.final_score`.

It goes with the "Week recap" switch. Kept per account, sealed: which leagues' week was
said, the scores of a playoff matchup's first week, and what waits for the morning. No
Yahoo league: what is kept here would be Yahoo's words.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from ontheclock.alerts_push.final_score import (
    Ends,
    Score,
    decided,
    due_times,
    first_week_words,
    result,
    tally,
    words,
)
from ontheclock.alerts_push.status_alerts import zone_of
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.lineups.league import LineupWeek
from ontheclock.waivers.matchup import Slate, WeekLines

if TYPE_CHECKING:
    from ontheclock.alerts_push.loop import Read

log = logging.getLogger(__name__)

LOOK_SECONDS = 600.0
QUIET_FROM, QUIET_TO = 23, 8
WAIT_FOR_OTHERS = timedelta(hours=2)
"""A score waits this long for the account's other leagues, to be said in one message."""
TOO_OLD = timedelta(hours=24)
LIVES = timedelta(hours=18)
MAX_LINES = 10


@dataclass(frozen=True)
class FinalHooks:
    """What the alert loop does for this check."""

    read: Callable[[int, League, Slate], Awaitable[Read | None]]
    lines: Callable[[int, int], Awaitable[WeekLines | None]]
    """The games of a season's week."""
    over: Callable[[int, int], Awaitable[set[str]]]
    """The teams whose game the scores feed says is over; empty when it can't tell."""
    names: Callable[[int], Awaitable[dict[tuple[str, str], str] | None]]
    send: Callable[[int, dict[str, object], datetime], Awaitable[bool]]
    link: Callable[[list[League], str], str]


def quiet(now: datetime, zone: str) -> bool:
    return not QUIET_TO <= now.astimezone(zone_of(zone)).hour < QUIET_FROM


def _fresh(read: Read, score: Score) -> bool:
    """Whether the scores were read after the last game it hangs on."""
    at = read.week.scored_at if read.week is not None else None
    return at is None or at >= score.settled


class FinalAlerts:
    def __init__(self, store: PushStore, hooks: FinalHooks, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._hooks = hooks
        self._clock = clock
        self._looked: dict[tuple[int, int], datetime] = {}
        """By account and week, when it was last looked (forgotten by a restart)."""
        self._over: dict[tuple[int, int, str], datetime] = {}
        """By season, week and team, when the feed first said its game was over."""
        self._late: dict[tuple[int, int], datetime] = {}
        """By account and week, until when to go on looking because a league's scores were
        read too early (forgotten by a restart)."""

    async def check(self, account: int, slate: Slate) -> None:
        kept = await asyncio.to_thread(self._store.final_memory, account)
        kept_leagues = await asyncio.to_thread(self._store.leagues, account)
        leagues = [x for x in kept_leagues if x.wants_recap and x.platform != "yahoo"]
        if not leagues:
            if kept is not None:
                await asyncio.to_thread(self._store.keep_final_memory, account, None)
            return
        memory: dict[str, Any] = kept if isinstance(kept, dict) else {}
        memory = {
            "told": dict(memory.get("told", {})),
            "first": dict(memory.get("first", {})),
            "held": list(memory.get("held", [])),
        }
        # A league no longer followed is forgotten, so the memory stays small.
        tags = {self._store.tag_of(x.platform, x.league_id) for x in kept_leagues}
        for name in ("told", "first"):
            memory[name] = {k: v for k, v in memory[name].items() if k in tags}
        waiting = await self._look(account, slate, leagues, memory)
        await self._send(account, leagues, memory, waiting, kept)

    async def _played(self, slate: Slate) -> tuple[int, dict[str, datetime]]:
        """The week being played or just played, with each team's kickoff. The schedule's
        week moves on as soon as the last game has begun."""
        now = self._clock()
        if slate.kickoffs and min(slate.kickoffs.values()) <= now:
            return slate.week, dict(slate.kickoffs)
        week = slate.week - 1
        games = None if week < 1 else await self._hooks.lines(slate.season, week)
        if games is None:
            return week, {}
        return week, {team: game.kickoff for team, game in games.games.items()}

    async def _look(
        self,
        account: int,
        slate: Slate,
        leagues: list[League],
        memory: dict[str, Any],
    ) -> bool:
        """Add to what is held each league's score that has become certain; returns
        whether a league is still playing."""
        now = self._clock()
        week, kickoffs = await self._played(slate)
        late = self._late.get((account, week))
        if not (late is not None and now <= late) and not any(
            start <= now <= end for start, end in due_times(kickoffs.values())
        ):
            return False
        looked = self._looked.get((account, week))
        if looked is not None and (now - looked).total_seconds() < LOOK_SECONDS:
            return True
        self._looked[(account, week)] = now
        stamp = slate.season * 100 + week
        for team in await self._hooks.over(slate.season, week):
            self._over.setdefault((slate.season, week, team), now)
        ends = Ends(
            kickoffs,
            {t: at for (s, w, t), at in self._over.items() if (s, w) == (slate.season, week)},
        )
        played = Slate(slate.season, week, kickoffs)
        held = {(x["platform"], x["league"]) for x in memory["held"]}
        waiting = False
        for league in leagues:
            tag = self._store.tag_of(league.platform, league.league_id)
            if (league.platform, league.league_id) in held or memory["told"].get(tag) == stamp:
                continue
            if league.last_week and league.last_week < stamp:
                continue
            try:
                read = await self._hooks.read(account, league, played)
            except Exception:
                log.exception("phone alerts: a league's final score check failed")
                continue
            if read is None or read.week is None:
                continue
            score = decided(read.week, ends, now)
            if score is None:
                waiting = waiting or read.week.opponent is not None
                continue
            if not _fresh(read, score):
                # Never an old score. An ESPN league read again only in the morning (the
                # computer slept) still gets it.
                self._late[(account, week)] = score.settled + TOO_OLD
                continue
            item = self._item(league, read.week, score, stamp, memory, tag)
            if item is not None:
                memory["held"].append(item)
        return waiting

    def _item(
        self,
        league: League,
        week: LineupWeek,
        score: Score,
        stamp: int,
        memory: dict[str, Any],
        tag: str,
    ) -> dict[str, Any] | None:
        """What to hold for a decided week, or ``None`` when there is nothing to say."""
        got = None
        playoffs = week.playoffs
        round_name = playoffs.round if playoffs is not None and playoffs.state == "in" else None
        if week.long_matchup and score.theirs is not None:
            if week.first_of_two is None:
                return None  # which of the two weeks isn't known
            if week.first_of_two:
                memory["first"][tag] = [stamp, score.mine, score.theirs]
                text = first_week_words(score.mine, score.theirs)
            else:
                first = memory["first"].get(tag)
                if first is None or first[0] != stamp - 1:
                    return None
                total = Score(
                    round(score.mine + first[1], 2),
                    round(score.theirs + first[2], 2),
                    None,
                    score.settled,
                )
                text = words(total, round_name=round_name)
                got = result(total.mine, total.theirs or 0.0)
        else:
            text = words(score, round_name=round_name)
            got = None if score.theirs is None else result(score.mine, score.theirs)
        return {
            "platform": league.platform,
            "league": league.league_id,
            "stamp": stamp,
            "text": text,
            "result": got,
            "at": self._clock().timestamp(),
        }

    async def _send(
        self,
        account: int,
        leagues: list[League],
        memory: dict[str, Any],
        waiting: bool,
        kept: object,
    ) -> None:
        now = self._clock()
        by_key = {(x.platform, x.league_id): x for x in leagues}
        held = [
            x
            for x in memory["held"]
            if (x["platform"], x["league"]) in by_key
            and now.timestamp() - x["at"] <= TOO_OLD.total_seconds()
        ]
        memory["held"] = held
        first = min((x["at"] for x in held), default=0.0)
        ready = bool(held) and (
            not waiting or now.timestamp() - first >= WAIT_FOR_OTHERS.total_seconds()
        )
        if not ready or quiet(now, by_key[(held[0]["platform"], held[0]["league"])].zone):
            if memory != kept and any(memory.values()):
                await asyncio.to_thread(self._store.keep_final_memory, account, memory)
            return
        for item in held:
            tag = self._store.tag_of(item["platform"], item["league"])
            memory["told"][tag] = item["stamp"]
        # Saved before it goes out, so a restart can't send it twice.
        await asyncio.to_thread(self._store.keep_final_memory, account, {**memory, "held": []})
        told = [by_key[(x["platform"], x["league"])] for x in held]
        names = await self._hooks.names(account) or {}
        lines = [
            x["text"]
            if (name := names.get((x["platform"], x["league"]))) is None
            else f"{name}: {x['text']}"
            for x in held[:MAX_LINES]
        ]
        results = [x["result"] for x in held if x["result"] is not None]
        title = tally(results) if len(held) > 1 and results else "Your final score"
        message: dict[str, object] = {
            "title": title,
            "body": "\n".join(lines),
            "url": self._hooks.link(told, "week"),
            "tag": f"final-{held[0]['stamp']}-{int(now.timestamp())}",
        }
        if not await self._hooks.send(account, message, now + LIVES):
            for item in held:
                memory["told"].pop(self._store.tag_of(item["platform"], item["league"]), None)
            await asyncio.to_thread(self._store.keep_final_memory, account, memory)
