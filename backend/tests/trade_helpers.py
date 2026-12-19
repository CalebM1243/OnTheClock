"""A small made-up league for the trade analyzer's tests.

Four teams, lineup QB, RB, WR, FLEX plus two bench spots (roster cap 6). Week 8 of a
14-week regular season with two playoff weeks and two playoff teams: ``star`` (a very
good RB) is on team 1, ``spare`` is a poor WR on team 2. Every player scores his
``per_game`` number every week; the free agents are weak.
"""

from __future__ import annotations

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.waivers.live import LivePlayer

SEATS = (RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.FLEX)


def player(
    pid: str, position: Position, points: float, injury: str | None = None, team: str = "KC"
) -> LivePlayer:
    return LivePlayer(pid, pid.upper(), position, team, injury, points, points)


def make_league(
    *,
    week: int = 8,
    regular_weeks: int = 14,
    playoff_teams: int = 2,
    extra: dict[str, LivePlayer] | None = None,
    rosters: dict[str, tuple[str, ...]] | None = None,
    cap: int = 6,
    seats: tuple[RosterSlot, ...] = SEATS,
) -> TradeLeague:
    players: dict[str, LivePlayer] = {}
    default: dict[str, tuple[str, ...]] = {}
    for t in range(1, 5):
        default[str(t)] = (f"q{t}", f"r{t}", f"r{t + 4}", f"w{t}", f"w{t + 4}")
        players[f"q{t}"] = player(f"q{t}", Position.QB, 22.0 - 2 * t)
        players[f"r{t}"] = player(f"r{t}", Position.RB, 16.0 - 2 * t)
        players[f"r{t + 4}"] = player(f"r{t + 4}", Position.RB, 6.0)
        players[f"w{t}"] = player(f"w{t}", Position.WR, 15.0 - 2 * t)
        players[f"w{t + 4}"] = player(f"w{t + 4}", Position.WR, 5.0)
    players["star"] = player("star", Position.RB, 30.0)
    players["spare"] = player("spare", Position.WR, 9.0)
    default["1"] += ("star",)
    default["2"] += ("spare",)
    for pid, pos, pts in (
        ("fq", Position.QB, 8.0),
        ("fr", Position.RB, 4.0),
        ("fw", Position.WR, 4.0),
        ("ft", Position.TE, 3.0),
    ):
        players[pid] = player(pid, pos, pts)
    players.update(extra or {})
    teams = tuple(
        TradeTeam(
            t,
            f"Team {t}",
            ids,
            wins=float(8 - int(t)),
            losses=float(int(t) - 1),
            points_for=900.0 - 20 * int(t),
            mine=t == "1",
        )
        for t, ids in (rosters or default).items()
    )
    on_teams = {p for t in teams for p in t.players}
    return TradeLeague(
        week=week,
        regular_weeks=regular_weeks,
        playoff_teams=playoff_teams,
        playoff_weeks=2,
        seats=seats,
        roster_cap=cap,
        players=players,
        teams=teams,
        free=frozenset(players) - on_teams,
    )
