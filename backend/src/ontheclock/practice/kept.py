"""The kept players of a practice draft: where each one's pick is, and the pick model's
state with them already on their teams."""

from __future__ import annotations

from dataclasses import replace

from ontheclock.domain.models import DraftContext, Keeper
from ontheclock.engine.state import DraftEngine
from ontheclock.prediction.live import LiveState
from ontheclock.prediction.state import BatchState
from ontheclock.prediction.universe import group_of


def kept_picks(context: DraftContext) -> list[tuple[int, Keeper]]:
    """``(pick number, keeper)`` in board order, for each keeper that costs a pick: the
    team's first pick of that round no other keeper of theirs has taken. A keeper with no
    round, or whose team has no such pick, is on the team and costs nothing."""
    used: dict[int, Keeper] = {}
    for keeper in context.keepers:
        if keeper.round is None or not context.has_pick_order:
            continue
        for pick_no in context.picks_owned_by(keeper.manager_id):
            if pick_no not in used and context.position_of(pick_no).round == keeper.round:
                used[pick_no] = keeper
                break
    return sorted(used.items())


def with_kept(live: LiveState, engine: DraftEngine) -> LiveState:
    """``live`` (made with nothing on the board) with the engine's kept players taken and
    counted on their teams, as :meth:`LivePredictor.rebuild` does it. Done after the
    room's taste, which moves players around in the universe."""
    state = BatchState(live.spec, live.universe.size)
    for team in engine.snapshot().teams:
        owner = live.teams.get(team.manager_id)
        for entry in team.entries:
            if not entry.is_keeper:
                continue
            index = live.universe.index.get(entry.player.platform_id, -1)
            if owner is None:
                if index >= 0:
                    state.available[:, index] = False
                continue
            group = int(live.universe.group[index]) if index >= 0 else None
            state.seed_roster(
                owner, index, group_of(entry.player.position) if group is None else group
            )
    return replace(live, state=state)
