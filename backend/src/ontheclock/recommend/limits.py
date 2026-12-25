"""The position limits a draft room holds a team to, for snake and auction advice."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping

from ontheclock.domain.enums import Position
from ontheclock.engine.state import TeamState
from ontheclock.prediction.live import AvailabilityReport


def room_left(
    teams: Iterable[TeamState],
    me: TeamState,
    limits: Mapping[Position, int],
    report: AvailabilityReport | None,
) -> dict[Position, int]:
    """Per limited position, how many more of it this team may draft.

    The limits are the ones the prediction held every team to, when there is a
    prediction, so that the advice and the odds it uses describe the same draft. Either
    way a limit that any team has gone past is dropped for everyone, as the prediction
    does: the draft room is evidently not holding teams to it. Kept players do not
    count towards a limit (see ``BatchState.open_to``)."""
    if report is not None:
        limits = report.position_limits
    if not limits:
        return {}
    most: Counter[Position] = Counter()
    mine: Counter[Position] = Counter()
    for team in teams:
        drafted = Counter(
            entry.player.position
            for entry in team.entries
            if entry.player.position is not None and not entry.is_keeper
        )
        if team.manager_id == me.manager_id:
            mine = drafted
        for position, count in drafted.items():
            most[position] = max(most[position], count)
    return {
        position: limit - mine[position]
        for position, limit in limits.items()
        if most[position] <= limit
    }
