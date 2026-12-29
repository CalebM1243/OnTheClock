"""The evening-before waiver alert: when it is due and its words (docs/ALERTS.md). Pure.

It is a convenience, not a points gain: nothing was measured for it. It repeats what the
Waivers tab says at a moment when it can still be used, before the run where most claims
are decided (Wednesday 3 AM Eastern in 80% of 40 crawled 2025 Sleeper leagues).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import datetime, time, timedelta

from ontheclock.alerts_push.names import player_name
from ontheclock.alerts_push.night import waking
from ontheclock.alerts_push.order import only_after, span, stands
from ontheclock.alerts_push.words import PICKUPS_LOCKED, stop
from ontheclock.api.waivers import WaiverAdvice, WaiverMove, WaiverStream
from ontheclock.waivers.matchup import EASTERN, Slate

START = time(20, 0)
END = time(20, 30)
"""The window, Eastern, whatever the league's own zone."""
LEAD = timedelta(hours=2)
"""The window ends at least this long before the run, or it is the evening before."""
MOVES_NAMED = 2
OPEN_ESPN = "Open your league on ESPN before tonight's waivers."
UNSEEN = "Already put in your claims? We can't see them."
TUESDAY = 1
CLAIM = ("now", "claim")


def window_before(run: datetime) -> tuple[datetime, datetime]:
    """The 8:00 to 8:30 PM Eastern window of the last evening that ends at least
    :data:`LEAD` before ``run`` (the clocks changing doesn't move it)."""
    day = run.astimezone(EASTERN).date()
    while True:
        end = datetime.combine(day, END, tzinfo=EASTERN)
        if end + LEAD <= run:
            return datetime.combine(day, START, tzinfo=EASTERN), end
        day -= timedelta(days=1)


def tonight(now: datetime, zone: str = "") -> datetime | None:
    """The end of tonight's Eastern window when ``now`` is in it, else ``None``. For a
    person whose ``zone`` has that window in their night, "in it" is the half hour from
    9 PM their time before it (:func:`~ontheclock.alerts_push.night.waking`)."""
    today = now.astimezone(EASTERN).date()
    for day in (today, today + timedelta(days=1)):
        start = datetime.combine(day, START, tzinfo=EASTERN)
        end = datetime.combine(day, END, tzinfo=EASTERN)
        opens, closes = waking(start, end, zone)
        if opens <= now <= closes:
            return end
    return None


def is_due(now: datetime, run: datetime, zone: str = "") -> bool:
    """Whether ``run`` is the one this evening's window is for."""
    end = tonight(now, zone)
    return end is not None and window_before(run)[1] == end


def is_tuesday(now: datetime) -> bool:
    return now.astimezone(EASTERN).weekday() == TUESDAY


SHARE = 4
"""A run date counts as the league's main run only when at least one in this many of all
free players in the read have it (the main date is shared by most; a few recently dropped
players have the next day's)."""
SEASON_STARTED_WEEK = 2
UNDER_WAY_DAYS = 7


def season_under_way(slate: Slate, now: datetime) -> bool:
    """Whether a week of the season is being played: not before it (the file may already
    list next season's week 1) and the week's first kickoff is within a week."""
    ahead = [k for k in slate.kickoffs.values() if k >= now]
    soon = bool(ahead) and min(ahead) - now <= timedelta(days=UNDER_WAY_DAYS)
    return slate.week >= SEASON_STARTED_WEEK and soon


def midnight(now: datetime) -> datetime:
    """The end of the day, Eastern."""
    day = now.astimezone(EASTERN).date() + timedelta(days=1)
    return datetime.combine(day, time(0, 0), tzinfo=EASTERN)


def espn_run(dates: Iterable[int | None], now: datetime, free: int) -> datetime | None:
    """ESPN: the ``waiverProcessDate`` (epoch ms) still ahead that is shared by at least a
    quarter of all ``free`` players in the read (so the main run, not the next day's for a
    few recently dropped ones). A tie goes to the earlier."""
    ahead = Counter(
        d for d in dates if d is not None and d / 1000 > now.timestamp() and d < 4_102_444_800_000
    )
    if not ahead:
        return None
    best, count = max(ahead.items(), key=lambda pair: (pair[1], -pair[0]))
    if count * SHARE < free:
        return None
    return datetime.fromtimestamp(best / 1000, tz=EASTERN)


def _line(move: WaiverMove, last_week: bool = False) -> str:
    verb = "Add" if move.addable == "now" else "Claim"
    text = f"{verb} {player_name(move.add)}"
    if move.drop is not None:
        text += f", drop {player_name(move.drop)}"
    elif move.to_ir is not None:
        text += f", move {player_name(move.to_ir)} to IR"
    if move.bid is not None:
        text += f", bid ${move.bid}"
    start = ", from next week" if move.from_next_week else ""
    text = f"{text} (+{move.gain:.1f} {span(move, last_week)}{start})."
    note = only_after(move)
    return f"{text} {note}" if note else text


def _stream(swap: WaiverStream) -> str:
    verb = "add" if swap.addable == "now" else "claim"
    text = f"Defense this week: {verb} {player_name(swap.add)}"
    if swap.drop is not None:
        text += f", drop {player_name(swap.drop)}"
    elif swap.needs_drop:
        text += ", drop someone to make room"
    if swap.bid is not None:
        text += f", bid ${swap.bid}"
    return stop(text)


def evening_lines(
    advice: WaiverAdvice,
    *,
    defense: bool = True,
    slate: Slate | None = None,
    run: datetime | None = None,
) -> list[str]:
    """What to say about one league; empty unless at least one named line is a claim
    (everything addable now has no run to beat). A move whose player's game has started
    still counts: the run comes after those games. A defense that has to be claimed is
    named only if its team's game is after the ``run`` (``slate`` and ``run`` given)."""
    chopped = advice.guillotine
    if chopped is not None and (chopped.you_are_out or chopped.over):
        return []
    # A guillotine team is only told of players it can certainly add or claim.
    open_ = CLAIM if chopped is not None else (*CLAIM, "unknown")
    lines: list[str] = []
    claims = 0
    named: set[str] = set()
    for move in advice.moves[:MOVES_NAMED]:
        if move.addable not in open_ or not stands(move, named):
            break  # each move assumes those above it
        named.add(move.add.player_id)
        lines.append(_line(move, advice.last_week))
        claims += move.addable != "now"

    def plays_after(swap: WaiverStream) -> bool:
        if swap.addable == "now" or slate is None or run is None:
            return True
        kickoff = slate.kickoffs.get(swap.add.team or "")
        return kickoff is not None and kickoff > run

    swap = None
    if defense:
        swap = next((s for s in advice.streams if s.addable in open_ and plays_after(s)), None)
    if swap is not None:
        lines.append(_stream(swap))
        claims += swap.addable != "now"
    if not claims:
        return []
    if advice.ir_returns:
        lines.insert(0, f"First move {advice.ir_returns[0].player.name} out of IR.")
    if advice.over_roster is not None:
        lines.insert(0, PICKUPS_LOCKED)
    return lines


def finished_week(advice: WaiverAdvice, slate: Slate) -> bool:
    """The answer is for the week just played: every game has started."""
    return advice.week != slate.week
