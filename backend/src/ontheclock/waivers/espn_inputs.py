"""What an ESPN league's advice is worked out from, besides the league itself.

One value, passed whole: when each input was its own argument with a default, a forgotten
one showed a slightly wrong number and no error (issue #1101). No field has a default, so
the type check finds a place that leaves one out. A new input is a field here, the place
that reads it, and the code that uses it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

from ontheclock.waivers.espn import SleeperStatus
from ontheclock.waivers.matchup import WeekLines


@dataclass(frozen=True)
class EspnInputs:
    statuses: Mapping[int, SleeperStatus] | None
    """Injury news newer than the ESPN read, by ESPN id; ``None``: not looked for."""
    sleeper: Mapping[int, float] | None
    """Sleeper's numbers this week, averaged with ESPN's; ``None``: not looked for."""
    corrected: Mapping[str, float] | None
    """Kicker and defense values (:mod:`ontheclock.waivers.espn_form`); ``None``: ESPN's."""
    byes: Mapping[str, int] | None
    """Each club's bye week; ``None``: the schedule could not be read."""
    games: WeekLines | None
    """This week's games; ``None``: the schedule could not be read."""
    settled: frozenset[str]
    """The clubs with a settled seed (week 18 only, else empty)."""

    def again(
        self,
        *,
        byes: Mapping[str, int] | None,
        games: WeekLines | None,
        settled: frozenset[str],
    ) -> EspnInputs:
        """The same news and numbers with the schedule as it is now: it is read on every
        look, and an old one is never used again."""
        return replace(self, byes=byes, games=games, settled=settled)


NOTHING = EspnInputs(
    statuses=None, sleeper=None, corrected=None, byes=None, games=None, settled=frozenset()
)
"""The league's own numbers and nothing else."""
