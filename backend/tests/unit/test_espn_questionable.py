"""What a Questionable ESPN player counts for (issue #595, docs/WAIVERS.md)."""

from __future__ import annotations

import json
import statistics
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.enums import Position
from ontheclock.lineups.odds import doubtful_spread, player_spread
from ontheclock.trades.espn import espn_trade_league
from ontheclock.trades.points import PlayerPoints
from ontheclock.waivers.alerts import _cleared
from ontheclock.waivers.espn import (
    EspnSnapshotPlayer,
    EspnWaiverSnapshot,
    SleeperStatus,
    Today,
    espn_advice,
    espn_players,
    live_player,
)
from ontheclock.waivers.live import STATUS_CHANCE, LiveKnowledge, LivePlayer, live_players
from ontheclock.waivers.matchup import parse_byes

SNAPSHOT = json.loads(
    (Path(__file__).parent.parent / "fixtures/espn/league/snapshots/waivers.json").read_text(
        encoding="utf-8"
    )
)
WEEK = SNAPSHOT["period"]
KICKOFF = datetime(2026, 12, 20, 18, 0, tzinfo=UTC)


def _player(status: str = "QUESTIONABLE", projected: float = 14.0, **more: Any) -> Any:
    fields = {"season_projected": 40.0, "season_per_game": 20.0, "pro_team_id": 1} | more
    return EspnSnapshotPlayer(
        id=1,
        full_name="A B",
        default_position_id=3,
        injury_status=status,
        projected=projected,
        **fields,
    )


def _expected(player: LivePlayer) -> float:
    return LiveKnowledge(WEEK, {"1": player}).expected("1", WEEK)


def test_a_questionable_14_counts_8_82_and_still_shows_14() -> None:
    player = live_player(_player(), WEEK)
    assert player.this_week == 14.0
    assert _expected(player) == pytest.approx(8.82)
    assert (player.share, player.plays) == (0.63, 0.72)
    assert _expected(live_player(_player(projected=0.0), WEEK)) == 0.0
    # It sits behind a healthy 12 and ahead of a healthy 8.
    assert 8.0 < _expected(player) < 12.0


def test_doubtful_counts_nothing_on_both_platforms() -> None:
    assert STATUS_CHANCE["doubtful"] == 0.0
    assert _expected(live_player(_player("DOUBTFUL"), WEEK)) == 0.0
    sleeper = LivePlayer("1", "A B", Position.WR, "ATL", "Doubtful", 9.0, 9.0)
    assert _expected(sleeper) == 0.0
    assert sleeper.return_chance(1) == 0.37


@pytest.mark.parametrize(
    ("minutes_before", "share"), [(91, 0.63), (90, 1.0), (1, 1.0), (-30, 1.0), (None, 0.63)]
)
def test_the_doubt_is_gone_once_the_inactives_are_out(
    minutes_before: int | None, share: float
) -> None:
    team = live_player(_player(), WEEK).team
    assert team is not None
    today = Today(kickoffs={} if minutes_before is None else {team: KICKOFF})
    read_at = KICKOFF - timedelta(minutes=minutes_before or 0)
    player = live_player(_player(), WEEK, today, read_at)
    assert player.share == share
    assert player.unmarked


def test_a_status_from_sleeper_gets_the_factor_too() -> None:
    news = Today(statuses={1: SleeperStatus("Questionable", projected=True)})
    assert _expected(live_player(_player("ACTIVE"), WEEK, news)) == pytest.approx(8.82)
    cleared = Today(statuses={1: SleeperStatus(None, projected=True)})
    assert _expected(live_player(_player(), WEEK, cleared)) == 14.0


def test_later_weeks_divide_by_the_games_left() -> None:
    # Week 15: weeks 15-18 are left, four games, one fewer with a bye to come.
    assert live_player(_player(), WEEK).per_game == pytest.approx(40.0 / 4)
    team = live_player(_player(), WEEK).team
    assert team is not None
    assert live_player(_player(), WEEK, Today(byes={team: 17})).per_game == pytest.approx(40.0 / 3)
    assert live_player(_player(), WEEK, Today(byes={team: 3})).per_game == pytest.approx(10.0)
    assert live_player(_player(projected=0.0), WEEK).per_game == 20.0
    assert live_player(_player("ACTIVE"), WEEK).per_game == 20.0


def test_on_the_real_league_later_weeks_match_this_week() -> None:
    snapshot = EspnWaiverSnapshot.model_validate(SNAPSHOT)
    players = espn_players(snapshot, datetime(2026, 12, 16, tzinfo=UTC))
    ratios = [
        p.per_game / p.this_week
        for p in players.values()
        if p.status == "questionable" and p.this_week > 5
    ]
    assert ratios
    assert 0.9 <= statistics.median(ratios) <= 1.1


