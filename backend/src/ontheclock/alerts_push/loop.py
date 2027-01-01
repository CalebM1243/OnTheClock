"""The server's alert loop: every five minutes, if a kickoff of the week is 10 to 80
minutes away, read each league that asked and send what :mod:`~ontheclock.alerts_push.decide`
says is due (docs/ALERTS.md).

The numbers read are at most five minutes old whatever the weekday. What was sent is
saved before it goes out, so a restart can't send it twice. One league that fails
doesn't stop the others, every read and every run has a time limit, and no log line
names a league, a person or a player.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import re
import time
from collections import Counter
from collections.abc import (
    AsyncIterator,
    Awaitable,
    Callable,
    Collection,
    Coroutine,
    Mapping,
    Sequence,
)
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ontheclock.adapters.errors import NotFoundError
from ontheclock.adapters.fair import alert_turn, for_alerts
from ontheclock.adapters.hrrr import Hrrr
from ontheclock.alerts_push import kept_messages
from ontheclock.alerts_push.all_leagues import Finder, refresh
from ontheclock.alerts_push.decide import (
    CONSOLATION,
    FIRST_MINUTES,
    LAST_MINUTES,
    MAX_ALERTS,
    RULED_OUT,
    SATURDAY_TITLE,
    UNCHECKED_MINUTES,
    alert_for,
    consolation,
    no_game,
    saturday_lines,
    stuck_alert_due,
    told_keys,
)
from ontheclock.alerts_push.evening import (
    UNSEEN,
    evening_lines,
    finished_week,
    is_due,
    is_tuesday,
    midnight,
    season_under_way,
    tonight,
)
from ontheclock.alerts_push.final_alerts import FinalAlerts, FinalHooks
from ontheclock.alerts_push.followed import News, Pool, followed_news, moves_named
from ontheclock.alerts_push.midweek import LIVES as MIDWEEK_LIVES
from ontheclock.alerts_push.midweek import TITLE as MIDWEEK_TITLE
from ontheclock.alerts_push.midweek import answer_adds, earlier_ends, midweek_end, midweek_lines
from ontheclock.alerts_push.names import JOINER as JOINER
from ontheclock.alerts_push.names import TITLE_CHARS as TITLE_CHARS
from ontheclock.alerts_push.names import clean_title as clean_title
from ontheclock.alerts_push.names import player_name
from ontheclock.alerts_push.score_plays import Stats
from ontheclock.alerts_push.scores import EspnView, ScoreAlerts, ScoreHooks
from ontheclock.alerts_push.status_alerts import Hooks, StatusAlerts
from ontheclock.alerts_push.store import LOOK_EVERY_SECONDS, League, PushStore, Told
from ontheclock.alerts_push.sunday import (
    UNCHECKED,
    LateLook,
    late_look,
    saturday_look,
    sunday_kickoff,
    waiver_lines,
)
from ontheclock.alerts_push.sunday import (
    UNCHECKED_MINUTES as WAIVERS_UNCHECKED_MINUTES,
)
from ontheclock.alerts_push.turns import Turns
from ontheclock.alerts_push.webpush import Delivery, Sender
from ontheclock.alerts_push.words import (
    AGE_LINE,
    DROP_FIRST,
    LOCKED,
    NOBODY_TO_FILL,
    NOT_READ,
    OPEN_SATURDAY,
    PICKUP,
    PICKUPS_LOCKED,
    SEEN_LINE,
    THEN_START,
)
from ontheclock.api.advice_record import AlertKeeper
from ontheclock.api.chance_line import ChanceKeeper
from ontheclock.api.over_roster import over_roster_out
from ontheclock.api.waivers import WaiverAdvice, streamed
from ontheclock.domain.enums import Position
from ontheclock.followed import FollowStore
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.lineups.advice import Advice, advise
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.live import live_week
from ontheclock.lineups.rain import rained
from ontheclock.lineups.sleeper import LineupService
from ontheclock.waivers.addable import Add, next_run, run_schedule
from ontheclock.waivers.advice_inputs import AdviceInputs
from ontheclock.waivers.matchup import Game, GameLines, Slate, WeekLines
from ontheclock.waivers.service import LeagueNotReadyError, WaiverService

log = logging.getLogger(__name__)

INTERVAL_SECONDS = 300.0
FIRST_DELAY_SECONDS = 30.0
RUN_SECONDS = 240.0
READ_RUN_SECONDS = 170.0
"""Of those, how long the lineup reads may take; the rest is for sending."""
READ_SECONDS = 30.0
AT_ONCE = 4
RAIN_WAIT_SECONDS = 15.0
"""The longest an alert waits for the rain forecast (the Lineup tab waits 2)."""
MAX_AGE_SECONDS = 300.0
"""How old this week's projections and injury news may be."""
STALE = timedelta(minutes=10)
"""A read older than this means Sleeper can't be read now."""
ESPN_READ_MAX = timedelta(minutes=20)
"""An ESPN read this new shows what is open now, so a reminder may follow it."""
SENT_SPAN = timedelta(hours=2)
"""A swap already sent for a kickoff still ahead and at most this far away isn't sent
again for another (one still ahead but within the last 10 minutes isn't due, and a swap
is only named from 45 minutes before)."""
SAID = "said"
"""In a Sunday waiver alert's record: "open your league on ESPN" was sent, and the moves
are still owed once ESPN has been read again."""
OPEN_TITLE = "Open ESPN before Sunday"
"""The Saturday message's title when all it asks is to open leagues."""
MAX_LINES = 12
PLATFORMS = {"sleeper": "Sleeper", "espn": "ESPN", "yahoo": "Yahoo"}
YAHOO_ENDED = (
    "Yahoo ended the connection, so your Yahoo lineup isn't checked. "
    "Connect Yahoo again on your account page."
)
ENDED = -1
"""A Yahoo league's ``warned`` once :data:`YAHOO_ENDED` was said: nothing more is."""
WAIVER_MARK = 0.5
"""Added to a kickoff to keep what was sent about waivers apart from the lineup's."""
LATE_MARK = 0.25
"""Added to the end of a late look's window to keep what was sent apart from the
noon alert's and from the other late looks'."""
EVENING_READ_SECONDS = 60.0
"""Reading an account's leagues for the evening alert stops after this long."""
EVENING_MARK = 0.125
"""Added to the end of an evening window to keep what was sent apart from the kickoff,
Sunday and late-look marks."""
SKIP_MARK = 0.0625
"""The same, for "this league has no run to alert about tonight": looked at once."""
MIDWEEK_MARK = 0.1875
"""Added to the end of an evening window to keep what a Thursday to Saturday look sent
apart from the evening-before message's marks and every other one."""
SATURDAY_MARK = 0.75
"""Added to the first Sunday kickoff to keep what the Saturday evening message sent apart
from every kickoff's alert, the waiver alert (:data:`WAIVER_MARK`) and the late looks."""
PICKUP_SECONDS = 20.0
"""The most a check waits, all of an account's leagues together, to read the Waivers
answers for spots nobody can fill."""
LATE_PICKUP_READS = 2
"""The most Waivers reads for one league, kickoff and set of starters ruled out and not
told, once both its alerts have gone: one is only told if somebody can replace him, so he
stays untold and would be looked up again at every check until the kickoff (issue #1691).
Another starter ruled out later is looked up too."""
LEFT_OUT = frozenset({Position.K, Position.DEF})
"""The late looks add no kicker or defense (issue #747)."""


class NotYetError(Exception):
    """A read put off so that alerts stay a small part of the calls to Yahoo, or one that
    failed a short while ago. The next check asks again; nothing is wrong."""


@dataclass(frozen=True)
class Read:
    """A league's week as just read, or why it wasn't."""

    week: LineupWeek | None = None
    failed: bool = False
    """``False`` with no week: there is nothing to alert about (season over, team gone)."""
    missing: bool = False
    """ESPN: no read of this NFL week to look at, so the person is told."""
    outdated: bool = False
    """With ``missing``: the extension sent this week's league without the set lineup, so
    opening the league again won't help until it is updated."""
    note: str = ""
    """A last line for any alert from this read (how old an ESPN read is)."""
    ended: bool = False
    """With ``missing``: Yahoo no longer lets us read, so the person is told once."""
    read_at: datetime | None = None
    """ESPN: when the extension read the league. The reminder (docs/ALERTS.md) needs it."""
    unopened: bool = False
    """With ``missing``: a league with no read from this NFL week, which opening it on
    ESPN would give; the Saturday message asks for that."""
    last_week: int = 0
    """ESPN: the league's last week, when the read says it (see :attr:`League.last_week`)."""


Reader = Callable[[int, League, Slate], Awaitable[Read]]
"""``(account, league, the week)``."""


@dataclass(frozen=True)
class WaiverRead:
    """The Waivers tab's answer for a league as just read, or why there isn't one."""

    advice: WaiverAdvice | None = None
    failed: bool = False
    say: str = ""
    """One line to send in place of any moves (ESPN: the league must be opened)."""
    note: str = ""
    """A last line for any moves named (how old an ESPN read is)."""
    pool: PoolReader | None = field(default=None, compare=False)
    """Who has whom, from this same read, for the followed players (issue #1987)."""


PoolReader = Callable[[Collection[str]], Coroutine[Any, Any, Pool]]
"""The players who may be named: a claim's run is looked up for these."""

