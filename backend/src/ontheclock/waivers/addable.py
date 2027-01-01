"""Whether a free player can be added now, or only claimed (docs/WAIVERS.md, "Who can be
added now"). Pure: no I/O.

Everyone who is on no roster is "free" to the helper, but before a waiver run some of
them can't simply be added. This says which, from what each platform tells:

* **Sleeper**: from the league's settings, the kickoffs and this and last week's
  transactions.
* **ESPN**: from each player's own ``status`` and ``waiverProcessDate``; ESPN's rule is
  not rebuilt here.

When it can't be told, the answer is :attr:`Add.UNKNOWN`, never a guess.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from ontheclock.waivers.matchup import EASTERN, WeekLines

PACIFIC = ZoneInfo("America/Los_Angeles")
"""Sleeper's ``daily_waivers_hour`` is read in this zone: its default, 0, is the 3 AM
Eastern run that leagues were seen to have (:mod:`ontheclock.waivers.news`)."""
JUST_ADDED = timedelta(hours=24)
"""A player dropped this soon after being added as a free agent goes straight back to
free agency."""
SUNDAY = 6
MONDAY = 0
SUNDAY_LOOK = time(12, 0)
"""When the page says to look again on Sunday, Eastern (11 AM Central)."""


class Add(StrEnum):
    NOW = "now"
    CLAIM = "claim"
    """On waivers: put in a claim."""
    NO = "no"
    """The league's daily waivers lock adds today."""
    UNKNOWN = "unknown"


class _Day(StrEnum):
    """A digit of Sleeper's ``daily_waivers_days``."""

    FREE = "0"
    WAIVERS = "1"
    LOCKED = "2"
    RUN_THEN_FREE = "3"


def day_digit(days: int, weekday: int) -> int:
    """``daily_waivers_days`` is seven base-4 digits, Monday first (``weekday``: Monday
    = 0), so Sunday is ``days % 4``. Sleeper doesn't document it: worked out from 516
    crawled leagues (issue #719)."""
    return (days >> 2 * (6 - weekday)) & 3


@dataclass(frozen=True)
class _Rules:
    run_day: int
    run_hour: int
    clear: timedelta
    daily_days: int | None
    """Set only when the league has daily waivers."""


def _whole(value: float | None, low: int, high: int) -> int | None:
    if value is None or value != int(value) or not low <= value <= high:
        return None
    return int(value)


def _rules(settings: Mapping[str, float]) -> _Rules | None:
    """``None`` when a setting needed is missing or odd."""
    run_day = _whole(settings.get("waiver_day_of_week"), 0, 6)
    clear = _whole(settings.get("waiver_clear_days"), 0, 30)
    if run_day is None or clear is None:
        return None
    days, hour = None, 0
    if settings.get("daily_waivers"):
        # Weekly leagues may keep a left-over hour: it counts for daily ones only.
        days = _whole(settings.get("daily_waivers_days"), 0, 4**7 - 1)
        at = _whole(settings.get("daily_waivers_hour", 0), 0, 23)
        if days is None or at is None:
            return None
        hour = at
    return _Rules(run_day, hour, timedelta(days=clear), days)


def last_run(now: datetime, day: int, hour: int) -> datetime:
    """The league's last weekly waiver run at or before ``now``."""
    local = now.astimezone(PACIFIC)
    date = local.date() - timedelta(days=(local.weekday() - day) % 7)
    run = datetime.combine(date, time(hour), tzinfo=PACIFIC)
    if run > now:
        run = datetime.combine(date - timedelta(days=7), time(hour), tzinfo=PACIFIC)
    return run


def run_schedule(settings: Mapping[str, float]) -> tuple[int, int] | None:
    """The league's weekly waiver run as ``(weekday, hour in Pacific)``, Monday = 0:
    ``None`` when a setting needed is missing or odd, never a guess."""
    rules = _rules(settings)
    return None if rules is None else (rules.run_day, rules.run_hour)


def next_run(now: datetime, day: int, hour: int) -> datetime:
    """The league's next weekly waiver run after ``now``."""
    return last_run(now, day, hour) + timedelta(days=7)


def _stamp(value: object) -> datetime | None:
    """Epoch milliseconds as a time."""
    if type(value) is not int or not 0 < value < 32_503_680_000_000:
        return None
    return datetime.fromtimestamp(value / 1000, UTC)


def _rostered(side: object) -> list[tuple[str, int]]:
    """A move's adds or drops as (player, roster number); one whose roster isn't a whole
    number is skipped, so odd data never fails the page (issue #847)."""
    if not isinstance(side, dict):
        return []
    return [
        (str(player), roster)
        for player, roster in side.items()
        if isinstance(roster, int) and not isinstance(roster, bool)
    ]


