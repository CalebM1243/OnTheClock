"""The rookies of a season as a one-year league sees them: the full Board's rank, the list's
average pick, place on the club's depth chart and the NFL draft pick. Pure."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.board.build import Board
from ontheclock.domain.enums import Position
from ontheclock.domain.models import DomainModel
from ontheclock.domain.nfl import normalize_position, team_code
from ontheclock.rookies.draft_picks import Draft
from ontheclock.sessions.depth_chart import Depth

SHOWN = 60
"""The first this many by our rank, and by average pick."""
UNNUMBERED = 60
_PLAYS = (Position.QB, Position.RB, Position.WR, Position.TE, Position.K)


class Rookie(DomainModel):
    player_id: str
    name: str
    position: Position
    team: str | None
    value_rank: int | None = None
    adp: float | None = None
    adp_change: float | None = None
    points: float | None = None
    injury: str | None = None
    depth: int | None = None
    """1: first at his spot on the club's chart."""
    draft_round: int | None = None
    draft_pick: int | None = None
    undrafted: bool = False


def _bare(player_id: str) -> str:
    return player_id.removeprefix("sleeper:")


def _known(rookie: Rookie, depth: Mapping[str, Depth], draft: Draft | None) -> Rookie:
    """``rookie`` with his place on the chart and in the NFL draft, where they are known."""
    spot = depth.get(_bare(rookie.player_id))
    taken = None if draft is None else draft.find(rookie.name, rookie.team)
    return rookie.model_copy(
        update={
            "depth": None if spot is None else spot[1],
            "draft_round": None if taken is None else taken.round,
            "draft_pick": None if taken is None else taken.pick,
            "undrafted": draft is not None
            and taken is None
            and draft.undrafted(rookie.name, rookie.team),
        }
    )


def ranked(
    board: Board, keys: set[str], depth: Mapping[str, Depth], draft: Draft | None
) -> list[Rookie]:
    """The season's rookies with numbers, best first: the first :data:`SHOWN` by our rank
    and the first :data:`SHOWN` by average pick."""
    rows = [r for r in board.rows if r.player_id in keys]
    by_rank = sorted(rows, key=lambda r: r.value_rank)[:SHOWN]
    drafted = sorted((r for r in rows if r.adp is not None), key=lambda r: r.adp or 0.0)[:SHOWN]
    keep = {r.player_id for r in (*by_rank, *drafted)}
    out: list[Rookie] = []
    for row in sorted(rows, key=lambda r: r.value_rank):
        if row.player_id not in keep:
            continue
        position = normalize_position(row.position)
        if position is None:
            continue
        move = board.moves.get(row.player_id)
        out.append(
            _known(
                Rookie(
                    player_id=row.player_id,
                    name=row.name,
                    position=position,
                    team=row.team,
                    value_rank=row.value_rank,
                    adp=row.adp,
                    adp_change=None if move is None else round(move.change, 1),
                    points=round(row.points, 1),
                    injury=row.injury,
                ),
                depth,
                draft,
            )
        )
    return out


def unnumbered(
    rows: Sequence[SleeperStatRow],
    keys: set[str],
    numbered: set[str],
    depth: Mapping[str, Depth],
    draft: Draft | None,
) -> list[Rookie]:
    """Rookies the list names but has no numbers for, those with a club first."""
    out: list[Rookie] = []
    for row in rows:
        player_id = f"sleeper:{row.player_id}"
        player = row.player
        if player_id not in keys or player_id in numbered or player is None:
            continue
        position = normalize_position(player.position)
        name = f"{player.first_name or ''} {player.last_name or ''}".strip()
        if position not in _PLAYS or not name:
            continue
        team = team_code(player.team or row.team)
        rookie = _known(
            Rookie(
                player_id=player_id,
                name=name,
                position=position,
                team=team,
                injury=player.injury_status,
            ),
            depth,
            draft,
        )
        if team is not None or rookie.draft_round is not None:  # else nobody's
            out.append(rookie)
    out.sort(key=lambda r: (r.draft_pick or 999, r.name))
    return out[:UNNUMBERED]
