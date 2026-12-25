"""What the waiver page gets for one Sleeper team: the advice, and what is said beside it.
None of the rest changes the advice."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, NamedTuple

from ontheclock.waivers.claims import RunResults
from ontheclock.waivers.live import LiveAdvice, LivePlayer


class ClaimNews(NamedTuple):
    """The last run's results, and what the page needs to say them."""

    results: RunResults
    until: datetime
    team_names: Mapping[int, str]
    players: Mapping[str, LivePlayer]


class ClaimRead(NamedTuple):
    """What the advice read that the claims are told from."""

    team: Mapping[str, Any]
    rosters: Sequence[Any]
    season: int
    week: int
    players: Mapping[str, LivePlayer]


class TeamAdvice(NamedTuple):
    advice: LiveAdvice
    claims: ClaimNews | None