def _recent_drops(transactions: Sequence[object]) -> dict[str, datetime]:
    """When each player was last dropped to waivers. One dropped within a day of being
    added as a free agent isn't listed."""
    moves: list[tuple[datetime, Mapping[str, object]]] = []
    for move in transactions:
        if isinstance(move, dict) and move.get("status") == "complete":
            at = _stamp(move.get("status_updated"))
            if at is not None:
                moves.append((at, move))
    added: dict[tuple[str, int], datetime] = {}
    dropped: dict[str, datetime] = {}
    for at, move in sorted(moves, key=lambda m: m[0]):
        drops = move.get("drops")
        for player, roster in _rostered(drops):
            since = added.pop((player, roster), None)
            if since is not None and at - since <= JUST_ADDED:
                dropped.pop(player, None)
            else:
                dropped[player] = at
        adds = move.get("adds")
        for player, roster in _rostered(adds):
            if move.get("type") == "free_agent":
                added[(player, roster)] = at
            else:
                added.pop((player, roster), None)
    return dropped


def _played_since(
    team: str | None, weeks: Sequence[WeekLines], since: datetime, now: datetime
) -> bool:
    """Whether a game of ``team`` in ``weeks`` kicked off after ``since``."""
    if team is None:
        return False
    games = (lines.games.get(team) for lines in weeks)
    return any(g is not None and since < g.kickoff <= now for g in games)


def _locked_since(
    team: str | None, weeks: Sequence[WeekLines], since: datetime, now: datetime
) -> bool:
    """Whether Sleeper put ``team``'s players on waivers after ``since``: at their own
    kickoff, and at the week's last one for those with no game that week."""
    for lines in weeks:
        game = None if team is None else lines.games.get(team)
        if game is not None:
            kickoff: datetime | None = game.kickoff
        else:
            kickoff = max((g.kickoff for g in lines.games.values()), default=None)
        if kickoff is not None and since < kickoff <= now:
            return True
    return False


WEEK_TURNED = timedelta(hours=12)
"""After a week's first kickoff, no move is filed under the week before any more (Sleeper
turns the week over days earlier)."""


def moves_matter(settings: Mapping[str, float], weeks: Sequence[WeekLines] | None) -> bool:
    """Whether :func:`sleeper_addable` looks at the league's transactions at all."""
    return settings.get("disable_adds") != 1 and weeks is not None and _rules(settings) is not None


def last_week_moves_matter(
    settings: Mapping[str, float], this: WeekLines | None, now: datetime
) -> bool:
    """Whether a player dropped in the week before ``this`` can still be on waivers for it.
    By Sunday he can't in most leagues, and the week's moves need no reading."""
    rules = _rules(settings)
    first = min((g.kickoff for g in this.games.values()), default=None) if this else None
    return rules is None or first is None or now < first + WEEK_TURNED + rules.clear


def last_week_adds_matter(
    settings: Mapping[str, float], this: WeekLines | None, moves: Sequence[object], now: datetime
) -> bool:
    """With :func:`last_week_moves_matter` false: whether one of this week's drops may be of
    someone added late last week (:data:`JUST_ADDED`: he doesn't go on waivers)."""
    rules = _rules(settings)
    first = min((g.kickoff for g in this.games.values()), default=None) if this else None
    if rules is None or first is None:
        return True
    return any(
        now < at + rules.clear and at <= first + WEEK_TURNED + JUST_ADDED
        for at in _recent_drops(moves).values()
    )


def sleeper_addable(
    free: Iterable[str],
    teams: Mapping[str, str | None],
    settings: Mapping[str, float],
    transactions: Sequence[object] | None,
    weeks: Sequence[WeekLines] | None,
    now: datetime,
) -> dict[str, Add]:
    """For each of ``free`` (player ids). ``teams``: their NFL teams. ``settings``: the
    league's. ``transactions``: this week's and last week's, as Sleeper sends them
    (``None``: unreadable). ``weeks``: last week's and this week's games (``None``: the
    schedule isn't known)."""
    players = list(free)
    if settings.get("disable_adds") == 1:
        return dict.fromkeys(players, Add.NO)
    if weeks is None:
        return dict.fromkeys(players, Add.UNKNOWN)
    rules = _rules(settings)
    if rules is None:
        # A game since a week ago at most may have put him on waivers; one that has
        # started this week certainly has.
        this = weeks[-1:]
        start = now - timedelta(days=4)
        return {
            p: Add.CLAIM if _locked_since(teams.get(p), this, start, now) else Add.UNKNOWN
            for p in players
        }
    run = last_run(now, rules.run_day, rules.run_hour)
    today: str | None = None
    if rules.daily_days is not None:
        # The day turns over at midnight Pacific.
        local = now.astimezone(PACIFIC)
        today = str(day_digit(rules.daily_days, local.weekday()))
        if today == _Day.RUN_THEN_FREE:
            todays = datetime.combine(local.date(), time(rules.run_hour), tzinfo=PACIFIC)
            if now < todays:
                today = _Day.WAIVERS
    dropped = None if transactions is None else _recent_drops(transactions)

    def state(player: str) -> Add:
        if today == _Day.LOCKED:
            return Add.NO
        if today == _Day.WAIVERS or _locked_since(teams.get(player), weeks, run, now):
            return Add.CLAIM
        if dropped is None:
            return Add.UNKNOWN
        at = dropped.get(player)
        return Add.CLAIM if at is not None and now < at + rules.clear else Add.NOW

    return {p: state(p) for p in players}


