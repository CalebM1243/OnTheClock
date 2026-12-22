"""Trade ideas (docs/TRADES.md): the look-alike model, the finder and its backtest.

``fixtures/trade_finder/parity.json`` holds 200 made-up trades with the inputs the
research code built for them and the scores the original fitted model gave them.
"""

from __future__ import annotations

import json
import time
import zlib
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from ontheclock.cli import main
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.inseason.seasons import LeagueSeason, TeamRecord, TeamWeek, Week
from ontheclock.trades import cli as trades_cli
from ontheclock.trades import finder
from ontheclock.trades.analysis import TradeError, analyze_trade
from ontheclock.trades.finder_backtest import (
    Outcome,
    decide,
    decisions,
    payoff,
    run_finder_backtest,
    select,
    summary,
    usable,
)
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.lookalike import (
    Board,
    Model,
    lineup_totals,
    load_model,
)
from ontheclock.trades.points import PlayerPoints
from ontheclock.trades.sleeper import adp_of
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.live_form import LiveForm
from ontheclock.waivers.stats import SeasonStats
from tests.trade_helpers import make_league

PARITY = json.loads(
    (Path(__file__).parent.parent / "fixtures" / "trade_finder" / "parity.json").read_text()
)
SEATS = (
    RosterSlot.QB,
    RosterSlot.RB,
    RosterSlot.RB,
    RosterSlot.WR,
    RosterSlot.WR,
    RosterSlot.TE,
    RosterSlot.FLEX,
    RosterSlot.K,
    RosterSlot.DEF,
)
SHAPE = {
    Position.QB: (3, 18.0),
    Position.RB: (6, 12.0),
    Position.WR: (6, 12.0),
    Position.TE: (2, 9.0),
    Position.K: (1, 8.0),
    Position.DEF: (1, 7.0),
}
"""Players per team at each position and their typical points."""


# ------------------------------------------------------------------- the model


def _board(raw: Mapping[str, Any]) -> Board:
    floats = ("per_game", "preseason", "average", "last", "adp", "chance")
    arrays = {name: np.array(raw[name], dtype=np.float64) for name in floats}
    return Board(
        week=raw["week"],
        pos=np.array(raw["pos"], dtype=np.int64),
        free=np.array(raw["free"], dtype=bool),
        rosters={t: np.array(x, dtype=np.int64) for t, x in raw["rosters"].items()},
        seats=np.array(raw["seats"], dtype=bool),
        wire_per_game=np.array(raw["wire"], dtype=np.float64),
        **arrays,
    )


def test_inputs_and_scores_match_the_research_code_and_the_fitted_model() -> None:
    model = load_model()
    assert model.floor == pytest.approx(PARITY["floor"])
    checked = 0
    for raw in PARITY["boards"]:
        board = _board(raw)
        for trade in raw["trades"]:
            me, other = str(trade["me"]), str(trade["other"])
            gives = np.array([trade["gives"]], dtype=np.int64)
            gets = np.array([trade["gets"]], dtype=np.int64)
            theirs = board.features(other, me, gives, gets)
            mine = board.features(me, other, gets, gives)
            np.testing.assert_allclose(theirs[0], trade["inputs"][0], rtol=0, atol=1e-5)
            np.testing.assert_allclose(mine[0], trade["inputs"][1], rtol=0, atol=1e-5)
            score = model.score(board, me, other, gives, gets)
            assert score[0] == pytest.approx(trade["score"], abs=1e-6)
            checked += 1
    assert checked == 200


def test_the_model_refuses_the_wrong_number_of_inputs() -> None:
    with pytest.raises(ValueError, match="inputs"):
        load_model().decision(np.zeros((1, 3), dtype=np.float32))


def test_an_empty_roster_is_worth_the_wire() -> None:
    wire = np.array([10.0, 5.0])
    seats = np.array([[True, False], [True, True]])
    nobody = np.zeros((2, 0))
    got = lineup_totals(nobody, nobody.astype(np.int64), wire, seats)
    assert got.tolist() == [20.0, 20.0]


