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
from ontheclock.trades.payoff import payoff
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
    assert [i.finder_mine_per_week for i in ideas] == sorted(
        (i.finder_mine_per_week for i in ideas), reverse=True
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
        assert idea.finder_theirs_per_week >= -finder.OTHER_TEAM_COST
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
    assert [i.finder_mine_per_week for i in after] == [i.finder_mine_per_week for i in before]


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
    assert all(len(o.later) <= 2 for o in outcomes)
    assert summary([], draws=10) == "team-weeks 0, with a suggestion 0"


def test_the_summary_reports_the_later_ideas_where_there_were_any() -> None:
    def row(name: str, later: tuple[tuple[float, float], ...]) -> Outcome:
        return Outcome(name, 4, True, 3.0, -1.0, 2.0, -0.5, "1", "2", ("x",), ("y",), later)

    text = summary([row("a", ((1.0, -1.0), (5.0, 0.0))), row("b", ((3.0, -3.0),))], draws=50)
    assert "idea 2: 2 team-weeks had one" in text
    assert "idea 2 real, you: +2.00 points a week" in text
    assert "idea 2 real, other team: -2.00 points a week" in text
    assert "idea 3: 1 team-weeks had one" in text
    assert "idea 3 real, you: +5.00 points a week" in text
    assert "idea 2" not in summary([row("a", ())], draws=50)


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
    assert all(i.finder_mine_per_week > 0 for i in ideas)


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


# ------------------------------------------- the measured numbers, one at a time

RB = 1
"""The position index of a running back (QB, RB, WR, TE, K, DEF)."""


def _quick_table(mine: int, theirs: Mapping[str, int]) -> Any:
    """Just what the shortlist reads: running backs, ``mine`` of them on team "1"."""
    sizes = {"1": mine, **theirs}
    total = sum(sizes.values())
    rosters, at = {}, 0
    for team, size in sizes.items():
        rosters[team] = np.arange(at, at + size)
        at += size
    board = SimpleNamespace(
        rosters=rosters, pos=np.full(total, RB), seats=np.zeros((0, 6), dtype=bool)
    )
    return SimpleNamespace(
        ids=[f"p{i}" for i in range(total)],
        board=board,
        expected=np.zeros(total),
        wire=np.zeros(6),
    )


def _quick_league(teams: list[str]) -> Any:
    return SimpleNamespace(teams=tuple(TradeTeam(t, t, ()) for t in teams))


class _Model:
    floor = 0.5

    def __init__(self, score: float = 0.5) -> None:
        self.value = score

    def score(self, board: Any, me: str, other: str, gives: Any, gets: Any) -> Any:
        return np.full(len(gives), self.value)


def _shortlisted(
    monkeypatch: pytest.MonkeyPatch,
    gain: float,
    cost: float,
    *,
    mine: int = 8,
    theirs: int = 8,
    score: float = 0.5,
    until: float | None = None,
) -> list[Any]:
    """The shortlist when every trade is worth ``gain`` to me and ``cost`` to them."""
    table = _quick_table(mine, {"2": theirs})

    def totals(values: Any, pos: Any, roster: Any, gives: Any, gets: Any, *_: Any) -> Any:
        if gives[0, 0] < 0:
            return np.zeros(1)
        return np.full(len(gives), gain if roster[0] == 0 else cost)

    monkeypatch.setattr(finder, "swapped_totals", totals)
    league = _quick_league(["1", "2"])
    me = league.teams[0]
    return finder._shortlist(league, table, me, _Model(score), until)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("gain", "cost", "score", "kept"),
    [
        (0.01, 0.0, 0.5, True),
        (0.0, 0.0, 0.5, False),
        (1.0, -2.25, 0.5, True),
        (1.0, -2.26, 0.5, False),
        (1.0, 0.0, 0.49, False),
    ],
)
def test_the_quick_rule_at_its_limits(
    monkeypatch: pytest.MonkeyPatch, gain: float, cost: float, score: float, kept: bool
) -> None:
    assert bool(_shortlisted(monkeypatch, gain, cost, score=score)) is kept


