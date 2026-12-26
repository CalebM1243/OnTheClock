"""Whether a league's lineup needs a phone alert for one kickoff, and its words
(docs/ALERTS.md). Pure: no I/O.

The answer is the Lineup tab's own (:func:`~ontheclock.lineups.advice.advise`), so the
two can't disagree. An alert is for what locks at the kickoff:

* a starter who is out, on a bye or projects nothing, or an empty seat that a player
  locking now can fill;
* from :data:`SWAPS_FROM_MINUTES` before, when the inactive lists are out: open changes
  with the man to start or to sit playing now, worth :data:`MIN_POINTS` or more together,
  once (also after an alert for a starter who is out);
* one reminder (a lineup read as of now, Sleeper or a fresh ESPN read: :func:`alert_for`
  with ``remind``), from
  :data:`REMIND_FROM_MINUTES` to :data:`LAST_MINUTES` before, for what an earlier alert
  named and a lineup read now still shows open.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from ontheclock.alerts_push.cover import cover_for
from ontheclock.alerts_push.names import A_PLAYER, player_name
from ontheclock.alerts_push.store import Told
from ontheclock.alerts_push.sunday import EARLIEST_KICKOFF
from ontheclock.alerts_push.words import NOBODY_TO_FILL, PICKUP, THEN_START, stop
from ontheclock.api.waivers import WaiverAdvice, WaiverMove
from ontheclock.lineups.advice import (
    BENCH_DEFENDERS_NAMED,
    DEFENDER_SEATS,
    Advice,
    Hole,
    Swap,
    defender_gaps,
    doesnt_rate_defenders,
)
from ontheclock.lineups.league import LineupWeek
from ontheclock.waivers.addable import SUNDAY
from ontheclock.waivers.matchup import EASTERN, MIN_GAMES, REGULAR_WEEKS

FIRST_MINUTES = 80
LAST_MINUTES = 10
SWAPS_FROM_MINUTES = 45
MIN_POINTS = 1.0
MAX_ALERTS = 2
"""Alerts (not the reminder) for one league and kickoff, but for one more about a starter
ruled out after them who can be replaced (:data:`RULED_OUT`, issue #1691)."""
RULED_OUT = frozenset({"out", "ir", "inactive"})
REMIND_FROM_MINUTES = 25
REMIND_AFTER_MINUTES = 15
"""The reminder needs the last alert to be at least this old."""
UNCHECKED_MINUTES = 20
"""A lineup not read by this long before its kickoff is reported as not checked."""
FIX = "fix:"
"""Prefix of the entries of :attr:`Told.out` that name the cover of a starter who is out,
told with his hole: the same change isn't sent again as a swap for another kickoff."""
SWAP = "swap:"
"""Prefix of the entries of :attr:`Told.out` that name a swap already sent, so the same
swap isn't pushed again for the next kickoff (a 4:05 and a 4:25 PM game, say)."""
_INJURY = {"ir": "on IR", "out": "out", "doubtful": "doubtful", "questionable": "questionable"}


def no_game(week: LineupWeek) -> bool:
    """A playoff week without a game that counts: a bye, or a knocked-out team nobody plays
    against (a third of the teams in a league's last week, in real 2025 leagues). There is
    no lineup message."""
    if week.playoffs is None:
        return False
    return week.playoffs.state == "bye" or (week.playoffs.state == "out" and week.opponent is None)


CONSOLATION = "Consolation game: "
"""Starts a knocked-out team's lineup message."""


def consolation(week: LineupWeek, lines: list[str]) -> list[str]:
    if not lines or week.playoffs is None or week.playoffs.state != "out":
        return lines
    return [CONSOLATION + lines[0], *lines[1:]]


def swap_key(swap: Swap) -> str:
    return f"{SWAP}{swap.start}>{swap.sit}"


def fix_key(swap: Swap) -> str:
    return f"{FIX}{swap.start}>{swap.sit}"


def told_keys(told: Told) -> frozenset[str]:
    """The swaps and covers already sent for the kickoff ``told`` is for."""
    return frozenset(key for key in told.out if key.startswith((SWAP, FIX)))


def swaps_told(told: Told) -> frozenset[str]:
    """The swaps already sent for the kickoff ``told`` is for."""
    return frozenset(key for key in told.out if key.startswith(SWAP))


@dataclass(frozen=True)
class Alert:
    lines: tuple[str, ...]
    told: Told
    """What to remember once it is sent."""
    reminder_only: bool = False
    """It holds nothing but a reminder."""


class _Week:
    def __init__(
        self,
        week: LineupWeek,
        kickoffs: Mapping[str, datetime],
        pickups: WaiverAdvice | None = None,
        now: datetime | None = None,
    ) -> None:
        self.week = week
        self.kickoffs = kickoffs
        self.pickups = pickups
        self.now = now
        self._named: set[str] = set()
        self.adds: dict[str, str] = {}
        """What :meth:`stuck` said, to the id of the player it named."""

    def stuck(self, hole: Hole) -> tuple[str, bool]:
        """What to say of a spot nobody on the bench can fill: the free player the Waivers
        tab lists for it, when he can be added now and his own game is still ahead
        (issue #943). Each player is named for one spot only. Also whether one is named."""
        line = NOBODY_TO_FILL
        move = cover_for(hole.slot, self.pickups, self._named, self._plays_after)
        if move is None:
            return f"{line}.", False
        self._named.add(move.add.player_id)
        text = stop(f"{line}{PICKUP}{player_name(move.add)}")
        self.adds[text] = move.add.player_id
        return text, True

    def _plays_after(self, move: WaiverMove) -> bool:
        """His own game is still ahead of ``now`` (not asked when no clock is given)."""
        if self.now is None:
            return True
        kickoff = self.kickoffs.get(move.add.team or "")
        return kickoff is not None and kickoff > self.now

    def unrated_seat(self, hole: Hole) -> bool:
        """A defender seat :meth:`defenders` speaks for, not the advice's holes."""
        return hole.slot in DEFENDER_SEATS and doesnt_rate_defenders(self.week)

    def defenders(self, site: str) -> list[tuple[str, datetime | None, str]]:
        """``(key, kickoff, line)`` for each defender the team starts who can't play and
        each empty defender seat (issue #1688). No kickoff: told at the first Sunday one.
        Nobody is called better than another: we don't rate them."""
        found: dict[str, tuple[str, datetime | None, str]] = {}
        for slot, player_id, why, bench in defender_gaps(self.week):
            who = self.week.defenders.get(player_id)
            own = None if who is None else self.kickoffs.get(who.team or "")
            if own is not None and self.now is not None and own <= self.now:
                continue
            if who is None:
                line = f"Your {slot.replace('_', ' ')} spot is empty."
            elif why == "on a bye":
                line = f"{who.name} is on a bye."
            else:
                line = f"{who.name} is {_INJURY.get(why.lower(), why)}."
            names = [
                f"{d.name} ({d.position})"
                for d in (self.week.defenders[p] for p in bench)
                if (k := self.kickoffs.get(d.team or "")) is not None
                and (self.now is None or k > self.now)
            ][:BENCH_DEFENDERS_NAMED]
            if names:
                line += f" On your bench: {', '.join(names)}."
            elif self.week.defenders:  # none read: nothing is known of the bench
                line += f" Pick up a defender on {site}."
            key = player_id or f"empty:{slot}"
            found[key] = (key, own, line)
        return list(found.values())

    def name(self, player_id: str) -> str:
        known = self.week.players.get(player_id)
        return A_PLAYER if known is None else player_name(known)

    def kickoff(self, player_id: str | None) -> datetime | None:
        known = None if player_id is None else self.week.players.get(player_id)
        return None if known is None or known.team is None else self.kickoffs.get(known.team)

    def on_bye(self, player_id: str) -> bool:
        """The schedule lists a whole regular week and his team is not in it. A short list
        (a cut-off file, or the playoffs) says nothing about byes."""
        known = self.week.players.get(player_id)
        return (
            known is not None
            and known.team is not None
            and known.team not in self.kickoffs
            and self.week.week in REGULAR_WEEKS
            and len(self.kickoffs) >= 2 * MIN_GAMES
        )

    def no_team(self, player_id: str) -> bool:
        """The lineup's own answer has him on no NFL team (released), whatever the
        schedule says."""
        known = self.week.players.get(player_id)
        return known is not None and known.team is None

    def trouble(self, hole: Hole) -> str:
        if hole.player is None:
            return f"Your {hole.slot.replace('_', ' ')} spot is empty."
        name = self.name(hole.player)
        name = name.capitalize() if name == A_PLAYER else name
        status = _INJURY.get(hole.reason.strip().lower())
        if status is not None:
            return f"{name} is {status}."
        if self.kickoff(hole.player) is None:
            if self.on_bye(hole.player):
                return f"{name} is on a bye."
            return f"{name} has no game this week."
        known = self.week.players.get(hole.player)
        if known is not None and known.chance == 0.0 and known.injury:
            return f"{name} can't play ({known.injury})."
        return f"{name} isn't projected to score."

    def swap(self, swap: Swap) -> str:
        start = self.name(swap.start or "")
        over = "" if swap.sit is None else f" over {self.name(swap.sit)}"
        return f"Start {start}{over} (+{swap.points:.1f}).{self.rain(swap)}"

    def rain(self, swap: Swap) -> str:
        """`` Rain forecast in Chicago.`` when the change moves a man counted for less
        for the rain, else nothing."""
        cities: list[str] = []
        for player_id in (swap.start, swap.sit):
            known = None if player_id is None else self.week.players.get(player_id)
            city = self.week.rain_in.get(known.team or "") if known is not None else None
            if known is not None and known.rain and city is not None and city not in cities:
                cities.append(city)
        return f" Rain forecast in {' and '.join(cities)}." if cities else ""


def _first_kickoff(kickoffs: Mapping[str, datetime]) -> datetime | None:
    """The first Sunday kickoff the Sunday waiver alert goes by (the week's first from
    :data:`~ontheclock.alerts_push.sunday.EARLIEST_KICKOFF`, Eastern), else the first on
    a Sunday at all: not Thursday night's, which comes before many people have set their
    Sunday spots."""
    sunday = [k for k in kickoffs.values() if k.astimezone(EASTERN).weekday() == SUNDAY]
    afternoon = [k for k in sunday if k.astimezone(EASTERN).time() >= EARLIEST_KICKOFF]
    return min(afternoon or sunday, default=None)


def _no_game_here(look: _Week, hole: Hole, kickoff: datetime) -> bool:
    """A spot with nobody on the bench to fill it that is empty in the set lineup, or whose
    starter is on a bye or has no NFL team, has no kickoff of its own: it is told at the
    first Sunday kickoff (issues #969, #1646), so once and early."""
    if hole.fix is not None or kickoff != _first_kickoff(look.kickoffs):
        return False
    return hole.player is None or look.on_bye(hole.player) or look.no_team(hole.player)


def stuck_alert_due(
    week: LineupWeek,
    advice: Advice,
    kickoffs: Mapping[str, datetime],
    kickoff: datetime,
    told: Told,
) -> bool:
    """Whether :func:`alert_for` could name a spot nobody on the bench can fill for this
    kickoff, so the Waivers answer is worth reading (issue #943): such a spot of a player
    locking now, not yet told, with an alert left to send."""
    if week.out or told.count > MAX_ALERTS:
        return False
    look = _Week(week, kickoffs)
    return any(
        hole.fix is None
        and not look.unrated_seat(hole)
        and (told.count < MAX_ALERTS or hole.reason.strip().lower() in RULED_OUT)
        and (look.kickoff(hole.player) == kickoff or _no_game_here(look, hole, kickoff))
        and (hole.player or f"empty:{hole.slot}") not in told.out
        for hole in advice.holes
    )


def alert_for(
    week: LineupWeek,
    advice: Advice,
    kickoffs: Mapping[str, datetime],
    kickoff: datetime,
    minutes: float,
    told: Told,
    sent: frozenset[str] = frozenset(),
    remind: bool = False,
    pickups: WaiverAdvice | None = None,
    site: str = "Sleeper",
) -> Alert | None:
    """The alert due now for ``kickoff``, ``minutes`` away, or ``None``. ``week`` is the
    one ``advice`` came from; ``kickoffs`` this week's, by team. ``sent``: swaps already
    sent for any other kickoff (:func:`told_keys`), which are not sent again. ``remind``:
    the reminder may be due (a lineup read as of now: Sleeper, or an ESPN read newer than
    the last message). ``pickups``: the league's Waivers answer, read only when a spot has
    nobody on the bench to fill it: its free player for the spot is named. ``site``: where
    the league is, for a defender seat nobody on the bench can fill."""
    if week.out or no_game(week):
        return None
    can_alert = told.count < MAX_ALERTS
    look = _Week(week, kickoffs, pickups, kickoff - timedelta(minutes=minutes))
    out, hole_of, fixable, later = _hole_lines(look, advice, kickoff)
    for key, own, line in look.defenders(site):
        if own == kickoff or (own is None and kickoff == _first_kickoff(kickoffs)):
            out[key], hole_of[key] = line, None
    late = _ruled_out_late(advice, out, fixable, told)
    locks = [
        s
        for s in (*later, *advice.changes)
        if kickoff in (look.kickoff(s.start), look.kickoff(s.sit))
    ]
    seen = sent | told.out
    swaps = [
        s
        for s in locks
        if swap_key(s) not in seen
        and fix_key(s) not in told.out
        # Told with his hole for another kickoff: held back only where it doesn't lock.
        and (fix_key(s) not in seen or _locks_at(look, None, s) == kickoff)
    ]
    open_ = minutes <= SWAPS_FROM_MINUTES and sum(s.points for s in swaps) >= MIN_POINTS - 1e-9
    # Swaps are sent once, also after an alert for a starter who is out.
    include = can_alert and open_ and not swaps_told(told)
    new = set(out) - told.out if can_alert else late
    again: list[str] = []
    if remind and not late and _remind_due(told, kickoff, minutes):
        # A change locks at the earlier of its two kickoffs: it is reminded there, once.
        mine = [key for key in out if key in told.out and key in fixable]
        mine = [key for key in mine if _locks_at(look, hole_of[key], fixable[key]) == kickoff]
        again = [out[key] for key in mine]
        covers = {(fixable[key].start, fixable[key].sit) for key in mine}
        held = [
            s
            for s in locks
            if swap_key(s) in told.out
            and _locks_at(look, None, s) == kickoff
            and (s.start, s.sit) not in covers
        ]
        if again or sum(s.points for s in held) >= MIN_POINTS - 1e-9:
            again += [look.swap(s) for s in held]
        else:
            again = []
    if not new and not include and not again:
        return None
    lines = [out[key] for key in out if key in new or (told.count == 0 and can_alert)]
    if include:
        lines += [look.swap(s) for s in swaps]
    named = {swap_key(s) for s in swaps} if include else set()
    named |= {fix_key(f) for f in fixable.values()}
    count = told.count + (1 if lines else 0)
    lines += again
    last = kickoff.timestamp() - minutes * 60.0
    added = told.added | {i for text, i in look.adds.items() if any(text in x for x in lines)}
    record = Told(
        count, told.out | set(out) | named, True, last, told.reminded or bool(again), added
    )
    return Alert(tuple(lines), record, reminder_only=bool(again) and count == told.count)


def _ruled_out_late(
    advice: Advice, out: dict[str, str], fixable: dict[str, Swap], told: Told
) -> set[str]:
    """Once both alerts have gone, the keys of ``out`` still worth one more: a starter who
    has since been ruled out and can be replaced. Never after that third message."""
    if told.count != MAX_ALERTS:
        return set()
    ruled = {h.player for h in advice.holes if h.reason.strip().lower() in RULED_OUT}
    found = {
        key for key, line in out.items() if key in ruled and (key in fixable or PICKUP in line)
    }
    return found - told.out


def _hole_lines(
    look: _Week, advice: Advice, kickoff: datetime
) -> tuple[dict[str, str], dict[str, str | None], dict[str, Swap], list[Swap]]:
    """The line for each hole due at ``kickoff`` (by key), who it is for, the change that
    fixes it, and the fixes for later holes whose replacement locks now."""
    out: dict[str, str] = {}
    hole_of: dict[str, str | None] = {}
    fixable: dict[str, Swap] = {}
    later: list[Swap] = []
    for hole in advice.holes:
        if look.unrated_seat(hole):
            continue
        start = None if hole.fix is None else hole.fix.start
        fix_now = look.kickoff(start) == kickoff
        own = look.kickoff(hole.player)
        no_game = _no_game_here(look, hole, kickoff)
        if own == kickoff or (own is None and fix_now) or no_game:
            line = look.trouble(hole)
            if hole.fix is None or start is None:
                text, has_cover = look.stuck(hole)
                if no_game and not has_cover:
                    continue  # nobody legal can fill it: nothing to say
                line += f" {text}"
            else:
                line += f"{THEN_START}{look.name(start)} (+{hole.fix.points:.1f})."
            key = hole.player or f"empty:{hole.slot}"
            # Two empty spots of one kind share a key: keep both lines.
            out[key] = f"{out[key]} {line}" if key in out else line
            hole_of[key] = hole.player
            if hole.fix is not None and start is not None:
                fixable[key] = hole.fix
        elif fix_now and hole.fix is not None:
            # The starter plays later, but the man to take his place locks now.
            later.append(hole.fix)
    return out, hole_of, fixable, later


def _locks_at(look: _Week, own: str | None, swap: Swap) -> datetime | None:
    """When a change locks: the earlier kickoff of the men it moves."""
    times = [t for t in (look.kickoff(own), look.kickoff(swap.start), look.kickoff(swap.sit)) if t]
    return min(times) if times else None


def _remind_due(told: Told, kickoff: datetime, minutes: float) -> bool:
    """Whether the reminder's time has come: an alert was sent at least
    :data:`REMIND_AFTER_MINUTES` ago, and none is yet. A record without the time of the
    last alert (an earlier version's) gets no reminder."""
    if told.reminded or told.count == 0 or told.last <= 0.0:
        return False
    if not LAST_MINUTES <= minutes <= REMIND_FROM_MINUTES:
        return False
    age = (kickoff.timestamp() - minutes * 60.0 - told.last) / 60.0
    return age >= REMIND_AFTER_MINUTES - 1e-9


SATURDAY_TITLE = "Fix your Sunday lineup"


def saturday_lines(
    week: LineupWeek,
    advice: Advice,
    kickoffs: Mapping[str, datetime],
    said: Collection[str] = (),
    pickups: WaiverAdvice | None = None,
    now: datetime | None = None,
    site: str = "Sleeper",
) -> list[str]:
    """Every open change on the Lineup tab, whatever its kickoff (players whose game has
    started are already locked in ``advice``). ``said``: lines a kickoff alert just told
    for this league, left out before deciding anything. Empty when there is nothing
    left to do: a hole nobody on the bench can fill is named only beside something that
    can be done, which includes a free player named for it (``pickups``, issue #943;
    ``now``: his game must still be ahead)."""
    if week.out or no_game(week):
        return []
    look = _Week(week, kickoffs, pickups, now)
    done: list[str] = []
    stuck: list[str] = []
    for hole in advice.holes:
        if look.unrated_seat(hole):
            continue
        line = look.trouble(hole)
        start = None if hole.fix is None else hole.fix.start
        if hole.fix is None or start is None:
            text, named = look.stuck(hole)
            (done if named else stuck).append(f"{line} {text}")
        else:
            done.append(f"{line}{THEN_START}{look.name(start)} (+{hole.fix.points:.1f}).")
    done += [look.swap(s) for s in advice.changes]
    done += [line for _, _, line in look.defenders(site)]
    done = [x for x in done if x not in said]
    stuck = [x for x in stuck if x not in said]
    return [*done, *stuck] if done else []