WaiverReader = Callable[[int, League, Slate], Awaitable[WaiverRead]]


@dataclass(frozen=True)
class EveningLook:
    """A league's next main waiver run, and what the Waivers tab says when it is tonight's."""

    run: datetime | None = None
    """``None``: it isn't known (a setting missing or odd, no ESPN read)."""
    failed: bool = False
    """Couldn't be read: tried again at the next check."""
    read: WaiverRead | None = None
    """Only when the run is the one this evening's window is for."""


EveningReader = Callable[[int, League, Slate, datetime], Awaitable[EveningLook]]
"""``(account, league, the week, now)``."""


class SleeperWaiverReader:
    def __init__(
        self,
        waivers: WaiverService,
        lines: GameLines,
        owner: Callable[[int], bool] = lambda _: False,
    ) -> None:
        """``owner``: whether the account is the server's owner (as for the page)."""
        self._waivers = waivers
        self._lines = lines
        self._owner = owner

    @for_alerts
    async def __call__(self, account: int, league: League, slate: Slate) -> WaiverRead:
        return await self._read(account, league, slate, frozenset())

    async def _read(
        self,
        account: int,
        league: League,
        slate: Slate,
        leave_out: frozenset[Position],
        *,
        previous: bool = False,
    ) -> WaiverRead:
        inputs: list[AdviceInputs] = []
        try:
            async with asyncio.timeout(READ_SECONDS):
                live, over = await self._waivers.advice_and_roster_size(
                    league.league_id,
                    league.username,
                    lines=self._lines,
                    owner=self._owner(account),
                    leave_out=leave_out,
                    names=False,
                    seen=inputs.append,
                )
                advice = await streamed(live, self._lines, live.guillotine)
                advice = advice.model_copy(update={"over_roster": over_roster_out(over)})
        except (LeagueNotReadyError, NotFoundError):
            return WaiverRead()
        except Exception as exc:
            log.warning("phone alerts: a league's waivers weren't read (%s)", type(exc).__name__)
            return WaiverRead(failed=True)
        read_at = advice.projections_at
        stale = read_at is not None and self._lines.now() - read_at > STALE
        weeks = (slate.week, slate.week - 1) if previous else (slate.week,)
        hurt = self._waivers.injuries_known(str(advice.season), advice.week)
        if advice.week not in weeks or stale or not hurt:
            return WaiverRead(failed=True)
        return WaiverRead(advice, pool=self._pool(league.league_id, inputs))

    def _pool(self, league_id: str, inputs: list[AdviceInputs]) -> PoolReader | None:
        if not inputs:
            return None
        read = inputs[0]

        async def pool(players: Collection[str]) -> Pool:
            mine = frozenset(str(p) for p in read.team.get("players") or ())
            addable = read.inputs["addable"]
            waiting = [p for p in players if addable.get(p) == Add.CLAIM]
            runs: dict[str, datetime] = {}
            if waiting:
                runs = await self._waivers.waiting_runs(league_id, read, waiting, self._lines)
            return Pool(read.inputs["rostered"] | mine, addable, runs)

        return pool

    @for_alerts
    async def evening(
        self, account: int, league: League, slate: Slate, now: datetime
    ) -> EveningLook:
        """The league's next main run from its own settings (one small read), and the
        Waivers tab's answer only when tonight is the evening for it. The week just being
        finished counts too: on Monday evening the slate is already on next week."""
        try:
            async with asyncio.timeout(READ_SECONDS):
                raw = await self._waivers.client.get_raw(f"/league/{league.league_id}")
        except Exception as exc:
            log.warning("phone alerts: a league's settings weren't read (%s)", type(exc).__name__)
            return EveningLook(failed=True)
        settings = finite_numbers(raw.get("settings") if isinstance(raw, dict) else None)
        schedule = run_schedule(settings)
        if schedule is None or settings.get("disable_adds") == 1:
            return EveningLook()
        run = next_run(now, *schedule)
        if not is_due(now, run, league.zone):
            return EveningLook(run)
        read = await self._read(account, league, slate, frozenset(), previous=True)
        return EveningLook(run, read=read)

    @for_alerts
    async def midweek(self, account: int, league: League, slate: Slate) -> WaiverRead:
        """The answer for a Thursday to Saturday look: the tab's own, and nothing for a
        league with pickups switched off."""
        try:
            async with asyncio.timeout(READ_SECONDS):
                off = await self._waivers.adds_off(league.league_id)
        except Exception as exc:
            log.warning("phone alerts: a league's settings weren't read (%s)", type(exc).__name__)
            return WaiverRead(failed=True)
        return WaiverRead() if off else await self._read(account, league, slate, frozenset())

    @for_alerts
    async def late(self, account: int, league: League, slate: Slate) -> WaiverRead:
        """The answer for a late look: only where the tab uses the lower floor, with no
        kicker or defense added (left out before the moves are picked) and no defense
        swap. A league that doesn't qualify has nothing to say."""
        read = await self._read(account, league, slate, LEFT_OUT)
        advice = read.advice
        if advice is None:
            return read
        if not advice.small_moves:
            return WaiverRead()
        return WaiverRead(advice.model_copy(update={"streams": []}))


class SleeperReader:
    def __init__(
        self,
        waivers: WaiverService,
        lineups: LineupService,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        operator: Callable[[int], bool] = lambda _: False,
    ) -> None:
        """``operator``: whether the account is the server's operator (as for the page)."""
        self._waivers = waivers
        self._lineups = lineups
        self._clock = clock
        self._operator = operator

    @for_alerts
    async def __call__(self, account: int, league: League, slate: Slate) -> Read:
        try:
            async with asyncio.timeout(READ_SECONDS):
                _, read_at = await self._waivers.week_rows(
                    str(slate.season), slate.week, max_age=MAX_AGE_SECONDS
                )
                if self._clock() - read_at > STALE:
                    return Read(failed=True)
                week = await self._lineups.week(
                    league.league_id,
                    league.username,
                    drops=False,
                    game_day=True,
                    operator=self._operator(account),
                )
        except (LeagueNotReadyError, NotFoundError):
            return Read()
        except Exception as exc:
            log.warning("phone alerts: a league wasn't read (%s)", type(exc).__name__)
            return Read(failed=True)
        if (week.season, week.week) != (slate.season, slate.week):
            return Read(failed=True)
        return Read(week)


@dataclass(frozen=True)
class _Due:
    """One league's part of a notification, and how to take back its record."""

    league: League
    kickoff: datetime
    lines: tuple[str, ...]
    told: Told
    before: Told
    warned: bool = False
    """The once-a-week "open it on ESPN", to take back if it doesn't get out."""
    reminder: bool = False
    """Only a reminder."""
    follows: tuple[tuple[str, str], ...] = ()
    """``(followed player, the line naming him)``: told of, once that line goes out."""
    only_followed: bool = False
    """No move: the followed players are all there is to say."""


def _key(league: League) -> tuple[str, str]:
    return (league.platform, league.league_id)


_GAIN = re.compile(r"\(\+(\d+(?:\.\d)?)\)")
ALSO_NAMES = 3
"""How many left-out leagues "Also check" names before "and N more"."""


def _gain(line: str) -> float:
    found = _GAIN.search(line)
    return float(found[1]) if found else 0.0


def _locked_first(week: LineupWeek, lines: list[str]) -> list[str]:
    locked = week.over is not None and not week.over.pickups_only
    return [LOCKED, *lines] if locked else lines


def _rank(line: str) -> int:
    """How much a line matters: 0 a starter who is out with a cover, 1 a spot a free agent
    can fill, 2 a swap, 3 anything else to do (a waiver move), 4 a league that wasn't
    read, 5 nobody to fill a spot. The ESPN age line goes with its league (see
    :func:`_footer`)."""
    if PICKUP in line:
        return 1
    if NOBODY_TO_FILL in line:
        return 5
    if _GAIN.search(line):
        return 0 if f".{THEN_START}" in line else 2
    return 4 if line.startswith(NOT_READ) else 3


def _footer(line: str) -> bool:
    return line.startswith((AGE_LINE, SEEN_LINE))


def _head(name: str, lines: list[str]) -> str:
    """The row a league's lines come under."""
    first = next((ln for ln in lines if ln.startswith(DROP_FIRST)), None)
    if first is None:
        return f"{name}:"
    return f"{name}: d{first[1:].replace(': ', ', ', 1)}"


def _block(lines: list[str], keep: int) -> list[str]:
    """``lines`` cut to ``keep`` of the most important ones (largest gain first among
    equals), the ESPN age line always kept, the rest in their old order."""
    body = [(i, ln) for i, ln in enumerate(lines) if not _footer(ln)]
    best = sorted(body, key=lambda t: (_rank(t[1]), -_gain(t[1]), t[0]))[:keep]
    chosen = {i for i, _ in best}
    return [ln for i, ln in enumerate(lines) if _footer(ln) or i in chosen]


def _urgent_first(due: list[_Due]) -> list[_Due]:
    """The leagues with the most important line first: a locked phone shows only the first
    few lines, and a tap opens the first league. Leagues that matter equally keep their
    order, and one league's parts stay together."""
    groups: dict[tuple[str, str], list[_Due]] = {}
    for item in due:
        groups.setdefault(_key(item.league), []).append(item)

    def urgency(group: list[_Due]) -> tuple[int, float]:
        lines = (ln for item in group for ln in item.lines if not _footer(ln))
        return min(((_rank(ln), -_gain(ln)) for ln in lines), default=(9, 0.0))

    return [item for group in sorted(groups.values(), key=urgency) for item in group]