def test_the_shortlist_is_best_first(monkeypatch: pytest.MonkeyPatch) -> None:
    def totals(values: Any, pos: Any, roster: Any, gives: Any, *_: Any) -> Any:
        if gives[0, 0] < 0:
            return np.zeros(1)
        return np.arange(1.0, len(gives) + 1)  # each trade better than the one before

    monkeypatch.setattr(finder, "swapped_totals", totals)
    league = _quick_league(["1", "2"])
    table = _quick_table(8, {"2": 8})
    found = finder._shortlist(league, table, league.teams[0], _Model(0.5), None)  # type: ignore[arg-type]
    values = [quick.value for quick in found]
    assert len(set(values)) > 1
    assert values == sorted(values, reverse=True)


def test_the_best_sixty_go_to_the_analyzer(monkeypatch: pytest.MonkeyPatch) -> None:
    ideas, ran = _analyzed(monkeypatch, [("2", 0.0, 0.0)] * 60 + [("3", 9.0, 0.0)])
    assert (ideas, ran) == ([], 60)


@pytest.mark.parametrize(("theirs", "kept"), [(7, False), (8, True)])
def test_the_other_team_needs_eight_players(
    monkeypatch: pytest.MonkeyPatch, theirs: int, kept: bool
) -> None:
    assert bool(_shortlisted(monkeypatch, 1.0, 0.0, theirs=theirs)) is kept


def test_the_time_limit_itself_is_still_in_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(time, "monotonic", lambda: 100.0)
    assert _shortlisted(monkeypatch, 1.0, 0.0, until=100.0)
    with pytest.raises(TimeoutError):
        _shortlisted(monkeypatch, 1.0, 0.0, until=99.9)


def _analyzed(
    monkeypatch: pytest.MonkeyPatch,
    values: list[tuple[str, float, float]],
    *,
    mine: int = 8,
    shown: dict[int, float] | None = None,
) -> tuple[list[finder.Idea], int]:
    """The ideas, and how often the analyzer ran, when the shortlist is one trade per
    ``(team, my points a week, their points a week)``."""
    league, _ = season_league(week=6)
    weeks = PlayerPoints(league).window()
    me = league.team("1")
    assert me is not None
    teams = {t.team_id: t for t in league.teams}
    shortlist = [
        finder._Quick(0.0, teams[team], (f"give{n}",), (f"get{n}",))
        for n, (team, _, _) in enumerate(values)
    ]
    ran: list[int] = []

    def sides(lineups: Any, a: Any, b: Any, give: frozenset[str], get: frozenset[str]) -> Any:
        ran.append(1)
        n = int(next(iter(give)).removeprefix("give"))
        _, gain, theirs = values[n]
        return (
            SimpleNamespace(
                value=(shown or {}).get(n, gain) * weeks,
                finder_value=gain * weeks,
                gives=tuple(give),
                gets=tuple(get),
                dropped=(),
            ),
            SimpleNamespace(value=theirs * weeks, finder_value=theirs * weeks),
        )

    table = _quick_table(mine, {"2": 8})
    monkeypatch.setattr(finder, "_table", lambda *a: table)
    monkeypatch.setattr(finder, "_shortlist", lambda *a: shortlist)
    monkeypatch.setattr(finder, "trade_sides", sides)
    return finder.find_trades(league, "1", model=_any_model()), len(ran)


_Trade = tuple[tuple[str, ...], tuple[str, ...]]


def _dropping(
    monkeypatch: pytest.MonkeyPatch,
    shortlist: list[_Trade],
    dropped: dict[_Trade, tuple[str, ...]],
    exclude: tuple[tuple[frozenset[str], frozenset[str]], ...] = (),
    get: str | None = None,
) -> tuple[list[_Trade], list[_Trade]]:
    """The ideas, and the trades the analyzer ran on, when each trade in ``dropped``
    makes the person drop those players. ``exclude``: trades the person marked."""
    league, _ = season_league(week=6)
    weeks = PlayerPoints(league).window()
    other = league.team("2")
    assert other is not None
    found = [finder._Quick(0.0, other, gives, gets) for gives, gets in shortlist]
    ran: list[_Trade] = []

    def sides(lineups: Any, a: Any, b: Any, give: frozenset[str], get: frozenset[str]) -> Any:
        trade = (tuple(sorted(give)), tuple(sorted(get)))
        ran.append(trade)
        mine = SimpleNamespace(
            value=1.0 * weeks,
            finder_value=1.0 * weeks,
            gives=trade[0],
            gets=trade[1],
            dropped=dropped.get(trade, ()),
        )
        return mine, SimpleNamespace(value=0.0, finder_value=0.0)

    table = _quick_table(8, {"2": 8})
    monkeypatch.setattr(finder, "_table", lambda *a: table)
    monkeypatch.setattr(finder, "_shortlist", lambda *a: found)
    monkeypatch.setattr(finder, "trade_sides", sides)
    ideas = finder.find_trades(league, "1", model=_any_model(), exclude=exclude, get=get)
    return [(i.gives, i.gets) for i in ideas], ran


