"""What the waiver page gets for one Sleeper team: the advice, and what is said beside it.
None of the rest changes the advice."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import NamedTuple

from ontheclock.waivers.claims import RunResults
from ontheclock.waivers.live import LiveAdvice, LivePlayer
from ontheclock.waivers.roster_size import OverRoster


class ClaimNews(NamedTuple):
    """The last run's results, and what the page needs to say them."""

    results: RunResults
    until: datetime
    team_names: Mapping[int, str]
    players: Mapping[str, LivePlayer]


class TeamAdvice(NamedTuple):
    advice: LiveAdvice
    claims: ClaimNews | None
    over: OverRoster | None = None
    """Too many players on the team: what to do first."""
    roster_id: int | None = None
    """The team's number in the league."""