def open_link(leagues: list[League], tab: str) -> str:
    """What a tap opens: "Your leagues" for a message about two leagues or more, so none
    it lists is left behind, else the one league's ``tab``."""
    if len({_key(league) for league in leagues}) > 1:
        return ALL_LEAGUES_LINK
    return link_to(leagues[0], tab)


def _lineup_link(due: list[_Due]) -> str:
    """What a tap on a lineup message opens: "Your leagues" for two leagues or more, else
    the league's Lineup tab, or its Waivers tab when all there is to do is add a free
    agent."""
    ranks = {_rank(ln) for item in due for ln in item.lines}
    tab = "waivers" if 1 in ranks and not ranks & {0, 2} else "lineup"
    return open_link([item.league for item in due], tab)


def _to_change(due: list[_Due]) -> bool:
    """Whether a message names something to change, not only something to look at."""
    return any(_rank(ln) <= 2 for item in due for ln in item.lines)


def _also(left: list[str]) -> str:
    named = ", ".join(left[:ALSO_NAMES])
    more = len(left) - ALSO_NAMES
    return f"Also check: {named}{f' and {more} more' if more > 0 else ''}."


ALL_LEAGUES_LINK = "/app/league/#leagues"
""""Your leagues" (``LEAGUES_ID`` in clients/src/league/league-count.ts)."""


def _open(due: list[_Due], tab: str) -> str:
    """What a tap opens: "Your leagues" for a message about two leagues or more, so none
    it lists is left behind, else the one league's ``tab``."""
    if len({_key(item.league) for item in due}) > 1:
        return ALL_LEAGUES_LINK
    return link_to(due[0].league, tab)


def _compose(due: list[_Due], names: dict[tuple[str, str], str] | None, more: str) -> list[str]:
    """The lines of one notification. With one league on, equal lines are merged and the
    rest is as it always was. With two or more, each league's lines come after its name;
    equal lines merge only inside one league. ``due`` comes most important league first
    (:func:`_urgent_first`). When they all fit that is the message. Otherwise each league
    is shortened to its most important lines (:func:`_rank`) before a whole league is left
    out, and the last line names the leagues left out. The limit counts the names too and
    the message never ends on one. "Drop a player first" stands beside the league's name,
    so it takes no line from who is out."""
    if names is None:
        lines = list(dict.fromkeys(line for item in due for line in item.lines))
        if len(lines) > MAX_LINES:
            lines = [*lines[: MAX_LINES - 1], more]
        return lines
    blocks: dict[tuple[str, str], list[str]] = {}
    for item in due:
        blocks.setdefault(_key(item.league), []).extend(item.lines)
    raw = [(f"{names.get(k, 'League')}", list(dict.fromkeys(b))) for k, b in blocks.items()]
    named = [(_head(n, b), n, [ln for ln in b if not ln.startswith(DROP_FIRST)]) for n, b in raw]
    if sum(1 + len(b) for _, _, b in named) <= MAX_LINES:
        return [row for head, _, b in named for row in (head, *b)]
    room = MAX_LINES - 1  # the last line says what was cut
    shown = len(named)
    keep = max(len(b) for _, _, b in named)
    while keep > 1 or shown > 1:
        cost = sum(1 + len(_block(b, keep)) for _, _, b in named[:shown])
        if cost <= room:
            break
        if keep > 1:
            keep -= 1
        else:
            shown -= 1
    out: list[str] = []
    for head, _, block in named[:shown]:
        out += [head, *_block(block, keep)]
    left = [n for _, n, _ in named[shown:]]
    cut = any(len(_block(b, keep)) < len(b) for _, _, b in named[:shown])
    last = (more if cut else "") if not left else (f"{more} " if cut else "") + _also(left)
    return [*out[:room], last] if last else out[:room]


def _saturday_body(due: list[_Due], names: dict[tuple[str, str], str] | None) -> list[str]:
    """:func:`_compose` for the Saturday message, where asking to open a league never
    takes the place of a change to make: if fitting everything would cut one, those
    leagues are only named at the end."""
    more = "More in your lineup."
    lines = _compose(due, names, more)
    fixes = [item for item in due if item.lines != (OPEN_SATURDAY,)]
    if not fixes or len(fixes) == len(due):
        return lines
    alone = _compose(fixes, names, more)
    if all(line in lines for line in alone):
        return lines
    left = [(names or {}).get(_key(i.league), "League") for i in due if i not in fixes]
    return [*alone, _also(left)] if len(alone) < MAX_LINES else alone


def _nfl_teams(week: LineupWeek) -> tuple[str, ...]:
    found = (week.players.get(p) for p in week.mine.active)
    return tuple(sorted({p.team for p in found if p is not None and p.team is not None}))


def _games(slate: Slate, now: datetime) -> WeekLines:
    """The slate as :func:`~ontheclock.lineups.live.live_week` reads it (no lines)."""
    return WeekLines(
        {t: Game(None, None, True, k, slate.venues.get(t)) for t, k in slate.kickoffs.items()}, now
    )


def due_kickoffs(slate: Slate, now: datetime) -> list[datetime]:
    return sorted(
        k
        for k in set(slate.kickoffs.values())
        if timedelta(minutes=LAST_MINUTES) <= k - now <= timedelta(minutes=FIRST_MINUTES)
    )


class OwnTick(Protocol):
    """A check of its own in the loop: draft reminders, trade deadlines."""

    async def tick(self, now: datetime) -> None: ...


StatsRead = Callable[[int, int], Awaitable[tuple[Mapping[str, Stats], datetime | None]]]
EspnViewer = Callable[[int, League, LineupWeek], Awaitable[EspnView | None]]


async def _no_espn_view(account: int, league: League, week: LineupWeek) -> EspnView | None:
    return None