# ---------------------------------------------------------------- the lineups


@pytest.mark.parametrize(
    "seats",
    [
        SEATS,
        (RosterSlot.QB, RosterSlot.RB, RosterSlot.FLEX, RosterSlot.SUPER_FLEX),
        (RosterSlot.WR, RosterSlot.REC_FLEX, RosterSlot.FLEX, RosterSlot.DL),
    ],
)
def test_lineups_worked_out_at_once_match_one_by_one(seats: tuple[RosterSlot, ...]) -> None:
    rng = np.random.default_rng(1)
    for _ in range(3):
        league = _random_league(rng, seats=seats)
        lineups = Lineups(PlayerPoints(league))
        for team in league.teams:
            roster = sorted(team.players)
            assert lineups._matrix is not None
            assert lineups.points(roster) == pytest.approx(
                lineups._total_one_by_one(roster), abs=1e-6
            )


def test_crossing_flex_seats_are_left_to_the_exact_lineup() -> None:
    league = make_league(seats=(RosterSlot.WRRB_FLEX, RosterSlot.REC_FLEX))
    lineups = Lineups(PlayerPoints(league))
    assert lineups._matrix is None
    assert lineups.points(league.teams[0].players) > 0


def _random_league(rng: np.random.Generator, *, seats: tuple[RosterSlot, ...]) -> TradeLeague:
    players = {}
    for i in range(60):
        position = list(SHAPE)[int(rng.integers(len(SHAPE)))]
        points = float(rng.uniform(-1, 25))
        players[f"p{i}"] = LivePlayer(f"p{i}", f"p{i}", position, "KC", None, points, points)
    teams = tuple(
        TradeTeam(str(t), f"Team {t}", tuple(f"p{i}" for i in range(t * 12, t * 12 + 12)))
        for t in range(4)
    )
    return TradeLeague(
        week=12,
        regular_weeks=14,
        playoff_teams=2,
        playoff_weeks=2,
        seats=seats,
        roster_cap=12,
        players=players,
        teams=teams,
        free=frozenset(f"p{i}" for i in range(48, 60)),
    )


# ------------------------------------------------------------------- a season


def season_stats(
    teams: int, *, weeks: int = 14, seed: int = 3
) -> tuple[SeasonStats, dict[int, list[str]]]:
    """A made-up season for ``teams`` teams and some free agents, and each team's
    roster."""
    rng = np.random.default_rng(seed)
    positions: dict[str, Position] = {}
    level: dict[str, float] = {}
    rosters: dict[int, list[str]] = {t: [] for t in range(1, teams + 1)}
    for position, (count, typical) in SHAPE.items():
        ids = [f"{position.value}{i}" for i in range(count * teams + 14)]
        for i, player_id in enumerate(ids):
            positions[player_id] = position
            level[player_id] = float(max(1.0, rng.normal(typical, 4.0)))
            if i < count * teams:
                rosters[i % teams + 1].append(player_id)
    points = tuple(
        {p: float(max(0.0, level[p] + rng.normal(0, 3))) for p in positions if rng.random() > 0.08}
        for _ in range(weeks)
    )
    stats = SeasonStats(
        points=points,
        positions=positions,
        teams_playing=tuple(frozenset({"AAA"}) for _ in range(weeks)),
        teams_seen={p: ((0, "AAA"),) for p in positions},
        preseason=dict(level),
        active=tuple(frozenset(week) for week in points),
        points_per_reception=1.0,
    )
    return stats, rosters


