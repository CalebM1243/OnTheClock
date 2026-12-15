"""The waiver helper on a live league: players from projections, knowledge, advice."""

from __future__ import annotations

from datetime import UTC, datetime

from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.enums import Position
from ontheclock.waivers.knowledge import PLAYED_LAST
from ontheclock.waivers.live import LiveKnowledge, LivePlayer, advise, live_players

POSITIONS = ("QB", "RB", "WR", "FLEX", "BN", "BN")


def _rows(
    entries: list[tuple[str, str, str, float, str | None]], week: int | None
) -> list[SleeperStatRow]:
    return STAT_ROWS.validate_python(
        [
            {"player_id": pid, "week": week, "stats": {"pts_std": pts},
             "player": {"first_name": "First", "last_name": pid, "position": pos, "team": team,
                        "injury_status": status}}
            for pid, pos, team, pts, status in entries
        ]
    )  # fmt: skip


def _player(
    pid: str, pos: Position, week_pts: float, per_game: float, injury: str | None = None
) -> LivePlayer:
    return LivePlayer(pid, f"Player {pid}", pos, "KC", injury, week_pts, per_game)


def test_players_come_from_this_weeks_projections_in_league_scoring() -> None:
    this_week = _rows([("1", "RB", "KC", 12.0, "Questionable"), ("KC", "DEF", "KC", 7.0, None)], 15)
    next_week = _rows([("1", "RB", "KC", 11.0, None)], 16)
    season = _rows([("1", "RB", "KC", 170.0, None)], None)
    players = live_players(this_week, next_week, season, league_scoring(0.0))
    rb = players["1"]
    assert (rb.name, rb.position, rb.team, rb.injury) == (
        "First 1",
        Position.RB,
        "KC",
        "Questionable",
    )
    assert rb.this_week == 12.0
    assert rb.per_game == 10.0
    assert rb.plays_next_week is True
    assert players["KC"].team == "KC"
    assert live_players(this_week, None, season, league_scoring(0.0))["1"].plays_next_week is None


def test_live_knowledge() -> None:
    players = {
        "out": _player("out", Position.RB, 10.0, 12.0, "Out"),
        "q": _player("q", Position.RB, 8.0, 10.0, "Questionable"),
        "bye": LivePlayer("bye", "B", Position.WR, "KC", None, 9.0, 9.0, plays_next_week=False),
    }
    k = LiveKnowledge(15, players)
    assert k.expected("out", 15) == 0.0
    assert k.expected("q", 15) == 8.0  # Sleeper's projection already weighs the doubt
    assert k.outlook("bye", 16, 15) == 0.0
    assert k.outlook("bye", 17, 15) == PLAYED_LAST * 9.0
    assert 0 < k.outlook("out", 16, 15) < k.outlook("out", 18, 15)
    assert (
        k.expected("nobody", 15) == k.outlook("nobody", 16, 15) == k.per_game("nobody", 15) == 0.0
    )


def test_advice_starts_the_best_lineup_and_offers_a_clear_upgrade() -> None:
    players = {
        "q1": _player("q1", Position.QB, 20.0, 20.0),
        "r1": _player("r1", Position.RB, 14.0, 14.0),
        "r2": _player("r2", Position.RB, 3.0, 3.0),
        "w1": _player("w1", Position.WR, 12.0, 12.0),
        "w2": _player("w2", Position.WR, 2.0, 2.0),
        "r3": _player("r3", Position.RB, 1.0, 1.0, "IR"),
        "fa": _player("fa", Position.RB, 15.0, 15.0),
        "theirs": _player("theirs", Position.RB, 30.0, 30.0),
    }
    roster = ["q1", "r1", "r2", "w1", "w2", "r3"]
    at = datetime(2026, 12, 15, 12, tzinfo=UTC)
    advice = advise(
        week=15, roster_positions=POSITIONS, roster=roster,
        rostered=frozenset([*roster, "theirs"]), players=players, budget_left=40,
        projections_at=at,
    )  # fmt: skip
    assert set(advice.starters) == {"q1", "r1", "w1", "r2"}
    assert advice.roster[0].player_id == "q1"
    first = advice.moves[0]
    assert first.add.player_id == "fa"  # never a player another team holds
    assert first.drop is not None
    assert first.drop.player_id in {"r3", "w2", "r2"}
    assert first.gain > 0
    assert first.bid is not None
    assert 0 <= first.bid <= 20
    assert advice.projections_at == at
    waiver_order = advise(
        week=15, roster_positions=POSITIONS, roster=roster, rostered=frozenset(roster),
        players=players, budget_left=None, projections_at=None,
    )  # fmt: skip
    assert all(m.bid is None for m in waiver_order.moves)
