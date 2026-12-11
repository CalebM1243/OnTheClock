"""A tiny made-up season for the backtest tests: 4 teams, 8 rounds, 60 players.

Players are named ``p1`` ... ``p60`` in ADP order. Projections follow ADP; the actual
season's points do not, so that drafting better or worse shows in the scores.
"""

from __future__ import annotations

from typing import Any

from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.domain.draft_order import position_of_pick
from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick

TEAMS = 4
ROUNDS = 8
LINEUP: dict[RosterSlot, int] = {
    RosterSlot.QB: 1,
    RosterSlot.RB: 1,
    RosterSlot.WR: 1,
    RosterSlot.TE: 1,
    RosterSlot.FLEX: 1,
    RosterSlot.K: 1,
    RosterSlot.DEF: 1,
    RosterSlot.BENCH: 1,
}
PATTERN = (
    Position.RB,
    Position.WR,
    Position.QB,
    Position.WR,
    Position.RB,
    Position.TE,
    Position.WR,
    Position.RB,
    Position.K,
    Position.DEF,
)
PLAYERS = 60
SEASON = "2025"


def position(n: int) -> Position:
    """The position of player ``p<n>``."""
    return PATTERN[(n - 1) % len(PATTERN)]


def projected(n: int) -> float:
    return 300.0 - 4.0 * n


def actual(n: int) -> float:
    """Every third player is a bust; the rest score about what was projected."""
    return 20.0 if n % 3 == 0 else projected(n) + (n % 5)


def _row(n: int, points: float, *, adp: bool) -> dict[str, Any]:
    stats: dict[str, Any] = {"pts_std": points, "rec": 0.0}
    if adp:
        stats["adp_ppr"] = float(n)
    return {
        "player_id": f"p{n}",
        "stats": stats,
        "player": {
            "first_name": "Player",
            "last_name": str(n),
            "position": position(n).value,
            "team": "KC",
        },
        "category": "proj" if adp else "stat",
        "season": SEASON,
    }


def projection_rows() -> list[SleeperStatRow]:
    return STAT_ROWS.validate_python(
        [_row(n, projected(n), adp=True) for n in range(1, PLAYERS + 1)]
    )


def stat_rows() -> list[SleeperStatRow]:
    return STAT_ROWS.validate_python([_row(n, actual(n), adp=False) for n in range(1, PLAYERS + 1)])


def payload(
    rows: list[dict[str, Any]] | None = None, *, stats: bool = False
) -> list[dict[str, Any]]:
    """The raw JSON of a payload (for the command-line tests)."""
    if rows is not None:
        return rows
    return [
        _row(n, actual(n) if stats else projected(n), adp=not stats) for n in range(1, PLAYERS + 1)
    ]


def draft(
    order: list[int] | None = None,
    *,
    draft_hash: str = "d1",
    week: str | None = "2025-W35",
    season: str = SEASON,
    draft_type: DraftType = DraftType.SNAKE,
    league_kind: LeagueKind = LeagueKind.REDRAFT,
    teams: int = TEAMS,
    rounds: int = ROUNDS,
    keepers: frozenset[int] = frozenset(),
    roster: dict[RosterSlot, int] | None = None,
    team_of: dict[int, int] | None = None,
    scoring_type: str | None = "ppr",
) -> CorpusDraft:
    """A draft whose pick ``k`` takes player ``p<order[k-1]>`` (``order`` defaults to
    a sensible board: by ADP, but each team's kicker and defense in the last rounds)."""
    total = teams * rounds
    order = order if order is not None else sensible_order(teams, rounds)
    picks = []
    for k, n in enumerate(order[:total], start=1):
        place = position_of_pick(k, teams=teams, draft_type=DraftType.SNAKE)
        picks.append(
            CorpusPick(
                pick_no=k,
                round=place.round,
                team=(team_of or {}).get(k, place.slot),
                player_id=f"p{n}",
                name=f"Player {n}",
                position=position(n),
                is_keeper=k in keepers,
            )
        )
    return CorpusDraft(
        platform="sleeper",
        draft_hash=draft_hash,
        league_hash=None if league_kind is LeagueKind.MOCK else f"l-{draft_hash}",
        season=season,
        start_week=week,
        draft_type=draft_type,
        league_kind=league_kind,
        teams=teams,
        rounds=rounds,
        scoring_type=scoring_type,
        ppr=1.0,
        roster_slots=roster or dict(LINEUP),
        position_limits={},
        auction_budget=200 if draft_type is DraftType.AUCTION else None,
        team_managers={slot: f"h{slot}" for slot in range(1, teams + 1)},
        picks=tuple(picks),
    )


def sensible_order(teams: int = TEAMS, rounds: int = ROUNDS) -> list[int]:
    """Players by ADP, kickers and defenses held back to the last two rounds."""
    skill = [n for n in range(1, PLAYERS + 1) if position(n) not in (Position.K, Position.DEF)]
    late = [n for n in range(1, PLAYERS + 1) if position(n) in (Position.K, Position.DEF)]
    early_picks = teams * (rounds - 2)
    return [*skill[:early_picks], *late[: teams * 2]]


def adp_drafts(count: int = 32, week: str = "2025-W33") -> list[CorpusDraft]:
    """Earlier drafts for the ADP book (the sensible board, a pair swapped in each)."""
    out = []
    for i in range(count):
        order = sensible_order()
        j = i % 20
        order[j], order[j + 1] = order[j + 1], order[j]
        out.append(draft(order, draft_hash=f"adp{i}", week=week))
    return out