def season_league(
    teams: int = 8, *, week: int = 6, stats: SeasonStats | None = None
) -> tuple[TradeLeague, SeasonStats]:
    made, rosters = season_stats(teams)
    stats = stats or made
    players = {
        p: LivePlayer(p, p, position, "AAA", None, stats.preseason[p], stats.preseason[p])
        for p, position in stats.positions.items()
    }
    on_teams = {p for roster in rosters.values() for p in roster}
    league = TradeLeague(
        week=week,
        regular_weeks=14,
        playoff_teams=4,
        playoff_weeks=3,
        seats=SEATS,
        roster_cap=sum(count for count, _ in SHAPE.values()),
        players=players,
        teams=tuple(TradeTeam(str(t), f"Team {t}", tuple(r)) for t, r in rosters.items()),
        free=frozenset(players) - on_teams,
        outlook=Knowledge(stats),
        adp={p: float(i + 1) for i, p in enumerate(sorted(players))},
    )
    return league, stats


def _any_model() -> Model:
    """The fitted model with no bar to clear, so that the finder's other rules decide."""
    return replace(load_model(), floor=-np.inf)


def _trades(ideas: list[finder.Idea]) -> list[tuple[str, tuple[str, ...], tuple[str, ...]]]:
    return [(i.team_id, i.gives, i.gets) for i in ideas]


def test_every_idea_follows_the_rules_and_matches_the_analyzer() -> None:
    league, _ = season_league()
    ideas = finder.find_trades(league, "1", model=_any_model())
    assert 1 <= len(ideas) <= finder.IDEAS_SHOWN
    assert len({i.team_id for i in ideas}) == len(ideas)
    assert [i.mine_per_week for i in ideas] == sorted(
        (i.mine_per_week for i in ideas), reverse=True
    )
    mine = set(league.team("1").players)  # type: ignore[union-attr]
    for idea in ideas:
        theirs = set(league.team(idea.team_id).players)  # type: ignore[union-attr]
        assert set(idea.gives) <= mine
        assert set(idea.gets) <= theirs
        assert (len(idea.gives), len(idea.gets)) in {(1, 1), (2, 1), (1, 2)}
        for player in (*idea.gives, *idea.gets):
            assert league.players[player].position not in (Position.K, Position.DEF)
        assert idea.mine_per_week > 0
        assert idea.theirs_per_week >= -finder.OTHER_TEAM_COST
        analyzed = analyze_trade(league, "1", idea.team_id, idea.gives, idea.gets)
        assert analyzed.sides[0].value == pytest.approx(idea.sides[0].value)
        assert analyzed.sides[1].value == pytest.approx(idea.sides[1].value)


def test_only_trades_that_look_real_are_suggested() -> None:
    league, _ = season_league()
    model = load_model()
    points = PlayerPoints(league)
    table = finder._table(league, points, Lineups(points))
    index = {p: i for i, p in enumerate(table.ids)}
    for idea in finder.find_trades(league, "1"):
        gives, gets = (
            np.array([([index[p] for p in ids] + [-1])[:2]], dtype=np.int64)
            for ids in (idea.gives, idea.gets)
        )
        score = model.score(table.board, "1", idea.team_id, gives, gets)
        assert score[0] >= model.floor
    nothing = replace(model, floor=np.inf)
    assert finder.find_trades(league, "1", model=nothing) == []


def test_no_game_from_the_deciding_week_on_changes_a_suggestion() -> None:
    league, stats = season_league(week=6)
    before = finder.find_trades(league, "2", model=_any_model())
    assert before
    changed = tuple(
        week if number < 6 else {p: 100.0 - v for p, v in week.items()}
        for number, week in enumerate(stats.points, start=1)
    )
    later, _ = season_league(week=6, stats=replace(stats, points=changed))
    after = finder.find_trades(later, "2", model=_any_model())
    assert _trades(after) == _trades(before)
    assert [i.mine_per_week for i in after] == [i.mine_per_week for i in before]


@pytest.mark.parametrize(
    ("change", "reason", "hidden"),
    [
        ({"redraft": False}, "redraft", True),
        ({"deadline_week": 5}, "deadline", True),
        ({"week": 14}, "nearly over", True),
        ({"week": 3}, "week 4", False),
        ({"outlook": None}, "stats", False),
    ],
)
def test_leagues_that_get_no_ideas(change: dict[str, Any], reason: str, hidden: bool) -> None:
    league = replace(season_league()[0], **change)
    said = finder.unavailable(league)
    assert said is not None
    assert reason in said
    assert finder.hidden(league) is hidden
    assert finder.find_trades(league, "1") == []


