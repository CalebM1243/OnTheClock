"""The kept players of a practice draft: where each one's pick is, and the pick model's
state with them already on their teams."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace

from pydantic import Field

from ontheclock.domain.models import DomainModel, DraftContext, Keeper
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


MAX_TYPED_PER_TEAM = 6


class TypedKeeper(DomainModel):
    """A kept player the person typed in, over what the league itself lists."""

    player: str = Field(min_length=1, max_length=40)
    """The Sleeper player id."""
    team: str | None = Field(default=None, max_length=40)
    """Whose he is; ``None``: the league lists him, and this practice leaves him in."""
    round: int | None = Field(default=None, ge=1, le=60)
    """The round of the pick he costs; ``None``: he costs none."""


class KeeperEntryError(ValueError):
    """A typed kept player that can't be; the message names him."""


def with_typed(
    context: DraftContext,
    typed: Sequence[TypedKeeper],
    name_of: Callable[[str], str | None],
) -> DraftContext:
    """``context`` with the typed kept players over the league's own: each replaces what
    the league lists for that player. Raises :class:`KeeperEntryError` for the first that
    can't be, so nothing starts."""
    teams = {m.platform_id: m.display_name or m.name for m in context.managers}
    counts: dict[str, int] = {}
    seen: set[str] = set()
    for entry in typed:
        name = name_of(entry.player)
        if name is None:
            raise KeeperEntryError("We don't know one of the kept players you typed.")
        if entry.player in seen:
            raise KeeperEntryError(f"{name} is in your kept players twice.")
        seen.add(entry.player)
        if entry.team is None:
            continue
        if entry.team not in teams:
            raise KeeperEntryError(f"{name}'s team isn't in this league.")
        if entry.round is not None and entry.round > context.settings.rounds:
            raise KeeperEntryError(f"{name}: this draft has no round {entry.round}.")
        counts[entry.team] = counts.get(entry.team, 0) + 1
        if counts[entry.team] > MAX_TYPED_PER_TEAM:
            raise KeeperEntryError(f"At most {MAX_TYPED_PER_TEAM} kept players a team.")
    mine = tuple(
        Keeper(manager_id=e.team, player_platform_id=e.player, round=e.round)
        for e in typed
        if e.team is not None
    )
    listed = tuple(k for k in context.keepers if k.player_platform_id not in seen)
    out = context.model_copy(update={"keepers": mine + listed})
    # The typed ones go first, so one that finds no pick is one of them or one of the
    # league's they push out.
    placed = {keeper.player_platform_id for _, keeper in kept_picks(out)}
    for keeper in out.keepers:
        if keeper.round is None or not out.has_pick_order or keeper.player_platform_id in placed:
            continue
        if not mine:
            break
        name = name_of(keeper.player_platform_id) or "A kept player"
        raise KeeperEntryError(
            f"No pick is left in round {keeper.round} for {name} "
            f"({teams.get(keeper.manager_id, 'that team')})."
        )
    return out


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