def test_everyone_healthy_is_as_before() -> None:
    snapshot = EspnWaiverSnapshot.model_validate(SNAPSHOT)
    players = espn_players(snapshot, datetime(2026, 12, 16, tzinfo=UTC))
    for read in snapshot.players:
        if (read.injury_status or "ACTIVE") == "ACTIVE":
            player = players[str(read.id)]
            assert (player.share, player.plays, player.unmarked) == (1.0, 1.0, False)
            assert player.this_week == (read.projected or 0.0)


def test_alerts_and_trades_count_espns_number_once() -> None:
    player = live_player(_player(), WEEK)
    healthy = _cleared({"1": player}, "1", player.per_game)["1"]
    assert (healthy.this_week, healthy.counted) == (14.0, 14.0)
    sleeper = LivePlayer("1", "A B", Position.WR, "ATL", "Questionable", 9.0, 9.0)
    assert _cleared({"1": sleeper}, "1", 9.0)["1"].this_week == pytest.approx(12.0)

    snapshot = EspnWaiverSnapshot.model_validate(SNAPSHOT)
    read_at = datetime(2026, 12, 16, tzinfo=UTC)
    league = espn_trade_league(snapshot, read_at)
    doubtful = next(p for p in league.players.values() if p.share < 1.0 and p.this_week > 5)
    now = PlayerPoints(league).of(doubtful.player_id)
    full = {**league.players, doubtful.player_id: live_player(
        next(p for p in snapshot.players if str(p.id) == doubtful.player_id).model_copy(
            update={"injury_status": "ACTIVE"}
        ),
        WEEK,
    )}  # fmt: skip
    assert full[doubtful.player_id].counted == doubtful.this_week
    assert now > 0.0
    assert espn_advice(snapshot, read_at).starters


def test_win_odds_count_the_chance_he_plays() -> None:
    full = player_spread(Position.WR, 8.82)
    doubt = doubtful_spread(Position.WR, 8.82, 0.72)
    assert doubt.mean == pytest.approx(8.82)
    # 8.82 at 72% to play: 12.25 when active, variance 6.7 + 3.9 * 12.25 = 54.475.
    assert doubt.variance == pytest.approx(0.72 * 54.475 + 0.72 * 0.28 * 12.25**2)
    assert doubt.variance > full.variance
    assert doubtful_spread(Position.WR, 8.82, 1.0) == full


def test_byes_come_from_the_schedule() -> None:
    teams = [
        "ARI", "ATL", "BAL", "BUF", "CAR", "CHI", "CIN", "CLE", "DAL", "DEN", "DET", "GB",
        "HOU", "IND", "JAX", "KC", "LV", "LAC", "LA", "MIA", "MIN", "NE", "NO", "NYG", "NYJ",
        "PHI", "PIT", "SF", "SEA", "TB", "TEN", "WAS",
    ]  # fmt: skip

    def week(number: int, playing: list[str]) -> list[dict[str, str]]:
        return [
            {
                "season": "2026",
                "week": str(number),
                "home_team": playing[i],
                "away_team": playing[i + 1],
                "gameday": "2026-12-20",
                "gametime": "13:00",
                "spread_line": "",
                "total_line": "",
            }
            for i in range(0, len(playing), 2)
        ]

    byes = parse_byes(week(1, teams) + week(2, teams[2:]), 2026)
    assert sorted(byes.values()) == [2, 2]


def test_sleepers_own_numbers_are_as_before_but_for_doubtful() -> None:
    statuses = (None, "Questionable", "Doubtful", "Out", "IR")
    rows = [
        SleeperStatRow.model_validate(
            {
                "player_id": str(i),
                "week": WEEK,
                "stats": {"pts_std": 9.0},
                "player": {"position": "WR", "team": "ATL", "injury_status": status},
            }
        )
        for i, status in enumerate(statuses)
    ]
    players = live_players(rows, None, rows, league_scoring(0.0))
    for player in players.values():
        assert (player.share, player.plays, player.unmarked) == (1.0, 1.0, False)
        assert player.counted == player.this_week == 9.0
        assert player.per_game == pytest.approx(9.0 / 17)
    knowledge = LiveKnowledge(WEEK, players)
    counted = [knowledge.expected(str(i), WEEK) for i in range(len(statuses))]
    assert counted == [9.0, 9.0, 0.0, 0.0, 0.0]  # Doubtful was 9.0 before #595