def test_the_deadline_week_itself_is_open() -> None:
    assert finder.unavailable(replace(season_league()[0], deadline_week=6)) is None


def test_a_team_that_is_not_there_or_too_small() -> None:
    league, _ = season_league()
    with pytest.raises(TradeError):
        finder.find_trades(league, "99")
    small = tuple(
        replace(t, players=t.players[:5]) if t.team_id == "1" else t for t in league.teams
    )
    assert finder.find_trades(replace(league, teams=small), "1") == []


def test_it_gives_up_at_the_time_limit() -> None:
    league, _ = season_league()
    with pytest.raises(TimeoutError):
        finder.find_trades(league, "1", until=time.monotonic() - 1)


@pytest.mark.timeout(60)
def test_a_big_league_answers_in_time() -> None:
    league, _ = season_league(14, week=4)
    assert len(league.teams[0].players) == 19
    for model in (load_model(), _any_model()):
        started = time.monotonic()
        finder.find_trades(league, "1", model=model)
        assert time.monotonic() - started < 10.0


def test_draft_positions_follow_the_kind_of_league() -> None:
    adps = {"adp_2qb": 1.0, "adp_ppr": 2.0, "adp_half_ppr": 3.0, "adp_std": 4.0}
    rows: Any = [SimpleNamespace(player_id="x", stats=adps)]
    assert adp_of(rows, ppr=1.0, superflex=True) == {"x": 1.0}
    assert adp_of(rows, ppr=1.0, superflex=False) == {"x": 2.0}
    assert adp_of(rows, ppr=0.5, superflex=False) == {"x": 3.0}
    assert adp_of(rows, ppr=0.0, superflex=False) == {"x": 4.0}


# --------------------------------------------------------------- the backtest


def made_season(league_hash: str, **overrides: Any) -> tuple[LeagueSeason, SeasonStats]:
    stats, rosters = season_stats(8)
    weeks = []
    for week in range(1, 15):
        teams = tuple(
            TeamWeek(
                roster_id=t,
                matchup_id=(t + 1) // 2,
                points=0.0,
                starters=tuple(r[:2]),
                players=tuple(r),
                player_points={p: stats.week_points(week).get(p, 0.0) for p in r},
            )
            for t, r in rosters.items()
        )
        weeks.append(Week(week=week, teams=teams, transactions=()))
    fields: dict[str, Any] = {
        "league_hash": league_hash,
        "season": "2025",
        "kind": "redraft",
        "teams": 8,
        "roster_positions": tuple(s.value for s in SEATS) + ("BN",) * 10,
        "scoring": {"rec": 1.0},
        "settings": {"playoff_week_start": 15.0},
        "rosters": tuple(TeamRecord(roster_id=t, owner_hash=f"{t:016x}") for t in rosters),
        "weeks": tuple(weeks),
    }
    return LeagueSeason(**(fields | overrides)), stats


def _decided_hash() -> str:
    """A league hash with at least one decision week."""
    return next(h for n in range(100) if decisions(h := f"{n:016x}", 14))


def test_decision_weeks_are_picked_by_league_and_week() -> None:
    name = _decided_hash()
    for week, seed in decisions(name, 14):
        assert seed == zlib.crc32(f"{name}{week}".encode())
        assert seed % 4 == 0
    assert all(week < 5 for week, _ in decisions(name, 5))


def test_the_backtest_suggests_and_pays_off() -> None:
    season, stats = made_season(_decided_hash())
    outcomes = decide(season, stats, [])
    assert outcomes
    offered = [o for o in outcomes if o.offered]
    text = summary(outcomes, draws=50)
    assert f"team-weeks {len(outcomes)}, with a suggestion {len(offered)}" in text
    if offered:
        assert "real, you:" in text
        assert all(o.planned_mine > 0 and o.planned_theirs >= -2.0 for o in offered)
    assert summary([], draws=10) == "team-weeks 0, with a suggestion 0"


