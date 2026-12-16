"""The time-safe league state of a past season and the in-season odds check (#316)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import LeagueKindCode, LeagueSeason, TeamRecord, TeamWeek, Week
from ontheclock.playoffodds.convert import NotASeasonError, games_of
from ontheclock.playoffodds.moves import simulate_from_week
from ontheclock.playoffodds.moves_backtest import (
    calibrate_moves,
    state_at,
    title_winner,
)
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.stats import SeasonStats

TEAMS = 6
REGULAR = 6
WEEKS = REGULAR + 2  # four playoff teams: two one-week rounds
NFL = ("AAA", "BBB", "CCC")


def _schedule(teams: int, weeks: int) -> np.ndarray[Any, Any]:
    ring = list(range(teams))
    out = np.full((weeks, teams), -1, dtype=np.int64)
    for w in range(weeks):
        for a in range(teams // 2):
            x, y = ring[a], ring[teams - 1 - a]
            out[w, x], out[w, y] = y, x
        ring = [ring[0], ring[-1], *ring[1:-1]]
    return out


def _players(t: int) -> tuple[str, ...]:
    return (f"q{t}", f"r{t}", f"w{t}")


def _stats(weekly: list[dict[str, float]]) -> SeasonStats:
    ids = [p for t in range(TEAMS + 1) for p in _players(t)]
    positions = {p: {"q": Position.QB, "r": Position.RB, "w": Position.WR}[p[0]] for p in ids}
    return SeasonStats(
        points=tuple(weekly),
        positions=positions,
        teams_playing=tuple(frozenset(NFL) for _ in weekly),
        teams_seen={p: ((0, NFL[i % 3]),) for i, p in enumerate(ids)},
        preseason={p: 10.0 + int(p[1:]) for p in ids},
    )


def _season(
    hash_: str = "x", *, future: float = 0.0, moved_in_week: int | None = None
) -> tuple[LeagueSeason, SeasonStats]:
    """A complete season; ``future``: added to every point from week 4 on (a change
    a state after week 3 must not see); ``moved_in_week``: team 1 swaps its WR for the
    free one (team 6's ids) from that week on."""
    rng = np.random.default_rng(7)
    schedule = _schedule(TEAMS, REGULAR)
    weekly: list[dict[str, float]] = []
    weeks = []
    for w in range(WEEKS):
        bump = future if w >= 3 else 0.0
        scores = {
            p: round(float(10 + int(p[1:]) + rng.normal(0, 4)) + bump, 1)
            for t in range(TEAMS + 1)
            for p in _players(t)
        }
        weekly.append(scores)
        row = []
        for t in range(TEAMS):
            players = _players(t)
            if t == 0 and moved_in_week is not None and w + 1 >= moved_in_week:
                players = (players[0], players[1], f"w{TEAMS}")
            opp = int(schedule[w, t]) if w < REGULAR else (t ^ 1)
            row.append(
                TeamWeek(
                    roster_id=t + 1,
                    matchup_id=min(t, opp) + 1,
                    points=round(sum(scores[p] for p in players), 1),
                    starters=players,
                    players=players,
                )
            )
        weeks.append(Week(week=w + 1, teams=tuple(row)))
    season = LeagueSeason(
        league_hash=hash_,
        season="2025",
        kind=LeagueKindCode.REDRAFT,
        teams=TEAMS,
        roster_positions=("QB", "RB", "WR", "BN"),
        scoring={},
        settings={"playoff_week_start": REGULAR + 1, "playoff_teams": 4},
        rosters=tuple(TeamRecord(roster_id=t + 1) for t in range(TEAMS)),
        weeks=tuple(weeks),
    )
    return season, _stats(weekly)


def test_the_state_after_week_three_reads_nothing_later() -> None:
    a, stats_a = _season()
    b, stats_b = _season(future=500.0)
    sa = state_at(a, Knowledge(stats_a), 3)
    sb = state_at(b, Knowledge(stats_b), 3)
    assert sa.played == 3
    assert sa.remaining == WEEKS - 3
    assert (sa.points == sb.points).all()
    assert sa.rosters == sb.rosters
    assert sa.wire == sb.wire
    run_a, run_b = simulate_from_week(sa, sims=100), simulate_from_week(sb, sims=100)
    assert (run_a.playoffs == run_b.playoffs).all()
    # A week later the bump is seen.
    assert (
        state_at(a, Knowledge(stats_a), 4).points != state_at(b, Knowledge(stats_b), 4).points
    ).any()


def test_the_state_holds_each_teams_roster_and_the_wire() -> None:
    season, stats = _season(moved_in_week=3)
    state = state_at(season, Knowledge(stats), 3)
    assert [p.player_id for p in state.rosters[0]] == ["q0", "r0", f"w{TEAMS}"]
    assert all(len(p.plays) == state.remaining for team in state.rosters for p in team)
    # The free players are team 6's ids that nobody holds now (its WR was picked up).
    assert state.wire[Position.QB] == 0.0  # one free QB: fewer than the third best
    assert state.rosters[2][0].per_game > 0


def test_a_week_not_yet_played_is_refused() -> None:
    season, stats = _season()
    with pytest.raises(NotASeasonError):
        state_at(season, Knowledge(stats), WEEKS)


def test_the_title_winner_is_one_of_the_playoff_teams() -> None:
    season, _ = _season()
    games, _, _ = games_of(season)
    assert 0 <= title_winner(games) < TEAMS


def test_calibration_runs_and_scores_both_odds_and_moves() -> None:
    seasons = [_season(h, moved_in_week=4) for h in ("a", "b", "c")]
    stats = {s.league_hash: st for s, st in seasons}
    result = calibrate_moves(
        [s for s, _ in seasons], lambda s: stats[s.league_hash], weeks=(3,), sims=100
    )
    assert result.seasons == 3  # none of these hashes is sealed
    scores = result.roster[("playoffs", 3)]
    assert len(scores.predicted) == TEAMS * 3
    assert len(result.deltas) == 3  # team 1's pickup before week 4, in each league
    assert len(result.title_deltas) == 3
    assert "title change" in result.report()
    assert "Brier" in result.report()


def test_an_incomplete_season_is_skipped() -> None:
    season, stats = _season()
    cut = season.model_copy(update={"weeks": season.weeks[:5]})
    result = calibrate_moves([cut], lambda s: stats, weeks=(3,), sims=50)
    assert result.seasons == 0
    assert sum(result.skipped.values()) == 1


def test_a_bad_part_is_refused() -> None:
    with pytest.raises(ValueError, match="part"):
        calibrate_moves([], lambda s: _season()[1], part="final")


def test_the_cli_prints_and_writes_the_check(tmp_path: Any, capsys: Any) -> None:
    import argparse

    from ontheclock.waivers import cli

    seasons = [_season(h, moved_in_week=4) for h in ("a", "b")]
    stats = {s.league_hash: st for s, st in seasons}
    out = tmp_path / "odds" / "check.txt"
    args = argparse.Namespace(part=None, out=out)
    assert cli._odds(args, [s for s, _ in seasons], lambda s: stats[s.league_hash]) == 0
    printed = capsys.readouterr().out
    assert "Brier roster" in printed
    assert out.read_text().startswith(printed.strip().splitlines()[0])


def test_seasons_left_out_say_why() -> None:
    plain, stats = _season("a")
    best_ball = plain.model_copy(update={"best_ball": True})
    no_playoffs = plain.model_copy(update={"settings": {}})
    odd_slot = plain.model_copy(update={"roster_positions": ("QB", "XYZ")})
    result = calibrate_moves(
        [best_ball, no_playoffs, odd_slot], lambda s: stats, weeks=(3,), sims=20
    )
    assert result.skipped == {"best ball": 1, "not a season": 1, "no state": 1}
    # The tune or test half only, never the other.
    tune = calibrate_moves([plain], lambda s: stats, part="tune", weeks=(3,), sims=20)
    test = calibrate_moves([plain], lambda s: stats, part="test", weeks=(3,), sims=20)
    assert tune.seasons + test.seasons == 1


def test_sealed_leagues_are_never_read() -> None:
    from ontheclock.playoffodds.moves_backtest import _Key
    from ontheclock.sealed import is_sealed

    sealed = next(h for h in (f"s{i}" for i in range(500)) if is_sealed(_Key(h)))
    season, stats = _season(sealed)
    result = calibrate_moves([season], lambda s: stats, weeks=(3,), sims=20)
    assert result.skipped == {"sealed": 1}


def test_rosters_of_the_wrong_length_are_refused() -> None:
    season, stats = _season()
    with pytest.raises(ValueError, match="one entry per team"):
        state_at(season, Knowledge(stats), 3, rosters=[("q0",)])
