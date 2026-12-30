"""A person's own calls on players (#3111): how many games one will miss, and how good he
is when he plays.

An opinion, never a forecast of ours. It changes one season's projected points before the
players are valued, so all that follows (value over the man still to be had, tiers, bargain
or overpriced, the most to bid) agrees with itself. Only the Board and the cheat sheet of
the person who made it count it. Pure: storage is :mod:`ontheclock.board.notes`, the routes
:mod:`ontheclock.api.own_calls`.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import date
from typing import Literal

from pydantic import Field, ValidationError

from ontheclock.domain.models import DomainModel
from ontheclock.sessions.advice import draft_season, season_started
from ontheclock.valuation.findings import Finding
from ontheclock.valuation.value import Baseline

GAMES = 17
"""Games a club plays: what a listed season's points are for."""
MAX_CALLS = 40
"""The most players one account can have a call on."""

Better = Literal["much_worse", "worse", "same", "better", "much_better"]
TIMES: Mapping[Better, float] = {
    "much_worse": 0.8,
    "worse": 0.9,
    "same": 1.0,
    "better": 1.1,
    "much_better": 1.2,
}
"""Points a game, as a multiple of the listed ones."""


class CallLimitError(ValueError):
    """The account has as many calls as it may."""


class Call(DomainModel):
    misses: int = Field(default=0, ge=0, le=GAMES)
    """Games he will miss."""
    better: Better = "same"
    """How good he is when he plays, against his listed number."""

    @property
    def says_nothing(self) -> bool:
        return self.misses == 0 and self.better == "same"

    def points(self, listed: float) -> float:
        return listed * TIMES[self.better] * (GAMES - self.misses) / GAMES


class SeasonCalls(DomainModel):
    """One account's calls, as kept: they belong to one season."""

    season: str
    calls: dict[str, Call] = Field(default_factory=dict)
    """By player id, the newest last."""


def read(text: str | None) -> SeasonCalls | None:
    """What is kept; ``None`` for nothing, and for something unreadable."""
    if text is None:
        return None
    try:
        return SeasonCalls.model_validate_json(text)
    except ValidationError:
        return None


def changed(kept: SeasonCalls | None, season: str, player: str, call: Call) -> SeasonCalls:
    """The calls with this one set; one that says nothing is taken away. Another season's
    are left behind."""
    calls = dict(kept.calls) if kept is not None and kept.season == season else {}
    calls.pop(player, None)
    if not call.says_nothing:
        if len(calls) >= MAX_CALLS:
            raise CallLimitError(f"at most {MAX_CALLS} players can have your own call")
        calls[player] = call
    return SeasonCalls(season=season, calls=calls)


def calls_open(today: date) -> bool:
    """Whether calls can be made and count: until the season they are for starts."""
    return not season_started(draft_season(today), today)


def counting(kept: SeasonCalls | None, season: str, today: date) -> dict[str, Call]:
    """The calls that count in numbers for ``season``: none for another season, and none
    once it has started."""
    if kept is None or kept.season != season or season != draft_season(today):
        return {}
    return dict(kept.calls) if calls_open(today) else {}


class CallsOver(DomainModel):
    """Calls that no longer count, to be told once in a line."""

    season: str
    count: int
    gone: bool
    """They were for a season gone by; else that season has started."""


def over(kept: SeasonCalls | None, today: date) -> CallsOver | None:
    """What to say of calls that count nowhere any more; ``None`` with none."""
    if kept is None or not kept.calls:
        return None
    gone = kept.season != draft_season(today)
    if not gone and calls_open(today):
        return None
    return CallsOver(season=kept.season, count=len(kept.calls), gone=gone)


def with_calls(baselines: Sequence[Baseline], calls: Mapping[str, Call]) -> tuple[Baseline, ...]:
    """The season's players with the called ones' points changed, best first. The players
    handed in are shared with other people's boards and stay as they are."""
    if not calls:
        return tuple(baselines)
    made = (
        b
        if (call := calls.get(b.player_id)) is None
        else b.model_copy(update={"points": call.points(b.points)})
        for b in baselines
    )
    return tuple(sorted(made, key=lambda one: (-one.points, one.player_id)))


def without_called(findings: Iterable[Finding], called: Collection[str]) -> tuple[Finding, ...]:
    """The research on the other players: a person's call replaces it, they never add up."""
    return tuple(f for f in findings if f.player_id not in called)