def test_payoff_is_the_real_points_the_new_roster_adds() -> None:
    league, stats = season_league(week=6)
    roster = set(league.teams[0].players)
    best_free = max(
        (p for p in league.free if stats.positions[p] is Position.RB),
        key=lambda p: stats.preseason[p],
    )
    knowledge = Knowledge(stats)
    assert payoff(league, stats, knowledge.per_game, roster, roster) == 0.0
    less = payoff(league, stats, knowledge.per_game, roster, roster - {"RB0"})
    assert less <= 0.0
    swapped = (roster - {"RB0"}) | {best_free}
    assert payoff(league, stats, knowledge.per_game, roster, swapped) != 0.0


def test_the_backtest_reads_only_usable_leagues_of_one_part(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seasons = [made_season(f"{n:016x}")[0] for n in range(12)]
    other = made_season("f" * 16, best_ball=True)[0]
    assert not usable(other, "2025")
    assert not usable(seasons[0], "2024")
    tune = list(select([other, *seasons], "2025", "tune", 100))
    test = list(select([other, *seasons], "2025", "test", 100))
    assert other not in tune + test
    assert not {s.league_hash for s in tune} & {s.league_hash for s in test}
    assert len(list(select(seasons, "2025", "tune", 2))) <= 2


def test_one_worker_and_two_agree() -> None:
    season, _ = made_season(_decided_hash())
    rows: list[Any] = []
    weekly: list[list[Any]] = [[] for _ in range(14)]
    assert run_finder_backtest([], weekly, rows) == []
    one = run_finder_backtest([season], weekly, rows)
    two = run_finder_backtest([season], weekly, rows, workers=2)
    assert one == two


def test_the_live_estimate_is_read_too() -> None:
    league, stats = season_league()
    hurt = replace(league.players["RB0"], injury="Out")
    bye = replace(league.players["RB1"], team="BBB")
    players = {**league.players, "RB0": hurt, "RB1": bye}
    live = LiveForm(
        league.week,
        Knowledge(stats),
        players,
        sleeper_weight=1.0,
        playing=frozenset({"AAA"}),
    )
    assert live.play_chance("RB0") == 0.0  # ruled out
    assert live.play_chance("RB1") == 0.0  # no game this week
    assert live.play_chance("nobody") == 0.0
    assert 0.0 < live.play_chance("RB2") <= 1.0
    league = replace(league, players=players, outlook=live)
    assert finder.unavailable(league) is None
    ideas = finder.find_trades(league, "1", model=_any_model())
    assert ideas
    assert all(i.mine_per_week > 0 for i in ideas)


def test_the_command_reads_the_files_and_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    season, _ = made_season(_decided_hash())
    (tmp_path / "seasons.jsonl").write_text(season.model_dump_json() + "\n")
    (tmp_path / "projections.json").write_text("[]")
    (tmp_path / "2025-w01.json").write_text("[]")
    part = "tune" if list(select([season], "2025", "tune", 1)) else "test"
    args = [
        "backtest", "trade-ideas", "--seasons", str(tmp_path / "seasons.jsonl"),
        "--season", "2025", "--weekly-stats", str(tmp_path),
        "--projections", str(tmp_path / "projections.json"), "--part", part, "--workers", "1",
        "--out", str(tmp_path / "rows.jsonl"),
    ]  # fmt: skip
    with pytest.raises(SystemExit, match="no 2025 decisions"):
        main(args)
    outcomes = [Outcome("a" * 16, 4, True, 3.0, -1.0, 2.0, -0.5, "1", "2", ("x",), ("y",))]
    monkeypatch.setattr(trades_cli, "run_finder_backtest", lambda *a, **k: outcomes)
    assert main(args) == 0
    assert "real, you: +2.00 points a week" in capsys.readouterr().out
    [row] = (tmp_path / "rows.jsonl").read_text().splitlines()
    assert json.loads(row)["gives"] == ["x"]
