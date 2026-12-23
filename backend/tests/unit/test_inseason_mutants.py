"""Pins from mutation testing the in-season code: each one fails on a small change that
would have shown a wrong suggestion or wrong odds while every other test still passed."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from email.utils import format_datetime

import httpx

from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.enums import Position
from ontheclock.playoffodds.convert import games_of
from ontheclock.trades.sleeper import sleeper_league
from ontheclock.waivers import matchup
from ontheclock.waivers.elimination import elimination_state
from ontheclock.waivers.espn import EspnWaiverSnapshot, season_shape
from ontheclock.waivers.live import LiveAdvice, LivePlayer, advise
from ontheclock.waivers.live_form import form_stats
from ontheclock.waivers.stats import SeasonStats
from tests.unit.test_api_waiver_stream import _advice, _answer
from tests.unit.test_playoff_odds import _season
from tests.unit.test_waiver_matchup import NOW, _csv

AT = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)


def _player(
    pid: str, pos: Position, points: float, injury: str | None = None, team: str = "KC"
) -> LivePlayer:
    return LivePlayer(pid, pid, pos, team, injury, 0.0 if injury == "Out" else points, points)


def _advise(players: list[LivePlayer], positions: list[str], roster: list[str]) -> LiveAdvice:
    return advise(
        week=10,
        roster_positions=positions,
        roster=roster,
        rostered=frozenset(roster),
        players={p.player_id: p for p in players},
        budget_left=None,
        projections_at=AT,
    )


def test_an_injury_alert_offers_only_a_same_position_move_for_a_starter() -> None:
    positions = ["QB", "RB", "BN"]
    players = [
        _player("q1", Position.QB, 20.0),
        _player("q2", Position.QB, 2.0, "Out"),
        _player("r1", Position.RB, 14.0, "Out"),
        _player("w1", Position.WR, 1.0),
        _player("free-qb", Position.QB, 40.0),
    ]
    advice = _advise(players, positions, ["q1", "r1", "q2"])
    assert [m.add.player_id for m in advice.moves] == ["free-qb"]
    alerts = {a.player.player_id: a for a in advice.alerts}
    # The only move is a quarterback: not a fix for the running back.
    assert (alerts["r1"].action, alerts["r1"].replacement) == ("sit", None)
    # Same position as the move, but he wouldn't start anyway.
    assert (alerts["q2"].action, alerts["q2"].replacement) == ("sit", None)


def test_the_stream_pool_is_defenses_only_and_knows_one_on_bye() -> None:
    mine = _player("KC", Position.DEF, 0.0)
    listed = [
        _player("q1", Position.QB, 20.0),
        _player("BUF", Position.DEF, 7.0, team="BUF"),
        _player("free-rb", Position.RB, 9.0),
    ]
    advice = advise(
        week=10,
        roster_positions=["QB", "DEF", "BN"],
        roster=["q1", "KC"],
        rostered=frozenset({"q1", "KC"}),
        players={p.player_id: p for p in listed},
        budget_left=None,
        projections_at=AT,
        unlisted={"KC": mine},
    )
    pool = advice.stream_pool
    assert pool is not None
    assert pool.mine == (mine,)
    assert [p.player_id for p in pool.free] == ["BUF"]
    assert not pool.full  # two players, three spots
    full = _advise(listed, ["QB", "DEF"], ["q1", "BUF"]).stream_pool
    assert full is not None
    assert full.full


def test_a_full_roster_with_a_defense_to_drop_needs_no_other_drop() -> None:
    [stream] = _answer(_advice()).streams
    assert stream.drop is not None
    assert not stream.needs_drop


def test_a_sleeper_record_counts_a_tie_as_half_a_win_and_half_a_loss() -> None:
    settings = {"wins": 5, "losses": 3, "ties": 2, "fpts": 901, "fpts_decimal": 25}
    team = {"roster_id": 1, "owner_id": "u", "players": [], "settings": settings}
    league = sleeper_league(
        league={"roster_positions": ["QB"]},
        rosters=[team, {**team, "roster_id": 2, "owner_id": "v"}],
        users=[],
        week=10,
        players={},
        projections_at=None,
        user_id=None,
    )
    mine = league.teams[0]
    assert (mine.wins, mine.losses) == (6.0, 4.0)
    # Shown as Sleeper writes it; the halves above are what the odds use.
    assert (mine.record, mine.points_for, mine.mine) == ("5-3-2", 901.25, False)


def test_a_row_without_points_does_not_give_his_team_a_game() -> None:
    def row(pid: str, team: str, stats: dict[str, float]) -> dict[str, object]:
        player = {"position": "RB", "team": team}
        return {"player_id": pid, "team": team, "stats": stats, "player": player}

    week = STAT_ROWS.validate_python(
        [row("1", "KC", {"gp": 1, "pts_std": 5.0}), row("2", "BUF", {"gms_active": 0})]
    )
    stats = SeasonStats.build([week], [], league_scoring(0.0))
    assert stats.teams_playing == (frozenset({"KC"}),)


def test_the_last_week_of_the_season_has_a_form_estimate() -> None:
    assert form_stats(18, [[]] * 17, [], league_scoring(0.0)).weeks == 17


def test_the_schedule_file_is_read_through_its_redirect() -> None:
    """The real address answers with a redirect to where the file is kept."""

    def handle(request: httpx.Request) -> httpx.Response:
        if str(request.url) == matchup.SOURCE_URL:
            return httpx.Response(302, headers={"location": "https://files.test/games.csv"})
        headers = {"last-modified": format_datetime(NOW, usegmt=True)}
        return httpx.Response(200, text=_csv(), headers=headers)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    lines = matchup.GameLines(client=client, clock=lambda: NOW)
    assert asyncio.run(lines.week(2026, 16)) is not None


def _snapshot(**change: object) -> EspnWaiverSnapshot:
    teams = [{"id": i, "players": [i]} for i in range(1, 9)]
    raw: dict[str, object] = {
        "season": 2026,
        "period": 10,
        "teamId": 1,
        "lineupSlotCounts": {"0": 1},
        "teams": teams,
        "players": [],
    }
    return EspnWaiverSnapshot.model_validate(raw | change)


def test_an_espn_league_keeps_its_own_playoff_size() -> None:
    assert season_shape(_snapshot(playoffTeams=4)) == (14, 4, 2)


def test_a_knockout_ends_at_espns_final_period() -> None:
    state = elimination_state(_snapshot(leagueType=6, finalScoringPeriod=16))
    assert state is not None
    assert (state.final_week, state.weeks_left) == (16, 7)


def test_an_all_play_league_from_an_older_extension_is_read() -> None:
    """Another league type and no word on who is out: not a knockout, and no crash."""
    snapshot = _snapshot(leagueType=0, scoringType="WEEKLY_ALL_PLAY_POINTS")
    assert elimination_state(snapshot) is None


def test_a_sleeper_two_week_final_median_game_and_reseeding_are_read() -> None:
    games, _, _ = games_of(
        _season(playoff_round_type=1.0, playoff_seed_type=1.0, league_average_match=1.0)
    )
    rounds = (games.fmt.playoff_teams - 1).bit_length()
    assert games.fmt.round_weeks == (1,) * (rounds - 1) + (2,)
    assert (games.fmt.reseed, games.fmt.median_game) == (True, True)
    plain, _, _ = games_of(_season())
    assert (plain.fmt.reseed, plain.fmt.median_game) == (False, False)