_TWO: _Trade = (("a",), ("x", "y"))
_ONE: _Trade = (("a",), ("x",))


def test_a_trade_that_drops_a_received_player_becomes_the_one_without_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ideas, ran = _dropping(monkeypatch, [_TWO, _ONE], {_TWO: ("y",)})
    assert ideas == [_ONE]
    assert ran == [_TWO, _ONE]  # not run a second time when its own turn comes


def test_a_trade_already_analyzed_is_not_analyzed_again_as_the_simpler_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ideas, ran = _dropping(monkeypatch, [_ONE, _TWO], {_TWO: ("y",)})
    assert ideas == [_ONE]
    assert ran == [_ONE, _TWO]


def test_a_marked_trade_does_not_come_back_as_the_simpler_one_of_another(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marked = ((frozenset({"a"}), frozenset({"x"})),)
    # _TWO would drop y, so the one without him is offered instead; that one is marked
    ideas, ran = _dropping(monkeypatch, [_TWO, _ONE], {_TWO: ("y",)}, marked)
    assert ideas == []
    assert _ONE not in ran
    # nothing marked: it is offered
    assert _dropping(monkeypatch, [_TWO, _ONE], {_TWO: ("y",)})[0] == [_ONE]


def test_the_time_limit_holds_between_analyzer_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    league, _ = season_league(week=6)
    other = league.team("2")
    assert other is not None
    clock = [0.0]

    def shortlist(*_: Any) -> list[Any]:
        clock[0] = 2.0  # the time runs out once the shortlist is made
        return [finder._Quick(0.0, other, *_ONE)]

    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(finder, "_table", lambda *a: _quick_table(8, {"2": 8}))
    monkeypatch.setattr(finder, "_shortlist", shortlist)
    with pytest.raises(TimeoutError):
        finder.find_trades(league, "1", model=_any_model(), until=1.0)


def test_the_simpler_trade_is_found_beyond_the_best_sixty(monkeypatch: pytest.MonkeyPatch) -> None:
    others: list[_Trade] = [(("a",), (f"z{n}", "w")) for n in range(59)]
    dropped: dict[_Trade, tuple[str, ...]] = {trade: ("w",) for trade in others}
    dropped[_TWO] = ("y",)
    ideas, _ = _dropping(monkeypatch, [_TWO, *others, _ONE], dropped)
    assert ideas == [_ONE]


@pytest.mark.parametrize(
    ("shortlist", "dropped"),
    [
        ([_TWO], {_TWO: ("y",)}),  # the simpler trade didn't clear the quick rules
        ([_TWO], {_TWO: ("x", "y")}),  # nothing of theirs would be kept
        ([_TWO, _ONE], {_TWO: ("y",), _ONE: ("x",)}),  # it drops its player too
        ([_ONE], {_ONE: ("x",)}),
    ],
)
def test_no_idea_drops_a_player_it_receives(
    monkeypatch: pytest.MonkeyPatch,
    shortlist: list[_Trade],
    dropped: dict[_Trade, tuple[str, ...]],
) -> None:
    assert _dropping(monkeypatch, shortlist, dropped)[0] == []


def test_dropping_one_of_your_own_players_is_still_offered(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _dropping(monkeypatch, [_TWO], {_TWO: ("bench",)})[0] == [_TWO]


@pytest.mark.parametrize(
    ("gain", "theirs", "kept"),
    [(0.01, 0.0, True), (0.0, 0.0, False), (1.0, -2.0, True), (1.0, -2.01, False)],
)
def test_the_analyzer_rule_at_its_limits(
    monkeypatch: pytest.MonkeyPatch, gain: float, theirs: float, kept: bool
) -> None:
    ideas, _ = _analyzed(monkeypatch, [("2", gain, theirs)])
    assert bool(ideas) is kept


def test_the_analyzer_stops_after_twenty_five_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    # the best trade comes 26th, after the run has stopped
    values = [("2", 1.0, 0.0)] * 25 + [("3", 9.0, 0.0)]
    ideas, ran = _analyzed(monkeypatch, values)
    assert ran == 25
    assert [i.team_id for i in ideas] == ["2"]
    failing = [("2", -1.0, 0.0)] * 30
    assert _analyzed(monkeypatch, failing + values)[1] == 55


def test_three_ideas_each_with_another_team_best_first(monkeypatch: pytest.MonkeyPatch) -> None:
    values = [
        ("2", 1.0, 0.0),
        ("2", 5.0, 0.0),
        ("3", 2.0, 0.0),
        ("4", 4.0, 0.0),
        ("5", 3.0, 0.0),
    ]
    ideas, _ = _analyzed(monkeypatch, values)
    assert [(i.team_id, i.finder_mine_per_week) for i in ideas] == [
        ("2", 5.0),
        ("4", 4.0),
        ("5", 3.0),
    ]


@pytest.mark.parametrize(("mine", "kept"), [(7, False), (8, True)])
def test_my_team_needs_eight_players(
    monkeypatch: pytest.MonkeyPatch, mine: int, kept: bool
) -> None:
    ideas, _ = _analyzed(monkeypatch, [("2", 1.0, 0.0)], mine=mine)
    assert bool(ideas) is kept


@pytest.mark.parametrize(
    ("week", "deadline", "open_", "hidden"),
    [
        (3, None, False, False),
        (4, None, True, False),
        (13, None, True, False),  # two regular-season weeks left
        (14, None, False, True),  # one
        (6, 6, True, False),
        (7, 6, False, True),
    ],
)
def test_the_weeks_ideas_are_shown_in(
    week: int, deadline: int | None, open_: bool, hidden: bool
) -> None:
    league = replace(season_league(week=week)[0], deadline_week=deadline)
    assert (finder.unavailable(league) is None) is open_
    assert finder.hidden(league) is hidden


def _inputs(
    monkeypatch: pytest.MonkeyPatch,
    later: Mapping[str, Mapping[int, float]],
    *,
    rates: Mapping[str, float] | None = None,
    free: int = 11,
    week: int = 6,
) -> Any:
    """The finder's table for players "a" (on a team) and free running backs, in
    ``week`` of 14, each playing this week with chance 0.25."""
    others = [f"f{i:02}" for i in range(free)]
    ids = ["a", *others]
    rates = rates or {"a": 10.0, **{p: float(i + 1) for i, p in enumerate(others)}}
    outlook = SimpleNamespace(
        per_game=lambda p, w: rates[p],
        outlook=lambda p, x, w: later.get(p, {}).get(x, 0.0),
    )
    stats = SimpleNamespace(
        week_points=lambda w: {"a": float(w)} if w != 2 else {}, preseason={"a": 7.0}
    )
    monkeypatch.setattr(finder, "_season", lambda league: (stats, lambda p: 0.25))
    league = SimpleNamespace(
        week=week,
        regular_weeks=14,
        players={p: SimpleNamespace(position=Position.RB) for p in ids},
        teams=(TradeTeam("1", "1", ("a",)),),
        free=frozenset(others),
        seats=(RosterSlot.RB,),
        adp={},
        outlook=outlook,
    )
    points = SimpleNamespace(window=lambda: 2, weekly=lambda p: (4.0, 6.0, 100.0))
    lineups = SimpleNamespace(wire={Position.RB: (2.0, 4.0)})
    return finder._table(league, points, lineups)  # type: ignore[arg-type]


def test_what_the_model_is_told_about_a_player(monkeypatch: pytest.MonkeyPatch) -> None:
    table = _inputs(monkeypatch, {})
    a = table.ids.index("a")
    board = table.board
    assert board.average[a] == pytest.approx((1 + 3 + 4 + 5) / 4)  # not week 2 or 6
    assert board.last[a] == 5.0
    assert board.preseason[a] == 7.0
    assert board.chance[a] == 0.25
    assert table.expected[a] == 5.0  # the weeks counted only
    assert table.wire.tolist() == [0.0, 3.0, 0.0, 0.0, 0.0, 0.0]
    # the ten best of eleven free agents worth 1 to 11 points a game
    assert board.wire_per_game.tolist() == [0.0, 6.5, 0.0, 0.0, 0.0, 0.0]
    assert _inputs(monkeypatch, {}, free=0).board.wire_per_game.tolist() == [0.0] * 6


@pytest.mark.parametrize(("week", "chance"), [(6, 0.25), (7, 0.8), (8, 0.8), (9, 0.25)])
def test_a_chance_to_play_looks_two_weeks_ahead(
    monkeypatch: pytest.MonkeyPatch, week: int, chance: float
) -> None:
    table = _inputs(monkeypatch, {"a": {week: 8.0}})
    assert table.board.chance[table.ids.index("a")] == pytest.approx(chance)


@pytest.mark.parametrize(("back", "chance"), [(14, 0.8), (15, 0.25)])
def test_a_chance_to_play_never_looks_past_the_regular_season(
    monkeypatch: pytest.MonkeyPatch, back: int, chance: float
) -> None:
    table = _inputs(monkeypatch, {"a": {back: 8.0}}, week=13)
    assert table.board.chance[table.ids.index("a")] == pytest.approx(chance)


def test_a_player_worth_nothing_has_no_chance(monkeypatch: pytest.MonkeyPatch) -> None:
    table = _inputs(monkeypatch, {"a": {7: 8.0}}, rates={"a": 0.0}, free=0)
    assert table.board.chance.tolist() == [0.0]


@pytest.mark.parametrize("outlook", [None, SimpleNamespace()])
def test_without_game_stats_there_is_no_table(outlook: Any) -> None:
    league = replace(season_league()[0], outlook=outlook)
    with pytest.raises(TradeError, match="game stats"):
        finder._table(league, None, None)  # type: ignore[arg-type]


def test_an_idea_showing_zero_or_less_is_skipped_for_the_next_that_passes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The finder chooses by its own blend, but the number shown for the user must be a
    gain: the best idea by the blend shows 0 here, so the next one is offered."""
    values = [("2", 5.0, 0.0), ("3", 4.0, 0.0), ("4", 3.0, 0.0)]
    ideas, _ = _analyzed(monkeypatch, values, shown={0: 0.0})
    assert [i.team_id for i in ideas] == ["3", "4"]
    assert all(i.mine_per_week > 0 for i in ideas)
    ideas, _ = _analyzed(monkeypatch, values, shown={0: -1.0, 1: 0.0})
    assert [i.team_id for i in ideas] == ["4"]
    # shown above 0 keeps it, and the blend still sets the order and the limits
    ideas, _ = _analyzed(monkeypatch, values, shown={0: 0.01})
    assert [i.team_id for i in ideas] == ["2", "3", "4"]


def _key(idea: finder.Idea) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    return idea.team_id, idea.gives, idea.gets


@pytest.mark.parametrize("part", [0, 1, 2])
@pytest.mark.parametrize("week", [4, 6, 9])
def test_choosing_is_the_same_as_before_except_ideas_that_show_nothing(
    monkeypatch: pytest.MonkeyPatch, week: int, part: int
) -> None:
    """Old rule: the shown number and the blend were one. Ranking and both cost limits
    by the blend are unchanged, so every old idea that shows a gain is still offered, in
    the same order. In three parts, each a third of the teams: all of them at once passed
    the 30 s limit on a slow runner (12-24)."""
    league, _ = season_league(week=week)
    teams = league.teams[part::3]
    assert teams
    new = {t.team_id: finder.find_trades(league, t.team_id, model=_any_model()) for t in teams}
    monkeypatch.setattr(finder.Idea, "mine_per_week", property(lambda i: i.finder_mine_per_week))
    old = {t.team_id: finder.find_trades(league, t.team_id, model=_any_model()) for t in teams}
    monkeypatch.undo()
    for team, before in old.items():
        kept = [_key(i) for i in before if i.sides[0].value > 0]
        chosen = [_key(i) for i in new[team]]
        assert [k for k in chosen if k in kept] == kept


# ------------------------------------------------------------- a player named (issue #778)


def _named_player(league: TradeLeague, kind: str) -> str:
    """A player the default ideas get (``kind`` "get") or give."""
    first = finder.find_trades(league, "1", model=_any_model())[0]
    return (first.gets if kind == "get" else first.gives)[0]


def _named_ideas(league: TradeLeague, kind: str, player: str) -> list[finder.Idea]:
    return finder.find_trades(
        league,
        "1",
        model=_any_model(),
        get=player if kind == "get" else None,
        give=player if kind == "give" else None,
    )


@pytest.mark.parametrize("kind", ["get", "give"])
def test_every_idea_for_a_named_player_has_him_and_passes_todays_limits(kind: str) -> None:
    league, _ = season_league()
    named = _named_player(league, kind)
    ideas = _named_ideas(league, kind, named)
    assert 1 <= len(ideas) <= finder.IDEAS_SHOWN
    assert len({_trades([i])[0] for i in ideas}) == len(ideas)  # different offers
    assert [i.finder_mine_per_week for i in ideas] == sorted(
        (i.finder_mine_per_week for i in ideas), reverse=True
    )
    for idea in ideas:
        assert named in (idea.gets if kind == "get" else idea.gives)
        assert idea.mine_per_week > 0
        assert idea.finder_mine_per_week > 0
        assert idea.finder_theirs_per_week >= -finder.OTHER_TEAM_COST
        assert not set(idea.gets) & set(idea.sides[0].dropped)
        assert (len(idea.gives), len(idea.gets)) in {(1, 1), (2, 1), (1, 2)}
        analyzed = analyze_trade(league, "1", idea.team_id, idea.gives, idea.gets)
        assert analyzed.sides[0].value == pytest.approx(idea.sides[0].value)


def test_offers_for_a_player_can_all_be_with_his_team() -> None:
    league, _ = season_league()
    named = _named_player(league, "get")
    ideas = finder.find_trades(league, "1", model=_any_model(), get=named)
    assert {i.team_id for i in ideas} == {
        next(t.team_id for t in league.teams if named in t.players)
    }


def test_naming_nobody_gives_exactly_the_same_ideas() -> None:
    league, _ = season_league()
    plain = finder.find_trades(league, "1", model=_any_model())
    again = finder.find_trades(league, "1", model=_any_model(), get=None, give=None)
    assert _trades(again) == _trades(plain)


def test_one_player_to_get_or_to_give_not_both() -> None:
    league, _ = season_league()
    with pytest.raises(ValueError, match="not both"):
        finder.find_trades(league, "1", model=_any_model(), get="a", give="b")


@pytest.mark.parametrize(
    ("kind", "player"),
    [("get", "nobody"), ("give", "nobody"), ("get", "mine"), ("give", "theirs")],
)
def test_a_player_who_cannot_be_part_of_such_a_trade_gives_nothing(kind: str, player: str) -> None:
    league, _ = season_league()
    mine, theirs = league.team("1"), league.team("2")
    assert mine is not None
    assert theirs is not None
    who = {"nobody": "nobody", "mine": mine.players[0], "theirs": theirs.players[0]}[player]
    assert _named_ideas(league, kind, who) == []


def test_a_kicker_or_a_defense_is_not_traded() -> None:
    league, _ = season_league()
    theirs = league.team("2")
    assert theirs is not None
    kicker = next(p for p in theirs.players if league.players[p].position is Position.K)
    assert finder.find_trades(league, "1", model=_any_model(), get=kicker) == []


def test_a_simpler_trade_for_a_named_player_still_holds_him(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # naming "y": the trade drops y, and the simpler one (without y) must not stand in
    assert _dropping(monkeypatch, [_TWO, _ONE], {_TWO: ("y",)}, get="y")[0] == []
    # naming "x": both name him; the one that drops y is replaced by the simpler one
    assert _dropping(monkeypatch, [_TWO, _ONE], {_TWO: ("y",)}, get="x")[0] == [_ONE]


def test_a_request_for_one_player_is_no_slower_than_the_usual_ideas() -> None:
    league, _ = season_league(teams=10)
    named = _named_player(league, "get")
    model = _any_model()
    started = time.monotonic()
    finder.find_trades(league, "1", model=model)
    usual = time.monotonic() - started
    started = time.monotonic()
    finder.find_trades(league, "1", model=model, get=named)
    assert time.monotonic() - started <= usual * 1.5 + 0.3


def test_a_named_player_who_cannot_be_traded_gives_no_offers() -> None:
    league, _ = season_league()
    named = _named_player(league, "get")
    assert finder.find_trades(league, "1", model=_any_model(), get=named)
    blocked = finder.find_trades(
        league, "1", model=_any_model(), get=named, untradeable=frozenset({named})
    )
    assert blocked == []
    mine = _named_player(league, "give")
    assert finder.find_trades(league, "1", model=_any_model(), give=mine)
    assert (
        finder.find_trades(
            league, "1", model=_any_model(), give=mine, untradeable=frozenset({mine})
        )
        == []
    )


def test_giving_a_player_who_is_not_on_my_team_gives_no_offers() -> None:
    league, _ = season_league()
    theirs = next(p for p in league.team("2").players if p not in league.team("1").players)  # type: ignore[union-attr]
    assert finder.find_trades(league, "1", model=_any_model(), give=theirs) == []


def test_getting_a_player_who_is_already_mine_gives_no_offers() -> None:
    league, _ = season_league()
    mine = _named_player(league, "give")
    assert finder.find_trades(league, "1", model=_any_model(), get=mine) == []


# ------------------------------------------------ a position asked for, players kept


def test_asking_for_nothing_changes_nothing() -> None:
    league, _ = season_league()
    model = _any_model()
    usual = finder.find_trades(league, "1", model=model)
    assert finder.find_trades(league, "1", model=model, wants=None, keep=frozenset()) == usual


@pytest.mark.parametrize("wants", [Position.QB, Position.RB, Position.WR, Position.TE])
def test_a_position_asked_for_is_in_every_idea(wants: Position) -> None:
    league, _ = season_league()
    ideas = finder.find_trades(league, "1", model=_any_model(), wants=wants)
    assert len(ideas) <= finder.IDEAS_SHOWN
    teams = [i.team_id for i in ideas]
    assert all(teams.count(t) <= finder.PER_TEAM_ASKED for t in teams)
    for idea in ideas:
        assert wants in {league.players[p].position for p in idea.gets}
        assert idea.mine_per_week > 0
        assert idea.finder_theirs_per_week >= -finder.OTHER_TEAM_COST


def test_a_kept_player_is_in_no_idea() -> None:
    league, _ = season_league()
    model = _any_model()
    usual = finder.find_trades(league, "1", model=model)
    assert usual
    kept = frozenset(usual[0].gives)
    for idea in finder.find_trades(league, "1", model=model, keep=kept):
        assert kept.isdisjoint(idea.gives)
        assert kept.isdisjoint(idea.sides[0].dropped)


def test_a_named_player_wins_over_a_position() -> None:
    league, _ = season_league()
    model = _any_model()
    theirs = league.teams[1].players[0]
    named = finder.find_trades(league, "1", model=model, get=theirs)
    assert finder.find_trades(league, "1", model=model, get=theirs, wants=Position.TE) == named


def test_two_ideas_may_come_from_one_team_when_a_position_is_asked_for() -> None:
    def idea(team: str, value: float) -> Any:
        return SimpleNamespace(team_id=team, finder_mine_per_week=value)

    passed = [idea("2", 5.0), idea("2", 4.0), idea("2", 3.0), idea("3", 1.0)]
    shown = finder._shown(passed, None, Position.RB)
    assert [(i.team_id, i.finder_mine_per_week) for i in shown] == [
        ("2", 5.0),
        ("2", 4.0),
        ("3", 1.0),
    ]
    assert [i.team_id for i in finder._shown(passed, None)] == ["2", "3"]
