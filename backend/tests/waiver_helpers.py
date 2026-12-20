"""A tiny made-up league season and its stats, for the waiver backtest's tests.

Four teams, lineup QB, RB, WR, FLEX plus two bench spots (roster cap 6), four regular
weeks (playoffs from week 5), FAAB budget 100. Every player's NFL team plays every
week except ``BYE`` teams in week 3.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import (
    DraftPickRecord,
    DraftRecord,
    LeagueKindCode,
    LeagueSeason,
    TeamRecord,
    TeamWeek,
    Transaction,
    TransactionStatus,
    TransactionType,
    Week,
)
from ontheclock.waivers.stats import SeasonStats

WEEKS = 4
TEAMS = 4
POSITIONS: dict[str, Position] = {
    **{f"q{i}": Position.QB for i in range(1, 7)},
    **{f"r{i}": Position.RB for i in range(1, 13)},
    **{f"w{i}": Position.WR for i in range(1, 13)},
    "star": Position.RB,
    "spare": Position.WR,
}
DRAFT: dict[int, list[str]] = {
    t: [f"q{t}", f"r{2 * t - 1}", f"r{2 * t}", f"w{2 * t - 1}", f"w{2 * t}", f"r{8 + t}"]
    for t in range(1, TEAMS + 1)
}
"""Team t: one QB, two RBs, two WRs and a bench RB."""


def base_points(player: str) -> float:
    """Each player's points every week: lower numbers score more."""
    position = POSITIONS[player]
    number = int("".join(c for c in player if c.isdigit()) or 0)
    if player == "star":
        return 30.0
    if player == "spare":
        return 9.0
    return {Position.QB: 20.0, Position.RB: 14.0, Position.WR: 12.0}[position] - number


def make_stats(
    *,
    missing: Mapping[int, set[str]] | None = None,
    preseason: Mapping[str, float] | None = None,
    star_from: int = 2,
) -> SeasonStats:
    """``missing``: week -> players who did not play. ``star`` plays from ``star_from``."""
    missing = missing or {}
    points = []
    for week in range(1, WEEKS + 1):
        week_pts = {
            p: base_points(p)
            for p in POSITIONS
            if p not in missing.get(week, set()) and (p != "star" or week >= star_from)
        }
        points.append(week_pts)
    return SeasonStats(
        points=tuple(points),
        positions=dict(POSITIONS),
        teams_playing=tuple(frozenset({"AAA"}) for _ in range(WEEKS)),
        teams_seen={p: ((0, "AAA"),) for p in POSITIONS},
        preseason=dict(
            preseason
            if preseason is not None
            else {p: base_points(p) for p in POSITIONS if p != "star"}
        ),
        active=tuple(frozenset(week) for week in points),  # active = played, unless replaced
    )


def _team_week(team: int, week: int, roster: list[str], stats: SeasonStats) -> TeamWeek:
    pts = stats.week_points(week)
    starters = [roster[0], roster[1], roster[3], roster[2]]  # QB, RB, WR, FLEX (an RB)
    return TeamWeek(
        roster_id=team,
        matchup_id=(team + 1) // 2,
        points=sum(pts.get(p, 0.0) for p in starters),
        starters=tuple(starters),
        players=tuple(roster),
        player_points={p: pts.get(p, 0.0) for p in roster},
    )


def make_season(
    stats: SeasonStats,
    *,
    league_hash: str = "aaaaaaaaaaaaaaaa",
    claims: list[Transaction] | None = None,
    rosters: Mapping[tuple[int, int], list[str]] | None = None,
    **overrides: Any,
) -> LeagueSeason:
    """``rosters``: (team, week) -> that week's real roster where it differs from the
    draft. ``claims`` are filed under their own week."""
    rosters = rosters or {}
    weeks = []
    for week in range(1, WEEKS + 1):
        teams = tuple(
            _team_week(t, week, rosters.get((t, week), DRAFT[t]), stats)
            for t in range(1, TEAMS + 1)
        )
        moves = tuple(c for c in claims or [] if c.week == week)
        weeks.append(Week(week=week, teams=teams, transactions=moves))
    picks = [
        DraftPickRecord(pick_no=i * TEAMS + t, round=i + 1, roster_id=t, player_id=p)
        for t, players in DRAFT.items()
        for i, p in enumerate(players)
    ]
    fields: dict[str, Any] = {
        "league_hash": league_hash,
        "season": "2025",
        "kind": LeagueKindCode.REDRAFT,
        "teams": TEAMS,
        "roster_positions": ("QB", "RB", "WR", "FLEX", "BN", "BN"),
        "scoring": {"rec": 1.0},
        "settings": {
            "waiver_type": 2.0,
            "waiver_budget": 100.0,
            "playoff_week_start": 5.0,
            "playoff_teams": 2.0,
        },
        "draft": DraftRecord(
            type="snake", rounds=6, picks=tuple(sorted(picks, key=lambda p: p.pick_no))
        ),
        "rosters": tuple(
            TeamRecord(roster_id=t, owner_hash=f"{t:016x}") for t in range(1, TEAMS + 1)
        ),
        "weeks": tuple(weeks),
    }
    return LeagueSeason(**(fields | overrides))


def claim(week: int, player: str, team: int, bid: int, *, won: bool = True) -> Transaction:
    return Transaction(
        type=TransactionType.WAIVER,
        status=TransactionStatus.COMPLETE if won else TransactionStatus.FAILED,
        week=week,
        roster_ids=(team,),
        adds={player: team},
        bid=bid,
    )