def sleeper_claim_runs(
    teams: Mapping[str, str | None],
    settings: Mapping[str, float],
    transactions: Sequence[object] | None,
    weeks: Sequence[WeekLines] | None,
    now: datetime,
) -> dict[str, datetime]:
    """When a claim for each of ``teams`` (player id -> NFL team) runs, for the players
    where that is sure: put on waivers by a game in a league with one waiver run a week.
    Left out: daily waivers (Sleeper doesn't say which days run), and a player dropped so
    lately that he is still held back when the week's run comes."""
    rules = _rules(settings)
    if rules is None or rules.daily_days is not None or transactions is None or weeks is None:
        return {}
    last = last_run(now, rules.run_day, rules.run_hour)
    run = next_run(now, rules.run_day, rules.run_hour)
    dropped = _recent_drops(transactions)
    return {
        player: run
        for player, team in teams.items()
        if _locked_since(team, weeks, last, now)
        and (player not in dropped or dropped[player] + rules.clear <= run)
    }


def espn_claim_runs(
    free: Mapping[str, tuple[str | None, int | None]], now: datetime
) -> dict[str, datetime]:
    """The same from ESPN's own ``status`` and ``waiverProcessDate`` for each player."""
    stamps = {p: _stamp(at) for p, (status, at) in free.items() if status == "WAIVERS"}
    return {p: run for p, run in stamps.items() if run is not None and run > now}


def espn_addable(
    free: Mapping[str, tuple[str | None, int | None, str | None]],
    read_at: datetime,
    now: datetime,
    games: WeekLines | None,
) -> dict[str, Add]:
    """``free``: player id -> ESPN's ``status``, ``waiverProcessDate`` (epoch ms) and
    NFL team, as read at ``read_at``. ``status`` is ``None`` from an older extension."""

    def state(status: str | None, process: int | None, team: str | None) -> Add:
        if status == "WAIVERS":
            run = _stamp(process)
            if run is None or not read_at < run <= now:
                return Add.CLAIM
        elif status != "FREEAGENT":
            return Add.UNKNOWN
        # His game started after the read: ESPN may have moved him since. That holds for
        # one whose waiver run has passed too (issue #847).
        if games is not None and _played_since(team, [games], read_at, now):
            return Add.UNKNOWN
        return Add.NOW

    return {player: state(*facts) for player, facts in free.items()}


def add_now_first(now: datetime, games: WeekLines | None) -> bool:
    """Whether it is Sunday or Monday (Eastern) with a game still to kick off today: then
    those who can be added now come first (a claim runs after the games, so it is worth
    nothing this week)."""
    if games is None:
        return False
    today = now.astimezone(EASTERN)
    return today.weekday() in (SUNDAY, MONDAY) and any(
        g.kickoff > now and g.kickoff.astimezone(EASTERN).date() == today.date()
        for g in games.games.values()
    )


def sunday_played(now: datetime, games: WeekLines | None) -> bool:
    """Whether a Sunday game of this week has kicked off. From then until the week turns,
    a claim runs after the games."""
    return games is not None and any(
        g.kickoff <= now and g.kickoff.astimezone(EASTERN).weekday() == SUNDAY
        for g in games.games.values()
    )


def look_again(now: datetime, games: WeekLines | None = None) -> datetime | None:
    """From Wednesday to Saturday (Eastern), the coming Sunday's time to look again.
    ``games``: the advised week's; then only when one is played that Sunday (the week
    before the opener has none). ``None``: no readable schedule, the weekday decides."""
    today = now.astimezone(EASTERN)
    if not 2 <= today.weekday() <= 5:
        return None
    sunday = today.date() + timedelta(days=SUNDAY - today.weekday())
    if games is not None and not any(
        g.kickoff.astimezone(EASTERN).date() == sunday for g in games.games.values()
    ):
        return None
    return datetime.combine(sunday, SUNDAY_LOOK, tzinfo=EASTERN)