class AlertLoop:
    def __init__(
        self,
        store: PushStore,
        sender: Sender,
        lines: GameLines,
        readers: dict[str, Reader],
        *,
        active: Callable[[int], bool],
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        waiver_readers: dict[str, WaiverReader] | None = None,
        late_readers: dict[str, WaiverReader] | None = None,
        reminders: bool = True,
        rain: Hrrr | None = None,
        finder: Finder | None = None,
        evening_readers: dict[str, EveningReader] | None = None,
        drafts: OwnTick | None = None,
        recaps: OwnTick | None = None,
        delivered: Callable[[int], None] | None = None,
        deadlines: OwnTick | None = None,
        yahoo_drafts: OwnTick | None = None,
        yahoo_saturday: Reader | None = None,
        news: OwnTick | None = None,
        midweek_readers: dict[str, WaiverReader] | None = None,
        follows: FollowStore | None = None,
        follow_key: Callable[[int], str] = str,
        record: AlertKeeper | None = None,
        chances: ChanceKeeper | None = None,
        over_teams: Callable[[int, int], Awaitable[set[str]]] | None = None,
        score_stats: StatsRead | None = None,
        espn_view: EspnViewer | None = None,
    ) -> None:
        """``active``: whether the account may still use the server. ``late_readers``: the
        reads for the late Sunday and Monday looks (Sleeper only). ``reminders``: the one
        reminder for a change not made (Sleeper, and ESPN reads of the last 20 minutes,
        docs/ALERTS.md). ``rain``: the shared
        forecast read for the rain rule (``None`` leaves it off). ``finder``: looks up the
        leagues of accounts with "Alert me for all my leagues" each day (``None``: no one's
        are looked up). ``drafts``: the reminders before a draft, whatever the day.
        ``recaps``: the Tuesday week recap alerts. ``deadlines``: the message before a
        league's trade deadline. ``yahoo_drafts``: the reminders before a Yahoo draft.
        ``yahoo_saturday``: a Yahoo league's read for the Saturday message.
        ``midweek_readers``: the reads for the Thursday to Saturday waiver message.
        ``follows``: the followed players the evening messages speak of (``None``: none),
        kept under ``follow_key(account)``. ``record``: keeps the lineup advice worked out
        here (``None``: it isn't kept). ``over_teams``: the teams whose game the scores
        feed says is over, for the final score (``None``: the clock alone). ``chances``:
        keeps the chance to win seen here (``None``: not kept). ``score_stats``: the week's
        stats, for the touchdown alerts (``None``: there are none), and ``espn_view`` what an
        ESPN league needs to use them."""
        self.store = store
        self.sender = sender
        self.lines = lines
        self.readers = readers
        self.waiver_readers = waiver_readers or {}
        self.late_readers = late_readers or {}
        self.active = active
        self.clock = clock
        self.reminders = reminders
        self.rain = rain
        self.finder = finder
        self.evening_readers = evening_readers or {}
        self.midweek_readers = midweek_readers or {}
        self.follows = follows
        self.follow_key = follow_key
        self.record = record
        self.chances = chances
        self.statuses = StatusAlerts(
            store,
            Hooks(self._read_league, self._worked, self._names, self._send_news, open_link),
            clock,
        )
        self.over_teams = over_teams
        self.finals = FinalAlerts(
            store,
            FinalHooks(
                self._read_league,
                self._week_lines,
                self._over_teams,
                self._names,
                self._send_news,
                open_link,
            ),
            clock,
        )
        self.scores = (
            None
            if score_stats is None
            else ScoreAlerts(
                store,
                ScoreHooks(
                    lines.upcoming,
                    self._week_lines,
                    self._read_league,
                    score_stats,
                    espn_view or _no_espn_view,
                    self._names,
                    self._send_news,
                    open_link,
                    active,
                ),
                clock,
            )
        )
        self.drafts = drafts
        self.recaps = recaps
        self.deadlines = deadlines
        self.yahoo_drafts = yahoo_drafts
        self.yahoo_saturday = yahoo_saturday
        self.news = news
        self._yahoo_names: dict[tuple[int, str], str] = {}
        """Yahoo leagues' names as last read. In memory only: nothing Yahoo says is saved."""
        self.delivered = delivered
        """Told the account each time a notification of this loop reaches a phone."""
        self._turns = Turns()
        self._send_turns = Turns()
        self._yahoo_turns = Turns()
        self._no_lineup: set[tuple[int, str]] = set()
        """Leagues read as best ball, where nobody sets a lineup. Forgotten by a restart."""
        self._no_game: dict[tuple[int, str], int] = {}
        """The week in which a league was read as knocked out or without a game."""
        self._pickup_left: dict[int, float] = {}
        """Seconds left, by account, to read the Waivers answer for a spot nobody can fill
        in this check (reset at the start of each)."""
        self._late_reads: dict[tuple[int, str, str, float, frozenset[str]], int] = {}
        """Waivers reads by account, league, kickoff and who is ruled out, after both alerts
        (:data:`LATE_PICKUP_READS`), until the kickoff has passed."""

    async def tick(self) -> None:
        now = self.clock()
        try:
            await self._alerts(now)
        except Exception:  # not a cancel: stopping the server must not start a look
            log.exception("phone alerts: the round failed")
        for extra in (self.drafts, self.yahoo_drafts, self.recaps, self.deadlines, self.news):
            if extra is not None:
                try:
                    await extra.tick(now)
                except Exception:
                    log.exception("phone alerts: the reminders, recaps or deadlines failed")
        # After the alerts, so a slow Sleeper never holds back one that is due.
        await self._look(now)

    async def _alerts(self, now: datetime) -> None:
        self._pickup_left.clear()
        slate = await self.lines.upcoming()
        if slate is None:
            await self._last_finals()
            return
        playing = bool(due_kickoffs(slate, now) or late_look(slate, now))
        accounts: list[int] = []
        leagues: dict[int, list[League]] = {}
        apart: dict[int, list[League]] = {}
        named: set[tuple[int, str]] = set()
        for account in await asyncio.to_thread(self.store.listening):
            # One account that can't be read is skipped, never the whole round.
            try:
                if not self.active(account):
                    continue
                found = await self._playing(account, slate)
            except Exception:
                log.exception("phone alerts: an account couldn't be read")
                continue
            accounts.append(account)
            named |= {(account, x.league_id) for x in found if x.platform == "yahoo"}
            on = [
                x
                for x in found
                if x.platform in self.readers
                and x.wants_kickoff
                and (playing or saturday_look(slate, now, x.zone))
            ]
            leagues[account] = [x for x in on if x.platform != "yahoo"]
            apart[account] = [x for x in on if x.platform == "yahoo"]
        # A league no longer watched (Yahoo disconnected, the account gone) loses its name here.
        self._yahoo_names = {k: name for k, name in self._yahoo_names.items() if k in named}
        await asyncio.gather(
            self._shared(slate, accounts, leagues, apart), self._apart(slate, apart)
        )

    async def _last_finals(self) -> None:
        """The season's last week has all kicked off: no kickoff is left to alert for, but
        its final scores are still to be said."""
        slate = await self.lines.ended()
        if slate is None:
            return
        accounts = await asyncio.to_thread(self.store.listening)
        try:
            async with asyncio.timeout(RUN_SECONDS):
                for account in self._send_turns.order(accounts):
                    try:
                        if self.active(account):
                            self._send_turns.begun(account)
                            await self.finals.check(account, slate)
                    except Exception:
                        log.exception("phone alerts: an account's final score check failed")
        except TimeoutError:
            log.warning("phone alerts: the final scores ran out of time")

    async def _shared(
        self,
        slate: Slate,
        accounts: list[int],
        leagues: dict[int, list[League]],
        apart: dict[int, list[League]],
    ) -> None:
        """Sleeper's and ESPN's leagues, then everything that goes by account."""
        slot = asyncio.Semaphore(AT_ONCE)
        loop = asyncio.get_running_loop()
        started = loop.time()
        due: dict[int, list[_Due]] = {account: [] for account in accounts}
        got: dict[int, dict[tuple[str, str], Read]] = {account: {} for account in accounts}

        async def read(account: int, league: League) -> None:
            async with slot:
                self._turns.begun(account)
                try:
                    read = await self.readers[league.platform](account, league, slate)
                    got[account][_key(league)] = read  # the Saturday message uses it too
                    due[account] += await self._league(account, league, read, slate)
                except Exception:
                    log.exception("phone alerts: a league's check failed")

        # One league of each account in turn, so an account with many slow leagues can't
        # use up the run before the others have had their first.
        waiting = [(a, leagues[a]) for a in self._turns.order(sorted(leagues))]
        try:
            async with asyncio.timeout(READ_RUN_SECONDS):
                for place in range(max((len(x) for x in leagues.values()), default=0)):
                    await asyncio.gather(*(read(a, x[place]) for a, x in waiting if place < len(x)))
        except TimeoutError:
            log.warning("phone alerts: the reads ran out of time; what was read is sent")

        async def send(account: int) -> None:
            async with slot:
                try:
                    await self._send(account, due[account])
                except Exception:
                    log.exception("phone alerts: an account's alert failed")

        async def finish(account: int) -> None:
            async with slot:
                self._send_turns.begun(account)
                try:
                    await self._yahoo_saturdays(account, slate, apart[account], got[account])
                    await self._saturday(account, slate, due[account], got[account])
                    await self._waivers(account, slate)
                    await self._late_waivers(account, slate)
                    await self._evening(account, slate)
                    # After the evening message: what it says tonight is not news here.
                    await self._midweek(account, slate)
                    # Last: a change the messages above just named isn't told twice.
                    await self.statuses.check(
                        account, slate, await self._playing(account, slate), got[account]
                    )
                    await self.finals.check(account, slate)
                except Exception:
                    log.exception("phone alerts: an account's check failed")

        try:
            async with asyncio.timeout(max(30.0, RUN_SECONDS - (loop.time() - started))):
                await asyncio.gather(*(send(a) for a in accounts if due[a]))
                # People with a Yahoo league last: Yahoo is read one league at a time.
                turns = self._send_turns.order(sorted(accounts))
                await asyncio.gather(*(finish(a) for a in turns if not apart[a]))
                await asyncio.gather(*(finish(a) for a in turns if apart[a]))
        except TimeoutError:
            log.warning("phone alerts: the sending ran out of time")

    async def _apart(self, slate: Slate, leagues: dict[int, list[League]]) -> None:
        """Yahoo's leagues, beside the others so a slow Yahoo holds up nobody else: one
        at a time, one of each account in turn, each sent as soon as it is read. What
        there's no time for is tried again at the next check."""
        loop = asyncio.get_running_loop()
        end = loop.time() + READ_RUN_SECONDS
        waiting = [(a, leagues[a]) for a in self._yahoo_turns.order(sorted(leagues))]
        for place in range(max((len(x) for x in leagues.values()), default=0)):
            for account, found in waiting:
                if place >= len(found):
                    continue
                if loop.time() >= end:
                    log.warning("phone alerts: the Yahoo reads ran out of time")
                    return
                self._yahoo_turns.begun(account)
                try:
                    read = await self.readers["yahoo"](account, found[place], slate)
                    due = await self._league(account, found[place], read, slate)
                    if due:
                        await self._send(account, due)
                except Exception:
                    log.exception("phone alerts: a league's check failed")

    async def _yahoo_saturdays(
        self,
        account: int,
        slate: Slate,
        leagues: list[League],
        reads: dict[tuple[str, str], Read],
    ) -> None:
        """Add to ``reads`` each Yahoo league whose Saturday message is still to go, so
        one message has it beside the others. A read that fails leaves it out."""
        reader = self.yahoo_saturday
        if reader is None:
            return
        for league in leagues:
            look = saturday_look(slate, self.clock(), league.zone)
            if look is None:
                continue
            mark = look.kickoff.timestamp() + SATURDAY_MARK
            try:
                told = await asyncio.to_thread(self.store.told, account, league, mark)
                if not told.count:
                    reads[_key(league)] = await reader(account, league, slate)
            except Exception:
                log.exception("phone alerts: a league's Saturday check failed")

    async def _look(self, now: datetime) -> None:
        """The daily look for each account's leagues ("Alert me for all my leagues"): it
        runs whatever the day, a few accounts at a time, and one that fails doesn't stop
        the others."""
        finder = self.finder
        if finder is None:
            return
        stamp = now.timestamp()
        accounts = await asyncio.to_thread(self.store.due_for_look, stamp, LOOK_EVERY_SECONDS)
        slot = asyncio.Semaphore(AT_ONCE)

        async def one(account: int) -> None:
            async with slot:
                try:
                    if self.active(account):
                        with alert_turn(account):
                            await refresh(self.store, finder, account, stamp)
                except Exception:
                    log.exception("phone alerts: an account's leagues weren't looked up")

        try:
            async with asyncio.timeout(RUN_SECONDS):
                await asyncio.gather(*(one(a) for a in accounts))
        except TimeoutError:
            log.warning("phone alerts: the league look-up ran out of time")

    async def _read_league(self, account: int, league: League, slate: Slate) -> Read | None:
        reader = self.readers.get(league.platform)
        return None if reader is None else await reader(account, league, slate)

    async def _week_lines(self, season: int, week: int) -> WeekLines | None:
        return await self.lines.week(season, week)

    async def _over_teams(self, season: int, week: int) -> set[str]:
        return set() if self.over_teams is None else await self.over_teams(season, week)

    async def _send_news(self, account: int, message: dict[str, object], until: datetime) -> bool:
        """A message about no kickoff, so there is no record to take back here."""
        return await self._deliver(account, [], message, until)

    async def _playing(self, account: int, slate: Slate) -> list[League]:
        """The account's leagues, without those whose last week is known to be behind."""
        week = slate.season * 100 + slate.week
        found = await asyncio.to_thread(self.store.leagues, account)
        return [x for x in found if x.last_week // 100 != slate.season or week <= x.last_week]

    async def _names(self, account: int) -> dict[tuple[str, str], str] | None:
        """What to call each league in a notification, or ``None`` when the account has
        only one league on (nothing to tell apart). The last name read is kept with the
        league; with none, "Sleeper league"; equal names get their place in the list."""
        leagues = [
            league
            for league in await asyncio.to_thread(self.store.leagues, account)
            if league.platform in self.readers and not league.muted
        ]
        if len(leagues) < 2:
            return None
        base = [
            league.title
            or (league.platform == "yahoo" and self._yahoo_names.get((account, league.league_id)))
            or f"{PLATFORMS.get(league.platform, league.platform)} league"
            for league in leagues
        ]
        taken = {name for name in base if base.count(name) == 1}
        places: dict[str, int] = {}
        names: dict[tuple[str, str], str] = {}
        for league, name in zip(leagues, base, strict=True):
            if base.count(name) == 1:
                names[_key(league)] = name
                continue
            # Equal names get their place, skipping a number that is another league's name.
            while True:
                places[name] = places.get(name, 0) + 1
                numbered = f"{name} {places[name]}"
                if numbered not in taken:
                    break
            taken.add(numbered)
            names[_key(league)] = numbered
        return names

    async def _keep_advice(
        self, account: int, league: League, week: LineupWeek, advice: Advice, slate: Slate
    ) -> None:
        """Keep the swaps of ``advice`` for the person's record (issue #2142) and the
        chance it saw for the day's line (issue #2182). A failure costs what is kept
        only, never an alert."""
        for keep in (self.record, self.chances):
            if keep is None:
                continue
            try:
                await asyncio.to_thread(
                    keep, account, league, week, advice, slate.kickoffs, self.clock()
                )
            except Exception as exc:
                log.warning("phone alerts: a league's advice wasn't kept (%s)", type(exc).__name__)

    async def _worked(self, week: LineupWeek, slate: Slate) -> LineupWeek:
        """The week as the Lineup tab works it out: live numbers and the rain rule. Every
        check (kickoff alerts and the Saturday message) goes through here, so they
        can't disagree. NOAA being down or slow leaves the rain out."""
        now = self.clock()
        games = _games(slate, now)
        return await rained(live_week(week, games, now), games, self.rain, now, RAIN_WAIT_SECONDS)

    async def _saturday(
        self,
        account: int,
        slate: Slate,
        sent: list[_Due],
        reads: dict[tuple[str, str], Read],
    ) -> None:
        """The Saturday evening message: once a week, every open change on each league's
        Lineup tab, all leagues in one notification. It uses what this check already read
        of each league (none is read twice; one that wasn't read is tried again at the
        next check, until the window ends). What a kickoff alert just said for the same
        league isn't repeated. It never marks anything told for a Sunday kickoff: a change
        still open then is alerted as usual."""
        said: dict[tuple[str, str], set[str]] = {}
        for item in sent:
            said.setdefault(_key(item.league), set()).update(
                line.removeprefix(CONSOLATION) for line in item.lines
            )
        due: list[_Due] = []
        for league in await self._playing(account, slate):
            read = reads.get(_key(league))
            look = saturday_look(slate, self.clock(), league.zone)
            if read is None or look is None:
                continue
            mark = look.kickoff.timestamp() + SATURDAY_MARK
            told = await asyncio.to_thread(self.store.told, account, league, mark)
            if told.count:
                continue
            if read.week is None:
                # ESPN with no read of this week: asked once to open it, and the record
                # stays at nothing sent, so the changes can still follow once it is read.
                if read.unopened and SAID not in told.out:
                    asked = Told(0, frozenset({SAID}), True)
                    due.append(_Due(league, look.kickoff, (OPEN_SATURDAY,), asked, told))
                continue
            if league.platform == "yahoo":
                self._heard(account, league, read.week)
            try:
                week = await self._worked(read.week, slate)
                advice = await asyncio.to_thread(advise, week)
                await self._keep_advice(account, league, week, advice, slate)
                pickups = await self._pickups(account, league, slate) if _stuck(advice) else None
                lines = saturday_lines(
                    week,
                    advice,
                    slate.kickoffs,
                    said.get(_key(league), ()),
                    pickups,
                    self.clock(),
                    PLATFORMS.get(league.platform, league.platform),
                )
            except Exception:
                log.exception("phone alerts: a league's Saturday check failed")
                continue
            done = Told(1, checked=True)
            if lines:
                lines = consolation(week, lines)
                lines = [*lines, read.note] if read.note else lines
                lines = _locked_first(week, lines)
                due.append(_Due(league, look.kickoff, tuple(lines), done, told))
            else:
                await asyncio.to_thread(self.store.tell, account, league, mark, done)
        if due:
            await self._send_saturday(account, due)

    async def _send_saturday(self, account: int, due: list[_Due]) -> None:
        due = _urgent_first(due)
        kickoff = due[0].kickoff
        lines = _saturday_body(due, await self._names(account))
        only_open = all(item.lines == (OPEN_SATURDAY,) for item in due)
        await self._remember(account, due, SATURDAY_MARK)
        await self._deliver(
            account,
            due,
            {
                "title": OPEN_TITLE if only_open else SATURDAY_TITLE,
                "body": "\n".join(lines),
                "url": _lineup_link(due),
                "tag": f"saturday-{int(kickoff.timestamp())}",
            },
            kickoff,
            SATURDAY_MARK,
        )

    async def _waivers(self, account: int, slate: Slate) -> None:
        """The Sunday waiver alert: each league is looked at once, and all with
        something to do share one notification."""
        kickoff = sunday_kickoff(slate, self.clock())
        if kickoff is None:
            return
        mark = kickoff.timestamp() + WAIVER_MARK
        due: list[_Due] = []
        # Read again: the lineup check may have saved what it read of each league.
        for league in await self._playing(account, slate):
            reader = self.waiver_readers.get(league.platform)
            if not league.wants_waivers or reader is None:
                continue
            told = await asyncio.to_thread(self.store.told, account, league, mark)
            if told.count:
                continue
            try:
                read = await reader(account, league, slate)
                said = await asyncio.to_thread(
                    self.store.told, account, league, kickoff.timestamp()
                )
                lines = [] if read.advice is None else waiver_lines(read.advice, said.added)
                if lines and await self._done_playing(account, league, slate, read.advice):
                    lines = []
                if lines and read.note:
                    lines.append(read.note)
                if read.say:
                    if SAID in told.out:
                        continue  # "open your league" was sent; wait for the fresh read
                    lines = [read.say]
            except Exception:
                log.exception("phone alerts: a league's waiver check failed")
                continue
            if read.failed:
                if kickoff - self.clock() > timedelta(minutes=WAIVERS_UNCHECKED_MINUTES):
                    continue
                lines = [UNCHECKED]
            # "Open your league" doesn't use up the alert: once he has, the moves follow.
            done = Told(0, frozenset({SAID}), True) if read.say else Told(1, checked=True)
            if lines:
                due.append(_Due(league, kickoff, tuple(lines), done, told))
            else:
                await asyncio.to_thread(self.store.tell, account, league, mark, done)
        if due:
            await self._send_waivers(account, due)

    async def _late_waivers(self, account: int, slate: Slate) -> None:
        """The three late looks (Sunday 3:45 PM and 7:30 PM, Monday 7 PM Eastern): each
        league is read once per look and all with a move share one notification. A look
        with nothing to say is silent, and one that couldn't be read is tried again at the
        next check; it never says it couldn't look."""
        look = late_look(slate, self.clock())
        if look is None:
            return
        due: list[_Due] = []
        for league in await self._playing(account, slate):
            reader = self.late_readers.get(league.platform)
            if not league.wants_waivers or reader is None:
                continue
            told = await asyncio.to_thread(self.store.told, account, league, self._late_at(look))
            if told.count:
                continue
            try:
                read = await reader(account, league, slate)
                lines = [] if read.advice is None else waiver_lines(read.advice)
                if lines and await self._done_playing(account, league, slate, read.advice):
                    lines = []
            except Exception:
                log.exception("phone alerts: a league's late waiver check failed")
                continue
            if read.failed:
                continue
            done = Told(1, checked=True)
            if lines:
                due.append(_Due(league, look.end, tuple(lines), done, told))
            else:
                await asyncio.to_thread(self.store.tell, account, league, self._late_at(look), done)
        if due:
            await self._send_waivers(account, due, look)

    async def _evening(self, account: int, slate: Slate) -> None:
        """The alert the evening before a league's main waiver run (8:00 to 8:30 PM
        Eastern, once per league and run; docs/ALERTS.md): each league is looked at
        once an evening, and all with a claim worth making share one notification. One
        that can't be read is tried again at each check until 8:30, then dropped. Reading
        stops at a time budget (the first league always gets its turn) and what is due is
        sent; a league not reached is still due at the next check."""
        now = self.clock()
        due: list[_Due] = []
        runs: dict[tuple[str, str], datetime] = {}
        clock = asyncio.get_running_loop().time
        started, tried = clock(), 0
        for league in await self._playing(account, slate):
            end = tonight(now, league.zone)
            if end is None:
                continue
            if tried and clock() - started > EVENING_READ_SECONDS:
                break
            tried += 1
            try:
                item, run = await self._evening_league(account, league, slate, now, end)
            except Exception:
                log.exception("phone alerts: a league's evening check failed")
                continue
            if item is not None:
                due.append(item)
                if run is not None:
                    runs[_key(league)] = run
        if due:
            # Lives until the earliest run of the leagues named; "open your league" alone
            # until midnight.
            until = min(runs.values(), default=midnight(now))
            await self._send_evening(account, due, until)

    async def _evening_league(
        self, account: int, league: League, slate: Slate, now: datetime, end: datetime
    ) -> tuple[_Due | None, datetime | None]:
        """One league's part of tonight's notification, and the run it is for."""
        reader = self.evening_readers.get(league.platform)
        if not league.wants_waivers or reader is None:
            return None, None
        mark, skip = end.timestamp() + EVENING_MARK, end.timestamp() + SKIP_MARK
        told = await asyncio.to_thread(self.store.told, account, league, mark)
        settled = await asyncio.to_thread(self.store.told, account, league, skip)
        if told.count or settled.count:
            return None, None
        look = await reader(account, league, slate, now)
        if look.failed or (look.read is not None and look.read.failed):
            return None, None
        verdict, lines, done = _evening_words(look, told, slate, now)
        if verdict == "skip":
            # No run tonight, or nothing to alert about: not looked at again tonight.
            await asyncio.to_thread(self.store.tell, account, league, skip, Told(1))
            return None, None
        if verdict == "wait":
            return None, None
        advice = None if look.read is None else look.read.advice
        news = await self._followed_news(account, league, look.read, lines)
        if (lines or news.lines) and await self._done_playing(account, league, slate, advice):
            lines, news = [], News()
        only = not lines
        lines = _with_news(lines, news, look.read, advice)
        if not lines:
            await asyncio.to_thread(self.store.tell, account, league, mark, done)
            return None, None
        named = None if SAID in done.out else look.run
        if advice is not None and SAID not in done.out:
            # Kept for the Thursday to Saturday looks: a player of this answer is not news.
            done = replace(done, added=answer_adds(advice) | {p for p, _ in news.told})
        item = _Due(league, end, tuple(lines), done, told, follows=news.told, only_followed=only)
        return item, named

    async def _send_evening(self, account: int, due: list[_Due], run: datetime) -> None:
        due = _urgent_first(due)
        end = due[0].kickoff
        lines = _compose(due, await self._names(account), "More on your Waivers tab.")
        if any(SAID not in item.told.out and not item.only_followed for item in due):
            lines.append(UNSEEN)
        await self._remember(account, due, EVENING_MARK)
        follows = await self._tell_followed(account, due, lines)
        await self._deliver(
            account,
            due,
            {
                "title": "Waiver claims run tonight",
                "body": "\n".join(lines),
                "url": _open(due, "waivers"),
                "tag": f"evening-{int(end.timestamp())}-{int(self.clock().timestamp())}",
            },
            run,
            EVENING_MARK,
            follows,
        )

    async def _midweek(self, account: int, slate: Slate) -> None:
        """The Thursday to Saturday waiver message (issue #1882): in the evening window,
        each league is looked at once a day, and all whose first move is a player who can
        be added now and was in no waiver message of this week share one notification.
        Nothing new is silence. A league that can't be read is tried again at each check
        until the window ends, never says so and never holds up another. Reading stops at
        the evening message's time budget; a league not reached is still due."""
        now = self.clock()
        due: list[_Due] = []
        clock = asyncio.get_running_loop().time
        started, tried = clock(), 0
        for league in await self._playing(account, slate):
            reader = self.midweek_readers.get(league.platform)
            if not league.wants_waivers or reader is None:
                continue
            end = midweek_end(slate, now, league.zone)
            if end is None:
                continue
            mark = end.timestamp() + MIDWEEK_MARK
            told = await asyncio.to_thread(self.store.told, account, league, mark)
            if told.count:
                continue
            if tried and clock() - started > EVENING_READ_SECONDS:
                break
            tried += 1
            try:
                read = await reader(account, league, slate)
                advice = read.advice
                if read.failed or (advice is None and read.say):
                    continue  # unreadable, or ESPN not opened: silent, asked again
                lines: list[str] = []
                if advice is not None:
                    lines = midweek_lines(advice, await self._told_this_week(account, league, end))
                news = await self._followed_news(account, league, read, lines)
                if not lines and await self._evening_sent(account, league, end):
                    news = News()  # one message a league a day
                if (lines or news.lines) and await self._done_playing(
                    account, league, slate, advice
                ):
                    lines, news = [], News()
                if lines and read.note:
                    lines.append(read.note)
                lines = _with_news(lines, news, read, advice)
            except Exception:
                log.exception("phone alerts: a league's midweek waiver check failed")
                continue
            if lines and advice is not None:
                done = Told(1, checked=True, added=answer_adds(advice) | {p for p, _ in news.told})
                due.append(_Due(league, end, tuple(lines), done, told, follows=news.told))
            else:
                await asyncio.to_thread(
                    self.store.tell, account, league, mark, Told(1, checked=True)
                )
        if due:
            await self._send_midweek(account, due)

    async def _followed_news(
        self, account: int, league: League, read: WaiverRead | None, lines: list[str]
    ) -> News:
        """What to add about the followed players to a league's ``lines``; also forgets
        that one now on a team was told of. Never costs the message: a fault is logged."""
        if self.follows is None or read is None or read.pool is None or read.advice is None:
            return News()
        chopped = read.advice.guillotine
        if chopped is not None and (chopped.you_are_out or chopped.over):
            return News()
        key, store = self.follow_key(account), self.follows
        try:
            watched = await asyncio.to_thread(store.watched, key, league.platform, league.league_id)
            if not watched:
                return News()
            async with asyncio.timeout(READ_SECONDS):
                pool = await read.pool([p.player_id for p, told in watched if not told])
            moves = [m.add for m in read.advice.moves] + [s.add for s in read.advice.streams]
            named = moves_named([(p.player_id, player_name(p)) for p in moves], lines)
            news = followed_news(watched, pool, named, lambda at: short_clock(at, league.zone))
            if news.gone:
                await asyncio.to_thread(
                    store.set_told, key, league.platform, league.league_id, news.gone, False
                )
        except Exception:
            log.exception("phone alerts: a league's followed players weren't looked at")
            return News()
        return news

    async def _evening_sent(self, account: int, league: League, end: datetime) -> bool:
        """Whether the evening-before message has spoken of this league this evening."""
        at = end.timestamp() + EVENING_MARK
        return bool((await asyncio.to_thread(self.store.told, account, league, at)).added)

    async def _tell_followed(
        self, account: int, due: list[_Due], body: list[str]
    ) -> list[tuple[League, list[str]]]:
        """Mark the followed players ``body`` names as told, before it is sent (so a
        restart says nothing twice); one whose line was cut for room stays untold."""
        left = Counter(body)
        marked: list[tuple[League, list[str]]] = []
        for item in due:
            said = {line for _, line in item.follows if left[line]}
            left.subtract(said)
            players = [player for player, line in item.follows if line in said]
            if players and self.follows is not None:
                await self._set_followed(account, item.league, players, True)
                marked.append((item.league, players))
        return marked

    async def _set_followed(
        self, account: int, league: League, players: list[str], told: bool
    ) -> None:
        if self.follows is None:
            return
        try:
            await asyncio.to_thread(
                self.follows.set_told,
                self.follow_key(account),
                league.platform,
                league.league_id,
                players,
                told,
            )
        except Exception:
            log.exception("phone alerts: a followed player's record wasn't saved")

    async def _told_this_week(self, account: int, league: League, end: datetime) -> frozenset[str]:
        """The players this league's waiver messages have told of since Monday: the
        evening-before message's answer and the earlier Thursday to Saturday looks'."""
        told: set[str] = set()
        for evening in earlier_ends(end):
            for mark in (EVENING_MARK, MIDWEEK_MARK):
                at = evening.timestamp() + mark
                told |= (await asyncio.to_thread(self.store.told, account, league, at)).added
        return frozenset(told)

    async def _send_midweek(self, account: int, due: list[_Due]) -> None:
        due = _urgent_first(due)
        end = due[0].kickoff
        lines = _compose(due, await self._names(account), "More on your Waivers tab.")
        await self._remember(account, due, MIDWEEK_MARK)
        follows = await self._tell_followed(account, due, lines)
        await self._deliver(
            account,
            due,
            {
                "title": MIDWEEK_TITLE,
                "body": "\n".join(lines),
                "url": _open(due, "waivers"),
                "tag": f"midweek-{int(end.timestamp())}-{int(self.clock().timestamp())}",
            },
            end + MIDWEEK_LIVES,
            MIDWEEK_MARK,
            follows,
        )

    async def _done_playing(
        self, account: int, league: League, slate: Slate, advice: WaiverAdvice | None
    ) -> bool:
        """Whether this is the league's last week and the team has no game in it: knocked
        out with nobody to play, so no pickup helps it any more. Asked only when there are
        moves to send; a lineup that can't be read holds nothing back."""
        reader = self.readers.get(league.platform)
        if reader is None or advice is None or not advice.last_week:
            return False
        week = (await reader(account, league, slate)).week
        return week is not None and no_game(week)

    @staticmethod
    def _late_at(look: LateLook) -> float:
        return look.end.timestamp() + LATE_MARK

    async def _send_waivers(
        self, account: int, due: list[_Due], look: LateLook | None = None
    ) -> None:
        due = _urgent_first(due)
        kickoff = due[0].kickoff
        mark = WAIVER_MARK if look is None else LATE_MARK
        lines = _compose(due, await self._names(account), "More on your Waivers tab.")
        await self._remember(account, due, mark)
        await self._deliver(
            account,
            due,
            {
                "title": "Waivers before kickoff" if look is None else look.title,
                "body": "\n".join(lines),
                "url": _open(due, "waivers"),
                "tag": f"waivers-{int(kickoff.timestamp())}-{int(self.clock().timestamp())}",
            },
            kickoff,
            mark,
        )

    async def _noted(self, account: int, league: League, week: LineupWeek, slate: Slate) -> League:
        """``league`` with what this read says about it saved. For Yahoo nothing read is
        written down; only that a connection is working again."""
        if league.platform == "yahoo":
            self._heard(account, league, week)
            if league.warned != ENDED:
                return league
            league = replace(league, warned=0)
        else:
            teams = _nfl_teams(week)
            title = clean_title(
                week.league_name or (week.mine.label if league.platform == "espn" else "")
            )
            if (teams, slate.week, title or league.title) == (
                league.teams,
                league.week,
                league.title,
            ):
                return league
            league = replace(league, teams=teams, week=slate.week, title=title or league.title)
        await asyncio.to_thread(self.store.remember, account, league)
        return league

    def _heard(self, account: int, league: League, week: LineupWeek) -> None:
        """Keep a Yahoo league's name, to tell the account's leagues apart by."""
        name = clean_title(week.league_name)
        if name:
            self._yahoo_names[account, league.league_id] = name

    async def _league(self, account: int, league: League, read: Read, slate: Slate) -> list[_Due]:
        if read.last_week and read.last_week != league.last_week:
            league = replace(league, last_week=read.last_week)
            await asyncio.to_thread(self.store.remember, account, league)
        if read.ended:
            return self._ended(league, slate)
        if read.missing:
            return self._missing(league, slate, read.outdated)
        if read.week is None:
            return await self._unread(account, league, slate) if read.failed else []
        if read.week.best_ball:
            self._no_lineup.add((account, league.league_id))
        if read.week.out or no_game(read.week):
            self._no_game[account, league.league_id] = slate.week
        now = self.clock()
        league = await self._noted(account, league, read.week, slate)
        week = await self._worked(read.week, slate)
        advice = await asyncio.to_thread(advise, week)
        await self._keep_advice(account, league, week, advice, slate)
        out: list[_Due] = []
        due = due_kickoffs(slate, now)
        pickups: WaiverAdvice | None = None
        read_pickups = False
        # What was already sent for a nearby kickoff (4:05 and 4:25 PM, say): a swap that
        # spans both can only be made before the first, so it is pushed once, not each.
        sent: frozenset[str] = frozenset()
        for near in sorted(set(slate.kickoffs.values())):
            if not timedelta(0) < near - now <= SENT_SPAN:
                continue
            before = await asyncio.to_thread(self.store.told, account, league, near.timestamp())
            sent |= told_keys(before)
        for kickoff in due:
            at = kickoff.timestamp()
            told = await asyncio.to_thread(self.store.told, account, league, at)
            minutes = (kickoff - now).total_seconds() / 60.0
            if (
                not read_pickups
                and stuck_alert_due(week, advice, slate.kickoffs, kickoff, told)
                and self._may_look_late(account, league, at, told, advice)
            ):
                # Once for the league, and only when a message could name him.
                read_pickups = True
                pickups = await self._pickups(account, league, slate)
            alert = alert_for(
                week,
                advice,
                slate.kickoffs,
                kickoff,
                minutes,
                told,
                sent,
                remind=self.reminders and self._reads_now(league, read, told, now),
                pickups=pickups,
                site=PLATFORMS.get(league.platform, league.platform),
            )
            if alert is not None:
                sent |= told_keys(alert.told)
                lines = consolation(week, list(alert.lines))
                lines = [*lines, read.note] if read.note else lines
                lines = _locked_first(week, lines)
                out.append(
                    _Due(
                        league,
                        kickoff,
                        tuple(lines),
                        alert.told,
                        told,
                        reminder=alert.reminder_only,
                    )
                )
            elif not told.checked:
                seen = replace(told, checked=True)
                await asyncio.to_thread(self.store.tell, account, league, at, seen)
        return out

    def _may_look_late(
        self, account: int, league: League, at: float, told: Told, advice: Advice
    ) -> bool:
        """Whether the Waivers answer may be read, counting it once both alerts have gone."""
        if told.count < MAX_ALERTS:
            return True
        now = self.clock().timestamp()
        self._late_reads = {key: n for key, n in self._late_reads.items() if key[3] > now}
        ruled = frozenset(
            h.player
            for h in advice.holes
            if h.player and h.player not in told.out and h.reason.strip().lower() in RULED_OUT
        )
        key = (account, league.platform, league.league_id, at, ruled)
        looked = self._late_reads.get(key, 0)
        self._late_reads[key] = looked + 1
        return looked < LATE_PICKUP_READS

    async def _pickups(self, account: int, league: League, slate: Slate) -> WaiverAdvice | None:
        """The league's Waivers answer, asked for only when a spot has nobody on the bench
        to fill it (issue #943). All of an account's leagues share :data:`PICKUP_SECONDS`
        in a check, so slow reads can't use up the time to send; after that the rest get
        ``None``, as does a read that fails: the message then says what it said before."""
        reader = self.waiver_readers.get(league.platform)
        left = self._pickup_left.setdefault(account, PICKUP_SECONDS)
        if reader is None or left <= 0:
            return None
        started = time.monotonic()
        try:
            async with asyncio.timeout(left):
                return (await reader(account, league, slate)).advice
        except Exception:
            log.warning("phone alerts: a league's pickups weren't read")
            return None
        finally:
            self._pickup_left[account] = left - (time.monotonic() - started)

    @staticmethod
    def _reads_now(league: League, read: Read, told: Told, now: datetime) -> bool:
        """Whether the lineup was read as of now, so a change already made would show:
        Sleeper always; ESPN only when the extension's read is newer than the last message
        for this kickoff and at most :data:`ESPN_READ_MAX` old."""
        if league.platform == "sleeper":
            return True
        at = read.read_at
        return at is not None and at.timestamp() > told.last and now - at <= ESPN_READ_MAX

    def _missing(self, league: League, slate: Slate, outdated: bool) -> list[_Due]:
        """Once a week, before the first kickoff that matters: nothing was checked."""
        stamp = slate.season * 100 + slate.week
        if league.warned == stamp:
            return []
        for kickoff in due_kickoffs(slate, self.clock()):
            # Who played for this team last time says which kickoffs matter.
            if league.teams and not any(slate.kickoffs.get(t) == kickoff for t in league.teams):
                continue
            name = PLATFORMS.get(league.platform, league.platform)
            line = f"Couldn't check your {name} lineup, open the league on {name}."
            if outdated:
                line = (
                    f"Couldn't check your {name} lineup. Update the Handcuff extension, "
                    f"then open the league on {name}."
                )
            told = Told()
            return [_Due(replace(league, warned=stamp), kickoff, (line,), told, told, warned=True)]
        return []

    def _ended(self, league: League, slate: Slate) -> list[_Due]:
        """One "connect Yahoo again", before the first kickoff that comes."""
        kickoffs = due_kickoffs(slate, self.clock())
        if league.warned == ENDED or not kickoffs:
            return []
        told = Told()
        warned = replace(league, warned=ENDED)
        return [_Due(warned, kickoffs[0], (YAHOO_ENDED,), told, told, warned=True)]

    async def _unread(self, account: int, league: League, slate: Slate) -> list[_Due]:
        """One "couldn't check" for a kickoff that is close and was never looked at."""
        if (account, league.league_id) in self._no_lineup:
            return []
        if self._no_game.get((account, league.league_id)) == slate.week:
            return []
        if league.week == slate.week and not league.teams:
            return []  # read earlier this week: knocked out, or no players yet
        now = self.clock()
        out: list[_Due] = []
        for kickoff in due_kickoffs(slate, now):
            if kickoff - now > timedelta(minutes=UNCHECKED_MINUTES):
                continue
            # Another week's players say nothing about this week's kickoffs.
            mine = league.teams if league.week == slate.week else ()
            if mine and not any(slate.kickoffs.get(t) == kickoff for t in mine):
                continue
            told = await asyncio.to_thread(self.store.told, account, league, kickoff.timestamp())
            if told.checked or told.count:
                continue
            name = PLATFORMS.get(league.platform, league.platform)
            line = f"Couldn't check your {name} lineup. Look before kickoff."
            out.append(
                _Due(league, kickoff, (line,), Told(1, told.out, False, added=told.added), told)
            )
        return out

    async def _send(self, account: int, due: list[_Due]) -> None:
        """One notification for everything due at kickoffs, saved before it goes."""
        await self._remember(account, due)
        now = self.clock()
        first = min(due, key=lambda d: d.kickoff)
        when = kickoff_clock(first.kickoff, first.league.zone)
        due = _urgent_first(due)
        if all(item.reminder for item in due):
            title = f"Reminder: lineup by {when}"
        else:
            title = f"{'Fix' if _to_change(due) else 'Check'} your lineup by {when}"
        lines = _compose(due, await self._names(account), "More in your lineup.")
        tag = f"kickoff-{int(first.kickoff.timestamp())}-{int(now.timestamp())}"
        # One thread for one kickoff and the same leagues: a reminder, which names what is
        # still open of what was told, replaces the message it repeats on the phone.
        thread = self._thread(first.kickoff, due)
        if first.league.platform == "yahoo":
            # A Yahoo league is sent on its own (:meth:`_apart`), often within the same second
            # as the others: under one tag the phone would keep only the later message.
            tag += f"-{self.store.tag_of(first.league.platform, first.league.league_id)}"
        await self._deliver(
            account,
            due,
            {
                "title": title,
                "body": "\n".join(lines),
                "url": _lineup_link(due),
                "tag": tag,
                "thread": thread,
                **({"replaces": True} if all(item.reminder for item in due) else {}),
            },
            first.kickoff,
        )

    def _thread(self, kickoff: datetime, due: list[_Due]) -> str:
        """Names the messages about one kickoff and one set of leagues. Another set has
        another name, so a reminder never takes away lines it doesn't repeat."""
        leagues = sorted(
            self.store.tag_of(item.league.platform, item.league.league_id) for item in due
        )
        named = hashlib.sha256("+".join(leagues).encode()).hexdigest()[:12]
        return f"kickoff-{int(kickoff.timestamp())}-{named}"

    async def _remember(self, account: int, due: list[_Due], mark: float = 0.0) -> None:
        """Save what is about to be said (``mark``: see :data:`WAIVER_MARK`)."""
        for item in due:
            if item.warned:
                await asyncio.to_thread(self.store.remember, account, item.league)
            else:
                at = item.kickoff.timestamp() + mark
                await asyncio.to_thread(self.store.tell, account, item.league, at, item.told)

    async def _deliver(
        self,
        account: int,
        due: list[_Due],
        message: dict[str, object],
        until: datetime,
        mark: float = 0.0,
        follows: Sequence[tuple[League, list[str]]] = (),
    ) -> bool:
        """Send what was saved as said; it lives on the push service until ``until``,
        and the phone clears it after that.
        When nothing gets through it is left due again, and the answer is ``False``."""
        told = {**message, "until": int(until.timestamp())}
        payload = json.dumps(told, ensure_ascii=False).encode()
        ttl = max(60, int((until - self.clock()).total_seconds()))
        outcomes = []
        for device in await asyncio.to_thread(self.store.devices, account):
            outcome = await self.sender.send(device, payload, ttl=ttl)
            outcomes.append(outcome)
            if outcome is Delivery.GONE:
                await asyncio.to_thread(self.store.drop_gone, account, device.endpoint)
        await kept_messages.keep(
            self.store,
            account,
            told,
            sent=Delivery.SENT in outcomes,
            about=[
                f"{self.store.tag_of(x.league.platform, x.league.league_id)}:"
                f"{x.kickoff.timestamp() + mark}"
                for x in due
            ],
            yahoo=any(x.league.platform == "yahoo" for x in due),
        )
        if Delivery.SENT in outcomes and self.delivered is not None:
            await asyncio.to_thread(self.delivered, account)
        if outcomes and Delivery.SENT not in outcomes and Delivery.FAILED in outcomes:
            # Nothing got through: leave it due, so the next check tries again.
            for league, players in follows:
                await self._set_followed(account, league, players, False)
            for item in due:
                at = item.kickoff.timestamp() + mark
                if item.warned:
                    unwarned = replace(item.league, warned=0)
                    await asyncio.to_thread(self.store.remember, account, unwarned)
                else:
                    await asyncio.to_thread(self.store.tell, account, item.league, at, item.before)
            return False
        return True

    async def run(self) -> None:
        await asyncio.sleep(FIRST_DELAY_SECONDS)
        loop = asyncio.get_running_loop()
        while True:
            started = loop.time()
            try:
                await self.tick()
            except Exception:  # a bug or a slow run must not end the loop for the season
                log.exception("phone alerts: a run failed")
            except asyncio.CancelledError:
                me = asyncio.current_task()
                if me is None or me.cancelling():
                    raise  # the server is stopping
                log.exception("phone alerts: a run failed")  # somebody else's cancellation
            await asyncio.sleep(max(1.0, INTERVAL_SECONDS - (loop.time() - started)))


EASTERN_ZONE = "America/New_York"
"""Where a time is told when the person's zone isn't known."""


def in_zone(when: datetime, zone: str) -> tuple[datetime, str]:
    """``when`` in the person's time zone and the label to put after the time: none for a
    known zone; Eastern with " ET" when none is kept or it is unknown."""
    try:
        return when.astimezone(ZoneInfo(zone)), ""
    except (ZoneInfoNotFoundError, ValueError, KeyError, OSError):
        return when.astimezone(ZoneInfo(EASTERN_ZONE)), " ET"


def clock_text(local: datetime) -> str:
    """ "12:00 PM", "3:05 PM"."""
    return f"{local.hour % 12 or 12}:{local:%M} {'AM' if local.hour < 12 else 'PM'}"


def kickoff_clock(kickoff: datetime, zone: str) -> str:
    """ "12:00 PM" in the person's time zone; "12:00 PM ET" (Eastern) when none is kept or
    it is unknown. The title names the time, not the minutes left, because a message held
    by the push service for a phone out of signal arrives late and minutes would be stale."""
    local, label = in_zone(kickoff, zone)
    return f"{clock_text(local)}{label}"


def _evening_words(
    look: EveningLook, told: Told, slate: Slate, now: datetime
) -> tuple[str, list[str], Told]:
    """What to say for one league tonight and the record to keep: ``"skip"`` (nothing to
    alert about tonight), ``"wait"`` (the next check decides), or ``"go"`` with its lines
    (none: the league is settled without a message)."""
    read = look.read
    if read is None or (read.advice is None and not read.say):
        return "skip", [], told
    if read.say:
        # The one line, on a Tuesday, once a week; the moves follow a fresh read.
        if not is_tuesday(now) or not season_under_way(slate, now):
            return "skip", [], told
        if SAID in told.out:
            return "wait", [], told
        return "go", [read.say], Told(0, frozenset({SAID}), True)
    advice = read.advice
    if advice is None:
        return "wait", [], told
    lines = evening_lines(
        advice, defense=not finished_week(advice, slate), slate=slate, run=look.run
    )
    if lines and read.note:
        lines.append(read.note)
    return "go", lines, Told(1, checked=True)


def _with_news(
    lines: list[str], news: News, read: WaiverRead | None, advice: WaiverAdvice | None
) -> list[str]:
    """``lines`` with the followed players below the moves, above the age of the read. A
    message of followed players alone says first that pickups are locked, when they are."""
    if not news.lines or read is None:
        return lines
    moves = [ln for ln in lines if ln != read.note]
    if not moves and advice is not None and advice.over_roster is not None:
        moves = [PICKUPS_LOCKED]
    return [*moves, *news.lines, *([read.note] if read.note else [])]


def short_clock(when: datetime, zone: str) -> str:
    """ "Wed 3 AM" in the person's time zone, as :func:`kickoff_clock` labels it."""
    local, label = in_zone(when, zone)
    return f"{local:%a} {clock_text(local).replace(':00', '')}{label}"


def link_to(league: League, tab: str) -> str:
    """What a tap opens: the league's ``tab`` (clients/src/league/deep-link.ts)."""
    path = f"/app/league/#{tab}/{league.platform}/{quote(league.league_id, safe='')}"
    return f"{path}/{quote(league.username, safe='')}" if league.username else path


@contextlib.asynccontextmanager
async def running(loop: AlertLoop | None) -> AsyncIterator[None]:
    """Runs ``loop`` in the background while open (nothing if it is ``None``)."""
    if loop is None:
        yield
        return
    tasks = [asyncio.create_task(loop.run(), name="phone-alerts")]
    if loop.scores is not None:
        tasks.append(asyncio.create_task(loop.scores.run(), name="phone-alerts-scores"))
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task


def _stuck(advice: Advice) -> bool:
    """Whether a spot has nobody on the bench to fill it."""
    return any(hole.fix is None for hole in advice.holes)
