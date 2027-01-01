"""A league's newest moves, newest first: who was added, dropped and traded (issue #2045).

Read-only and pure. Sleeper gives every move a time and a status; only completed ones
are taken (a lost claim or a refused trade changed no roster). ESPN's kept history has
each move's week, and its time where the extension sends one.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from ontheclock.transactions.espn import HistoryMove
from ontheclock.transactions.report import CardPlayer

MAX_MOVES = 60
UNKNOWN_PLAYER = "Unknown player"

About = Callable[[str], CardPlayer]
"""A player id -> who he is."""


class ActivityKind(StrEnum):
    TRADE = "trade"
    CLAIM = "claim"
    FREE_AGENT = "free_agent"
    DROP = "drop"
    COMMISSIONER = "commissioner"


@dataclass(frozen=True)
class TradedPick:
    season: str
    round: int
    from_team: int
    """The team whose pick it was to begin with."""


@dataclass(frozen=True)
class ActivitySide:
    team: int
    gets: tuple[CardPlayer, ...] = ()
    gives: tuple[CardPlayer, ...] = ()
    picks: tuple[TradedPick, ...] = ()
    """Draft picks this team got (trades only)."""
    money: int = 0
    """Waiver money this team got (trades only)."""


@dataclass(frozen=True)
class Activity:
    kind: ActivityKind
    week: int
    sides: tuple[ActivitySide, ...]
    at_ms: int | None = None
    """When it went through, in Unix milliseconds; None where the site gives no time."""
    paid: int | None = None
    """What a waiver claim cost, in a league that bids."""


def _whole(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _team(value: Any) -> int | None:
    number = _whole(value)
    return number if number is not None and number > 0 else None


def _moved(raw: Any) -> dict[str, int]:
    """Sleeper's ``adds``/``drops``: player id -> roster id."""
    if not isinstance(raw, dict):
        return {}
    return {str(p): team for p, to in raw.items() if (team := _team(to)) is not None}


def _rows(raw: Any) -> list[Mapping[str, Any]]:
    return [x for x in raw if isinstance(x, dict)] if isinstance(raw, list) else []


def _picks_to(raw: Any, team: int) -> tuple[TradedPick, ...]:
    found = []
    for pick in _rows(raw):
        round_, original = _whole(pick.get("round")), _team(pick.get("roster_id"))
        if _team(pick.get("owner_id")) != team or _team(pick.get("previous_owner_id")) == team:
            continue
        if round_ is not None and original is not None:
            found.append(TradedPick(str(pick.get("season") or ""), round_, original))
    return tuple(sorted(found, key=lambda p: (p.season, p.round, p.from_team)))


def _money_to(raw: Any, team: int) -> int:
    return sum(
        amount
        for row in _rows(raw)
        if _team(row.get("receiver")) == team and (amount := _whole(row.get("amount"))) is not None
    )


def _sides(item: Mapping[str, Any], about: About) -> tuple[ActivitySide, ...]:
    adds, drops = _moved(item.get("adds")), _moved(item.get("drops"))
    teams = {*adds.values(), *drops.values()}
    trade = item.get("type") == "trade"
    if trade:  # a side that only got picks or money moved no player
        ids = item.get("roster_ids")
        teams |= {t for x in (ids if isinstance(ids, list) else []) if (t := _team(x))}
    return tuple(
        ActivitySide(
            team,
            tuple(about(p) for p, to in adds.items() if to == team),
            tuple(about(p) for p, of in drops.items() if of == team),
            _picks_to(item.get("draft_picks"), team) if trade else (),
            _money_to(item.get("waiver_budget"), team) if trade else 0,
        )
        for team in sorted(teams)
    )


def _kind(item: Mapping[str, Any]) -> ActivityKind | None:
    kind = item.get("type")
    if kind == "trade":
        return ActivityKind.TRADE
    if kind == "commissioner":
        return ActivityKind.COMMISSIONER
    if kind not in ("waiver", "free_agent"):
        return None
    if not _moved(item.get("adds")):
        return ActivityKind.DROP
    return ActivityKind.CLAIM if kind == "waiver" else ActivityKind.FREE_AGENT


def _sleeper_move(item: Mapping[str, Any], week: int, about: About, bids: bool) -> Activity | None:
    kind = _kind(item)
    if kind is None or item.get("status") != "complete":
        return None
    sides = _sides(item, about)
    if not sides:
        return None
    paid = None
    settings = item.get("settings")
    if bids and kind is ActivityKind.CLAIM and isinstance(settings, dict):
        paid = _whole(settings.get("waiver_bid"))
    at = _whole(item.get("status_updated")) or _whole(item.get("created"))
    return Activity(kind, week, sides, at, paid)


def sleeper_moves(
    weeks: Mapping[int, Any], about: About, *, bids: bool, every: bool = False
) -> tuple[Activity, ...]:
    """``weeks``: week number -> that week's ``transactions`` payload. ``bids``: whether
    the league's waivers go to the highest bid, so that a claim has a price. ``every``:
    keep all of them, not only the newest :data:`MAX_MOVES`."""
    found: list[tuple[tuple[int, int, str], Activity]] = []
    for week, payload in weeks.items():
        for item in _rows(payload):
            move = _sleeper_move(item, week, about, bids)
            if move is not None:
                # Claims run together share a time: the id keeps their order the same.
                key = (move.at_ms or 0, week, str(item.get("transaction_id") or ""))
                found.append((key, move))
    found.sort(key=lambda row: row[0], reverse=True)
    return tuple(move for _, move in found[: None if every else MAX_MOVES])


def newest(*groups: Sequence[Activity]) -> tuple[Activity, ...]:
    """Lists of moves as one, newest first, and only so many."""
    together = [move for group in groups for move in group]
    together.sort(key=lambda m: (m.at_ms or 0, m.week), reverse=True)
    return tuple(together[:MAX_MOVES])


def _espn_move(move: HistoryMove, about: About) -> Activity:
    sides = tuple(
        ActivitySide(
            side.team,
            tuple(about(str(p)) for p in side.gets),
            tuple(about(str(p)) for p in side.gives),
        )
        for side in move.sides
    )
    if move.kind == "trade":
        kind = ActivityKind.TRADE
    elif not any(side.gets for side in sides):
        kind = ActivityKind.DROP
    else:
        kind = ActivityKind.CLAIM if move.kind == "waiver" else ActivityKind.FREE_AGENT
    return Activity(kind, move.week, sides, move.at)


def espn_moves(moves: Sequence[HistoryMove], about: About) -> tuple[Activity, ...]:
    """The kept history's moves, newest week first, and by time within a week. Where
    there is no time (an older extension), ESPN lists a week's moves as they came, so
    the later of the list goes first."""
    newest = sorted(reversed(moves), key=lambda m: (m.week, m.at or 0), reverse=True)
    return tuple(_espn_move(move, about) for move in newest[:MAX_MOVES])
