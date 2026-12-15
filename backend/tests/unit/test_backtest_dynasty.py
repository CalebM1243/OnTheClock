import json
import math
from datetime import date
from pathlib import Path

import pytest

from ontheclock import cli
from ontheclock.backtest import dynasty
from ontheclock.backtest.dynasty import (
    ACTUAL,
    ADVICE,
    ADVICE_SURE,
    MARKET,
    SEASON,
    STRATEGIES,
    VALUE,
    DynastyConfig,
    DynastyData,
    DynastyReport,
    ListDrafter,
    SeatOutcome,
    advice_baselines,
    dynasty_context,
    dynasty_left_out,
    interval,
    ladder_bars,
    league_positions,
    market_baselines,
    replay_dynasty,
    rookie_points,
    run_dynasty,
    season_bars,
    stand_ins,
    starters_by_position,
    summary,
    usable_drafts,
    value_order,
)
from ontheclock.backtest.dynasty_data import (
    SeasonPoints,
    fit_models,
    load_positions,
    of_kind,
    rookie_tables,
)
from ontheclock.backtest.replay import ReplayError, TakenPlayerError, ranking_from
from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.domain.models import PlayerRef
from ontheclock.dynasty.aging import FLAT, AgeCurves, Curve, PlayerSeason
from ontheclock.dynasty.drafts import VETERANS_ONLY, DraftKind
from ontheclock.dynasty.rank import DynastyModel
from ontheclock.dynasty.rookies import Line, RookieMap
from ontheclock.dynasty.value import DynastySettings
from ontheclock.engine import DraftEngine
from ontheclock.prediction.corpus import CorpusDraft, write_drafts
from ontheclock.prediction.dataset import AdpBook, DatasetConfig
from ontheclock.sealed import in_tune_part, is_sealed
from tests.prediction_helpers import make_draft

LINEUP = {RosterSlot.RB: 1, RosterSlot.WR: 1, RosterSlot.BENCH: 1}
"""Three rounds a team: RB, WR and a bench spot."""
RB, WR = Position.RB, Position.WR
CLASS = {"r1": RB, "r2": WR, "r3": RB, "r4": WR, "r5": RB, "r6": WR, "r7": RB, "r8": WR}
VETERANS = {"v1": RB, "v2": WR, "v3": RB, "v4": WR, "v5": RB, "v6": WR, "v7": RB, "v8": WR}
POSITIONS = {**CLASS, **VETERANS}
ROOKIE_YEARS = {**{pid: 2023 for pid in CLASS}, **{pid: 2015 for pid in VETERANS}}
MARKET_ORDER = ["r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8"]
"""How the earlier rookie drafts took the class."""
REAL = ["r1", "r2", "r4", "r3", "r6", "r5"]
"""What the replayed 2-team, 3-round rookie draft really took (snake: team 1 r1, r3, r6)."""


def board(ids: list[str], *, rounds: int = 3, **kwargs: object) -> CorpusDraft:
    options: dict[str, object] = {
        "teams": 2,
        "rounds": rounds,
        "season": "2023",
        "league_kind": LeagueKind.DYNASTY,
        "roster_slots": LINEUP,
        "start_week": "2023-W20",
        "draft_hash": "replayed",
    }
    options.update(kwargs)
    return make_draft([(pid, POSITIONS.get(pid, WR)) for pid in ids], **options)  # type: ignore[arg-type]


def earlier(n: int, week: str = "2023-W18", order: list[str] = MARKET_ORDER) -> CorpusDraft:
    return board(order, rounds=4, draft_hash=f"adp{week}{n}", start_week=week)


def rookie_book(*drafts: CorpusDraft) -> AdpBook:
    return AdpBook.build(drafts or [earlier(n) for n in range(3)], DatasetConfig(min_adp_drafts=1))


CURVES = AgeCurves(curves={"RB": FLAT, "WR": FLAT}, until=2022, pairs=0)
# r7 (ADP 7) is the class's best bet on this map: later picks score more for RBs.
ROOKIE_MAP = RookieMap(
    lines={("RB", y): Line(level=0.0, slope=100.0, rookies=10) for y in range(3)}
    | {("WR", y): Line(level=50.0, slope=0.0, rookies=10) for y in range(3)},
    until=2022,
)
MODEL = DynastyModel(CURVES, ROOKIE_MAP, DynastySettings(horizon=3, weight=0.9))
POINTS = {
    2023: {"r1": 200.0, "r2": 150.0, "r3": 20.0, "r4": 120.0, "r5": 10.0, "r6": 90.0, "r7": 300.0},
    2024: {"r1": 220.0, "r2": 160.0, "r3": 40.0, "r4": 130.0, "r5": 0.0, "r6": 100.0, "r7": 310.0},
    2025: {"r1": 180.0, "r2": 170.0, "r3": 60.0, "r4": 140.0, "r6": 80.0, "r7": 320.0},
}


def data(**kwargs: object) -> DynastyData:
    options: dict[str, object] = {
        "books": {DraftKind.ROOKIE: rookie_book(), DraftKind.STARTUP: AdpBook()},
        "seasons": {2022: {}},
        "points": lambda season, ppr, te: POINTS[season],
        "births": {},
        "rookies": ROOKIE_YEARS,
        "models": {2023: MODEL},
    }
    options.update(kwargs)
    return DynastyData(**options)  # type: ignore[arg-type]


CONFIG = DynastyConfig(seasons=(2023, 2023), last_scored=2025, bootstrap=200)


# ------------------------------------------------------------------ left out


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"league_kind": LeagueKind.MOCK}, "mock draft"),
        ({"draft_type": DraftType.AUCTION}, "not a snake or linear draft"),
        ({"league_kind": LeagueKind.REDRAFT}, "not dynasty"),
        ({"season": "2020"}, "outside the seasons asked for"),
        ({"start_week": None}, "start week unknown"),
        ({"teams": 2, "rounds": 31}, "board too large"),
        ({"roster_slots": {**LINEUP, RosterSlot.DL: 1}}, "defensive-player slots"),
        ({"keepers": frozenset({2})}, "kept players"),
    ],
)
def test_a_draft_that_cant_be_replayed_says_why(change: dict[str, object], reason: str) -> None:
    change = dict(change)
    ids = REAL
    if change.get("rounds") == 31:
        ids = [f"x{n}" for n in range(62)]
        rookies = {pid: 2023 for pid in ids}
    else:
        rookies = ROOKIE_YEARS
    season = change.pop("season", "2023")
    rookies = {pid: int(str(season)) for pid in rookies} if season != "2023" else rookies
    one = board(ids, season=season, **change)  # type: ignore[arg-type]
    assert dynasty_left_out(one, rookies, DraftKind.ROOKIE, (2021, 2024)) == reason


def test_the_wrong_kind_of_draft_is_named() -> None:
    startup = board(["v1", "v2", "v3", "v4", "v5", "v6"])
    assert dynasty_left_out(startup, ROOKIE_YEARS, DraftKind.ROOKIE, (2023, 2023)) == (
        "startup draft"
    )
    assert dynasty_left_out(board(REAL), ROOKIE_YEARS, DraftKind.STARTUP, (2023, 2023)) == (
        "rookie draft"
    )


def test_a_veterans_only_startup_is_left_out() -> None:
    startup = board(["v1", "v2", "v3", "v4", "v5", "v6"])
    assert dynasty_left_out(startup, ROOKIE_YEARS, DraftKind.STARTUP, (2023, 2023)) is None
    veterans = startup.model_copy(update={"platform_player_type": VETERANS_ONLY})
    assert dynasty_left_out(veterans, ROOKIE_YEARS, DraftKind.STARTUP, (2023, 2023)) == (
        "veterans-only startup"
    )


def test_a_broken_board_is_left_out() -> None:
    one = board(REAL)
    short = one.model_copy(update={"picks": one.picks[:-1]})
    assert dynasty_left_out(short, ROOKIE_YEARS, DraftKind.ROOKIE, (2023, 2023)) == (
        "incomplete board"
    )
    twice = board(["r1", "r2", "r4", "r3", "r6", "r1"])
    assert dynasty_left_out(twice, ROOKIE_YEARS, DraftKind.ROOKIE, (2023, 2023)) == (
        "a player taken twice"
    )


def test_traded_picks_are_kept_and_given_to_their_owner() -> None:
    one = board(REAL)
    assert dynasty_left_out(one, ROOKIE_YEARS, DraftKind.ROOKIE, (2023, 2023)) is None
    picks = list(one.picks)
    picks[2] = picks[2].model_copy(update={"team": 1})  # team 1 bought team 2's 2nd-round pick
    traded = one.model_copy(update={"picks": tuple(picks)})
    assert dynasty_left_out(traded, ROOKIE_YEARS, DraftKind.ROOKIE, (2023, 2023)) is None
    context = dynasty_context(traded)
    assert context.owner_of_pick(3) == "m1"
    assert context.picks_owned_by("m1") == [1, 3, 4, 5]
    assert dynasty_context(one).traded_picks == ()


# ------------------------------------------------------------------ scoring


def test_superflex_counts_as_one_more_qb_per_team() -> None:
    slots = {RosterSlot.QB: 1, RosterSlot.RB: 2, RosterSlot.SUPER_FLEX: 1, RosterSlot.FLEX: 1}
    assert starters_by_position(slots, 10) == {"QB": 20, "RB": 20, "WR": 0, "TE": 0}


def test_a_rookie_counts_only_what_he_scores_over_the_bar() -> None:
    points = {"a": 100.0, "b": 80.0, "c": 60.0, "d": 30.0}
    positions = {"a": RB, "b": RB, "c": RB, "d": WR}
    bars = season_bars(points, positions, {"RB": 1, "WR": 1})
    assert bars == {"RB": 80.0, "WR": 0.0}
    assert rookie_points(["a", "c", "d", "unknown"], positions, points, bars) == 20.0 + 0 + 30.0


def test_season_points_are_real_and_cached(tmp_path: Path) -> None:
    rows = [
        {"player_id": "a", "stats": {"pts_std": 100.0, "rec": 10.0}, "player": {"position": "WR"}},
        {"player_id": "b", "stats": {"gp": 1.0}, "player": {"position": "RB"}},
    ]
    (tmp_path / "stats-2023.json").write_text(json.dumps(rows))
    season = SeasonPoints.load(tmp_path, [2023])
    assert season(2023, 1.0, 0.0) == {"a": 110.0}
    assert season(2023, 0.0, 0.0) == {"a": 100.0}
    assert season(2023, 1.0, 0.0) is season(2023, 1.0, 0.0)
    with pytest.raises(ValueError, match="no stats for 2024"):
        season(2024, 1.0, 0.0)
    with pytest.raises(SystemExit, match="missing"):
        SeasonPoints.load(tmp_path, [2022])


# ------------------------------------------------------------------ the replay


def players(ids: list[str]) -> dict[str, PlayerRef]:
    return {
        pid: PlayerRef(
            platform_id=pid,
            player_key=f"sleeper:{pid}",
            name=pid,
            position=POSITIONS[pid],
            nfl_team=None,
        )
        for pid in ids
    }


def test_the_list_drafter_skips_taken_and_gone_players_then_falls_back() -> None:
    one = board(REAL)
    known = players(MARKET_ORDER)
    ranking = ranking_from(MARKET_ORDER, known)
    engine = DraftEngine(dynasty_context(one))
    drafter = ListDrafter(("r1", "r2"), ranking, known)
    assert drafter.choose(engine, "m1").platform_id == "r1"
    assert drafter.choose(engine, "m1", frozenset({"r1"})).platform_id == "r2"
    assert drafter.choose(engine, "m1", frozenset({"r1", "r2"})).platform_id == "r3"
    with pytest.raises(ReplayError, match="nobody"):
        drafter.choose(engine, "m1", frozenset(MARKET_ORDER))


def outcomes(rows: list[SeatOutcome], seat: int) -> dict[str, SeatOutcome]:
    return {row.strategy: row for row in rows if row.seat == seat}


def test_a_rookie_draft_replays_every_strategy_on_later_seasons() -> None:
    config = DynastyConfig(seasons=(2023, 2023), last_scored=2025, seats_per_draft=2)
    rows = replay_dynasty(board(REAL), data(), config)
    assert {(row.seat, row.strategy) for row in rows} == {
        (seat, name) for seat in (1, 2) for name in (VALUE, MARKET, ACTUAL)
    }
    first = outcomes(rows, 1)
    assert first[ACTUAL].players == ("r1", "r3", "r6")
    # The market takes the best ADP left; the real manager's r6 leaves at his pick.
    assert first[MARKET].players == ("r1", "r3", "r5")
    # The value list puts the RB the map likes most (latest ADP) first.
    assert first[VALUE].players[0] == "r7"
    for row in rows:
        assert len(row.seasons) == 3  # 2023, 2024, 2025
    # Bars: 2 teams x 1 starter -> the 3rd best at the position that season.
    bar_rb_2023 = sorted([200.0, 20.0, 10.0, 300.0], reverse=True)[2]
    bar_wr_2023 = sorted([150.0, 120.0, 90.0], reverse=True)[2]
    expected = (200 - bar_rb_2023) + max(0.0, 20 - bar_rb_2023) + max(0.0, 90 - bar_wr_2023)
    assert expected == 180.0
    assert math.isclose(first[ACTUAL].seasons[0], expected)


def test_a_startup_is_scored_on_its_best_lineup_each_season() -> None:
    ids = ["v1", "v2", "v3", "v4", "v5", "v6"]
    startup = board(ids, draft_hash="s")
    book = AdpBook.build(
        [board(ids, rounds=3, draft_hash=f"a{n}", start_week="2023-W10") for n in range(2)],
        DatasetConfig(min_adp_drafts=1),
    )
    vet_points = {"v1": 100.0, "v2": 90.0, "v3": 80.0, "v4": 70.0, "v5": 60.0, "v6": 50.0}
    world = data(
        books={DraftKind.ROOKIE: AdpBook(), DraftKind.STARTUP: book},
        points=lambda season, ppr, te: vet_points,
        seasons={
            2022: {pid: PlayerSeason(str(POSITIONS[pid]), p) for pid, p in vet_points.items()}
        },
    )
    config = DynastyConfig(
        kind=DraftKind.STARTUP, seasons=(2023, 2023), last_scored=2024, seats_per_draft=1
    )
    rows = replay_dynasty(startup, world, config)
    actual = next(row for row in rows if row.strategy == ACTUAL)
    # Best RB + best WR of the roster, each season (the bench doesn't score).
    roster = actual.players
    best_rb = max(vet_points[p] for p in roster if POSITIONS[p] is RB)
    best_wr = max(vet_points[p] for p in roster if POSITIONS[p] is WR)
    assert actual.seasons == (best_rb + best_wr, best_rb + best_wr)


def test_adp_comes_from_earlier_weeks_only() -> None:
    # A later week's drafts loved r8; the replayed draft (week 20) must not know it.
    later = [earlier(n, week="2023-W25", order=list(reversed(MARKET_ORDER))) for n in range(9)]
    world = data(books={DraftKind.ROOKIE: rookie_book(*[earlier(0)], *later)})
    rows = replay_dynasty(board(REAL), world, CONFIG)
    assert outcomes(rows, 1)[MARKET].players[0] == "r1"
    first_week = board(REAL, start_week="2023-W18")
    with pytest.raises(ValueError, match="no ADP from earlier weeks"):
        replay_dynasty(first_week, world, CONFIG)


def test_a_model_that_saw_the_season_is_refused() -> None:
    seen = DynastyModel(AgeCurves(curves={}, until=2023, pairs=0), None, DynastySettings())
    with pytest.raises(ValueError, match="fitted up to 2023"):
        replay_dynasty(board(REAL), data(models={2023: seen}), CONFIG)


def test_fitted_models_stop_the_season_before(tmp_path: Path) -> None:
    seasons = {
        year: {f"p{n}": PlayerSeason("RB", 100.0 + n + year - 2015, 17.0) for n in range(30)}
        for year in range(2015, 2024)
    }
    births = {f"p{n}": date(1995 - n % 8, 1, 1) for n in range(30)}
    book = rookie_book()
    assert rookie_tables(book, [2022, 2023]) == {2023: book.tables["2023"]}
    models = fit_models(seasons, births, book, range(2022, 2024), DynastySettings())
    assert {season: model.curves.until for season, model in models.items()} == {
        2022: 2021,
        2023: 2022,
    }
    assert all(
        model.rookie_map is not None and model.rookie_map.until == s - 1
        for s, model in models.items()
    )


# ------------------------------------------------------------------ the run


def test_usable_drafts_follow_the_split_and_say_why_the_rest_are_out() -> None:
    drafts = [board(REAL, draft_hash=f"d{n}") for n in range(40)]
    drafts.append(board(REAL, draft_hash="first", start_week="2023-W18"))
    report = DynastyReport(config=CONFIG)
    tune = usable_drafts(drafts, data(), DynastyConfig(seasons=(2023, 2023), part="tune"), report)
    assert tune
    assert all(in_tune_part(d) and not is_sealed(d) for d in tune)
    assert report.left_out["no ADP from earlier weeks"] == 1
    assert report.left_out["in the test part"] > 0
    assert report.left_out["sealed for the final test"] > 0
    report = DynastyReport(config=CONFIG)
    sealed = usable_drafts(
        drafts, data(), DynastyConfig(seasons=(2023, 2023), open_seal=True), report
    )
    assert sealed
    assert all(is_sealed(d) for d in sealed)
    report = DynastyReport(config=CONFIG)
    capped = usable_drafts(drafts, data(models={}), DynastyConfig(seasons=(2023, 2023)), report)
    assert capped == []
    assert report.left_out["no dynasty model for its season"] > 0
    report = DynastyReport(config=CONFIG)
    few = usable_drafts(drafts, data(), DynastyConfig(seasons=(2023, 2023), max_drafts=2), report)
    assert len(few) == 2
    assert report.left_out["past max drafts"] > 0


def test_a_run_reports_paired_gains_by_seasons_scored() -> None:
    drafts = [board(REAL, draft_hash=f"d{n}") for n in range(12)]
    report = run_dynasty(drafts, data(), CONFIG)
    assert report.drafts_seen == 12
    assert report.drafts_used + sum(report.left_out.values()) == 12
    result = summary(report)
    assert result["kind"] == "rookie"
    rows = [r for r in result["comparisons"] if r["draft_season"] is None]
    assert {(r["strategy"], r["versus"]) for r in rows} == {
        (VALUE, ACTUAL),
        (MARKET, ACTUAL),
        (VALUE, MARKET),
    }
    assert {r["seasons_scored"] for r in rows} == {1, 2, 3}
    for row in rows:
        assert row["low"] <= row["gain"] <= row["high"]
    gains, drafts_of = report.gains(VALUE, ACTUAL, 3)
    assert len(gains) == len(drafts_of) == 2 * report.drafts_used
    assert report.gains(VALUE, ACTUAL, 4) == ([], [])
    assert report.gains(VALUE, ACTUAL, 1, season=2022) == ([], [])


def test_the_interval_resamples_whole_drafts() -> None:
    assert interval([], [], samples=100, seed=1) is None
    assert interval([2.0, 4.0], ["a", "a"], samples=100, seed=1) == (3.0, 3.0, 3.0)
    assert interval([1.0, 3.0], ["a", "b"], samples=0, seed=1) == (2.0, 2.0, 2.0)
    found = interval([0.0, 0.0, 10.0, 10.0], ["a", "a", "b", "b"], samples=500, seed=1)
    assert found is not None
    mean, low, high = found
    assert mean == 5.0
    assert low == 0.0
    assert high == 10.0


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"kind": DraftKind.MIXED}, "kind"),
        ({"seasons": (2024, 2023)}, "in order"),
        ({"seasons": (2023, 2027)}, "in order"),
        ({"strategies": ()}, "strategies"),
        ({"strategies": ("nope",)}, "strategies"),
        ({"strategies": (VALUE, VALUE)}, "twice"),
        ({"part": "half"}, "part"),
        ({"open_seal": True, "part": "tune"}, "sealed"),
        ({"seats_per_draft": 5}, "seats"),
        ({"max_drafts": 0}, "max_drafts"),
        ({"bootstrap": -1}, "bootstrap"),
    ],
)
def test_bad_settings_are_refused(options: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        DynastyConfig(**options)  # type: ignore[arg-type]


def test_of_kind_keeps_only_that_kind() -> None:
    startup = board(["v1", "v2", "v3", "v4", "v5", "v6"])
    veterans = startup.model_copy(update={"platform_player_type": VETERANS_ONLY})
    rookie = board(REAL)
    assert list(of_kind([startup, veterans, rookie], ROOKIE_YEARS, DraftKind.STARTUP)) == [startup]
    assert list(of_kind([startup, veterans, rookie], ROOKIE_YEARS, DraftKind.ROOKIE)) == [rookie]


# ------------------------------------------------------------------ the command


def command_files(tmp_path: Path, drafts: list[CorpusDraft]) -> list[str]:
    """Corpus, stats and player list on disk; the command's file arguments."""
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    write_drafts(corpus, drafts)
    stats = tmp_path / "stats"
    stats.mkdir()
    for season in range(2015, 2026):
        rows = [
            {
                "player_id": pid,
                "stats": {"pts_std": points, "pts_ppr": points, "gp": 17.0},
                "player": {"position": str(POSITIONS[pid])},
            }
            for pid, points in POINTS.get(season, {"v1": 100.0, "v2": 90.0}).items()
        ]
        (stats / f"stats-{season}.json").write_text(json.dumps(rows))
    players_file = tmp_path / "players.json"
    players_file.write_text(
        json.dumps(
            {
                pid: {
                    "metadata": {"rookie_year": str(year)},
                    "birth_date": "2000-01-01",
                    "position": str(POSITIONS[pid]),
                }
                for pid, year in ROOKIE_YEARS.items()
            }
        )
    )
    return ["--corpus", str(corpus), "--stats", str(stats), "--players", str(players_file)]


def test_the_command_runs_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    drafts = [earlier(n) for n in range(3)] + [board(REAL, draft_hash=f"d{n}") for n in range(6)]
    out = tmp_path / "report.json"
    code = cli.main(
        [
            "backtest", "dynasty", *command_files(tmp_path, drafts), "--kind", "rookie",
            "--seasons", "2023:2023", "--last-scored", "2025", "--min-adp-drafts", "1",
            "--bootstrap", "50", "--out", str(out),
        ]
    )  # fmt: skip
    assert code == 0
    printed = capsys.readouterr().out
    assert "rookie drafts [2023, 2023]" in printed
    result = json.loads(out.read_text())
    assert result["drafts_used"] >= 1
    assert result["seats"]
    assert all(len(s["seasons"]) == 3 for s in result["seats"])
    assert {s["strategy"] for s in result["seats"]} == {VALUE, MARKET, ACTUAL}


def test_a_startup_command_replays_every_strategy_by_default(tmp_path: Path) -> None:
    vets = ["v1", "v2", "v3", "v4", "v5", "v6"]
    drafts = [
        board([*vets, "v7", "v8"], rounds=4, draft_hash=f"a{n}", start_week="2023-W10")
        for n in range(3)
    ] + [board(vets, draft_hash=f"s{n}") for n in range(4)]
    out = tmp_path / "report.json"
    code = cli.main(
        [
            "backtest", "dynasty", *command_files(tmp_path, drafts), "--kind", "startup",
            "--seasons", "2023:2023", "--last-scored", "2024", "--min-adp-drafts", "1",
            "--bootstrap", "50", "--out", str(out),
        ]
    )  # fmt: skip
    assert code == 0
    result = json.loads(out.read_text())
    assert result["drafts_used"] >= 1
    assert {s["strategy"] for s in result["seats"]} == set(STRATEGIES)
    assert len(STRATEGIES) == 6


def test_the_command_refuses_bad_settings(tmp_path: Path) -> None:
    base = ["backtest", "dynasty", "--corpus", str(tmp_path / "none"), "--stats", str(tmp_path)]
    base += ["--players", str(tmp_path / "p.json"), "--seasons", "2023:2023"]
    with pytest.raises(SystemExit, match="does not exist"):
        cli.main(base)
    with pytest.raises(SystemExit, match="seats"):
        cli.main([*base, "--seats", "9"])
    with pytest.raises(SystemExit, match="min-adp-drafts"):
        cli.main([*base, "--min-adp-drafts", "0"])
    with pytest.raises(SystemExit):
        cli.main([*base[:-1], "2024:2023"])


def test_a_startup_values_its_rookies_on_the_rookie_drafts_held_before_it() -> None:
    # A startup after this season's rookie drafts: r7 is a rookie the map likes most.
    ids = ["v1", "r7", "v2", "v3", "v4", "v5"]
    startup = board(ids, draft_hash="s", start_week="2023-W30")
    book = AdpBook.build(
        [
            board([*ids, "v6", "v7"], rounds=4, draft_hash=f"a{n}", start_week="2023-W29")
            for n in range(2)
        ],
        DatasetConfig(min_adp_drafts=1),
    )
    # Last season's ladder: the best RB scored 180, the map gives r7 about 195 a season.
    ladder = {"v1": 180.0, "v3": 100.0, "v5": 50.0, "v7": 40.0}
    ladder |= {"v2": 150.0, "v4": 120.0, "v6": 90.0, "v8": 80.0}
    vets = {pid: PlayerSeason(str(POSITIONS[pid]), ladder[pid]) for pid in VETERANS}
    world = data(
        books={DraftKind.ROOKIE: rookie_book(), DraftKind.STARTUP: book},
        points=lambda season, ppr, te: {},
        seasons={2022: vets},
    )
    config = DynastyConfig(
        kind=DraftKind.STARTUP, seasons=(2023, 2023), last_scored=2023, seats_per_draft=1
    )
    rows = replay_dynasty(startup, world, config)
    value = next(row for row in rows if row.strategy == VALUE)
    assert value.players[0] == "r7"
    # Without this season's rookie ADP, r7 is valued like anyone else: as the market's
    # second RB, last season's second-best RB points (100).
    world = data(
        books={DraftKind.ROOKIE: AdpBook(), DraftKind.STARTUP: book},
        points=lambda season, ppr, te: {},
        seasons={2022: vets},
    )
    rows = replay_dynasty(startup, world, config)
    assert next(row for row in rows if row.strategy == VALUE).players[0] == "v1"


def test_gains_pair_only_seats_both_strategies_played() -> None:
    report = DynastyReport(config=CONFIG)
    report.seats = [
        SeatOutcome("a", 2023, 2, 1, ACTUAL, (10.0, 5.0), ()),
        SeatOutcome("a", 2023, 2, 1, VALUE, (12.0, 9.0), ()),
        SeatOutcome("a", 2023, 2, 2, ACTUAL, (10.0,), ()),
        SeatOutcome("b", 2023, 2, 1, ACTUAL, (1.0, 1.0), ()),
    ]
    assert report.gains(VALUE, ACTUAL, 2) == ([6.0], ["a"])
    assert report.gains(VALUE, ACTUAL, 1) == ([2.0], ["a"])
    result = summary(report)
    assert {r["seasons_scored"] for r in result["comparisons"]} == {1, 2}
    assert all(r["strategy"] == VALUE for r in result["comparisons"])


THREE_RB = {RosterSlot.RB: 3, RosterSlot.WR: 1}
"""Six RB starters in a 2-team league: more than the class has RBs (r1, r3, r5, r7)."""
VETERAN_RBS = {f"x{n}": 400.0 - 10 * n for n in range(7)}
"""The league's veteran RBs: the 7th best scores 340."""


def league(points: dict[str, float]) -> dict[str, PlayerSeason]:
    out = {pid: PlayerSeason("RB", value) for pid, value in VETERAN_RBS.items()}
    for pid, value in points.items():
        out[pid] = PlayerSeason(str(POSITIONS[pid]), value)
    return out


def test_rookie_bars_are_set_against_the_whole_league_not_the_class() -> None:
    world = data(
        points=lambda season, ppr, te: {**POINTS[season], **VETERAN_RBS},
        seasons={2022: {}, **{s: league(POINTS[s]) for s in POINTS}},
    )
    rows = replay_dynasty(board(REAL, roster_slots=THREE_RB), world, CONFIG)
    actual = outcomes(rows, 1)[ACTUAL]
    # Team 1 took r1 (RB, 200), r3 (RB, 20) and r6 (WR, 90). Against the class alone the
    # RB bar would be 0 (4 RBs for 6 starters) and r1 would count 200; against the
    # league, the 7th best RB scored 340 (a veteran), so no RB counts. The WR bar is
    # the 3rd best WR (90): r6 adds nothing either.
    assert actual.seasons[0] == 0.0
    # The market's seat 1 took three RBs (r1, r3, r5): none clears the league bar.
    market = outcomes(rows, 1)[MARKET]
    assert market.players == ("r1", "r3", "r5")
    assert market.seasons == (0.0, 0.0, 0.0)


def test_the_value_strategy_sets_its_bars_on_last_seasons_league() -> None:
    ladder = league({})  # last season: seven veteran RBs, no WRs
    assert ladder_bars(ladder, {"RB": 6, "WR": 2}) == {"RB": 340.0, "WR": 0.0}
    world = data(seasons={2022: ladder})
    first = value_order(
        board(REAL, roster_slots=THREE_RB),
        rookie_book().tables["2023@2023-W18"],
        world,
        CONFIG,
    )[0]
    # The map gives r7 about 195 points a season, under the league's RB bar (340);
    # every WR rookie gets 50 over a bar of 0. A class-only bar (0 for RBs, 4 of them
    # for 6 starters) would have put r7 first.
    assert POSITIONS[first] is WR


def test_only_this_seasons_rookies_follow_the_rookie_map() -> None:
    # A veteran slipped into the rookie drafts, last on the board: as a rookie the map
    # would value him most (an RB at the latest ADP); as a veteran he has no points.
    order = [*MARKET_ORDER, "v7"]
    book = AdpBook.build(
        [board(order, rounds=5, draft_hash=f"m{n}", start_week="2023-W18") for n in range(3)],
        DatasetConfig(min_adp_drafts=1),
    )
    table = book.tables["2023@2023-W18"]
    assert table.entries[-1].player_id == "v7"
    world = data(books={DraftKind.ROOKIE: book, DraftKind.STARTUP: AdpBook()})
    ranked = value_order(board(REAL), table, world, CONFIG)
    assert ranked[0] == "r7"
    assert ranked.index("v7") > ranked.index("r1")


def test_league_positions_cover_every_player_who_played() -> None:
    season = {"a": PlayerSeason("TE", 100.0), "k": PlayerSeason("K", 120.0)}
    season["odd"] = PlayerSeason("LS", 1.0)
    found = league_positions(season, {"r": RB, "a": WR})
    assert found == {"a": Position.TE, "k": Position.K, "r": RB}


def test_kickers_and_defenses_score_nothing_in_a_rookie_draft() -> None:
    positions = {"k": Position.K, "d": Position.DEF, "r": RB}
    points = {"k": 150.0, "d": 140.0, "r": 50.0}
    assert rookie_points(["k", "d", "r"], positions, points, {"RB": 0.0}) == 50.0


def test_leagues_with_defensive_players_stay_out_of_the_adp() -> None:
    idp = board(REAL, roster_slots={**LINEUP, RosterSlot.DL: 1})
    assert list(of_kind([idp, board(REAL)], ROOKIE_YEARS, DraftKind.ROOKIE)) == [board(REAL)]


def test_stand_ins_come_after_the_adp_and_the_board() -> None:
    world = data(
        positions={"late": RB, "idp": Position.DL, "v1": RB},
        rookies={**ROOKIE_YEARS, "late": 2023, "idp": 2023},
        seasons={2022: {"v1": PlayerSeason("RB", 10.0), "v2": PlayerSeason("WR", 20.0)}},
    )
    one = board(REAL)
    assert stand_ins(one, world, DraftKind.ROOKIE) == ["late"]
    assert stand_ins(one, world, DraftKind.STARTUP) == ["v1"]  # v2's position is unknown


def test_a_deep_board_gets_stand_ins_past_the_adp_table() -> None:
    # The ADP table knows six rookies; the board takes all eight. A seat that takes a
    # player another team took leaves that team to a stand-in off the table.
    deep = board(MARKET_ORDER, rounds=4)
    six = AdpBook.build(
        [earlier(n, order=MARKET_ORDER[:6]) for n in range(3)], DatasetConfig(min_adp_drafts=1)
    )
    world = data(books={DraftKind.ROOKIE: six, DraftKind.STARTUP: AdpBook()})
    world.positions = {"r9": RB, "r10": WR}
    world.rookies = {**ROOKIE_YEARS, "r9": 2023, "r10": 2023}
    rows = replay_dynasty(deep, world, CONFIG)
    assert all(len(row.players) == 4 for row in rows)


def test_a_draft_nobody_can_stand_in_for_is_counted_not_fatal() -> None:
    deep = board(MARKET_ORDER, rounds=4)
    six = AdpBook.build(
        [earlier(n, order=MARKET_ORDER[:6]) for n in range(3)], DatasetConfig(min_adp_drafts=1)
    )
    world = data(books={DraftKind.ROOKIE: six, DraftKind.STARTUP: AdpBook()})
    report = run_dynasty([deep], world, DynastyConfig(seasons=(2023, 2023), last_scored=2025))
    assert report.drafts_used + report.left_out["no stand-in left"] == 1


def test_defensive_players_are_never_on_the_replayed_board() -> None:
    order = ["d1", *MARKET_ORDER]
    POSITIONS["d1"] = Position.LB
    try:
        book = AdpBook.build(
            [board(order, rounds=4, draft_hash=f"i{n}", start_week="2023-W18") for n in range(3)],
            DatasetConfig(min_adp_drafts=1),
        )
    finally:
        del POSITIONS["d1"]
    world = data(books={DraftKind.ROOKIE: book, DraftKind.STARTUP: AdpBook()})
    rows = replay_dynasty(board(REAL), world, CONFIG)
    assert "d1" not in {p for row in rows if row.strategy == MARKET for p in row.players}


def test_positions_come_from_the_player_list(tmp_path: Path) -> None:
    path = tmp_path / "players.json"
    path.write_text(json.dumps({"1": {"position": "WR"}, "2": {"position": "OL"}, "3": None}))
    assert load_positions(path) == {"1": Position.WR}
    path.write_text("[]")
    with pytest.raises(ValueError, match="player list"):
        load_positions(path)


def test_an_oversized_stats_file_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "stats-2023.json").write_text("[]")
    monkeypatch.setattr("ontheclock.backtest.dynasty_data.MAX_STATS_BYTES", 1)
    with pytest.raises(SystemExit, match="too large"):
        SeasonPoints.load(tmp_path, [2023])


def test_startup_stand_ins_are_last_seasons_players_best_first() -> None:
    world = data(
        positions={"v1": RB, "v3": RB, "v5": RB, "v2": WR},
        seasons={
            2022: {
                "v1": PlayerSeason("RB", 10.0),
                "v3": PlayerSeason("RB", 30.0),
                "v2": PlayerSeason("WR", 30.0),
                "v5": PlayerSeason("RB", 20.0),
            }
        },
    )
    # Best first; a tie goes to the lower id.
    assert stand_ins(board(REAL), world, DraftKind.STARTUP) == ["v2", "v3", "v5", "v1"]


def test_a_strategy_that_takes_a_taken_player_stops_the_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def taken(*_: object) -> list[SeatOutcome]:
        raise TakenPlayerError("pick 3: r2 is already taken")

    monkeypatch.setattr(dynasty, "replay_dynasty", taken)
    # Dropping only the drafts a strategy got wrong would bias the comparison.
    with pytest.raises(TakenPlayerError):
        run_dynasty([board(REAL)], data(), CONFIG)


# ------------------------------------------------------------------ live advice


def startup_world(**kwargs: object) -> tuple[CorpusDraft, DynastyData]:
    """A 2-team, 3-round startup of veterans, with last season's ladder and births."""
    ids = ["v1", "v2", "v3", "v4", "v5", "v6"]
    book = AdpBook.build(
        [
            board([*ids, "v7", "v8"], rounds=4, draft_hash=f"a{n}", start_week="2023-W10")
            for n in range(2)
        ],
        DatasetConfig(min_adp_drafts=1),
    )
    ladder = {"v1": 180.0, "v3": 100.0, "v5": 50.0, "v7": 40.0}
    ladder |= {"v2": 150.0, "v4": 120.0, "v6": 90.0, "v8": 80.0}
    options: dict[str, object] = {
        "books": {DraftKind.ROOKIE: AdpBook(), DraftKind.STARTUP: book},
        "points": lambda season, ppr, te: ladder,
        "seasons": {2022: {pid: PlayerSeason(str(POSITIONS[pid]), ladder[pid]) for pid in ladder}},
        "births": {pid: date(1998, 1, 1) for pid in ladder},
    }
    options.update(kwargs)
    return board(ids, draft_hash="s"), data(**options)


def test_the_advice_strategies_replay_startups_only() -> None:
    with pytest.raises(ValueError, match="startups only"):
        DynastyConfig(strategies=(ADVICE, ACTUAL))
    DynastyConfig(kind=DraftKind.STARTUP, strategies=(ADVICE, ADVICE_SURE, SEASON, ACTUAL))


def test_market_baselines_read_the_adp_order_against_last_seasons_ladder() -> None:
    startup, world = startup_world()
    table = world.books[DraftKind.STARTUP].table_for(startup)
    assert table is not None
    found = {b.player_id: b.points for b in market_baselines(startup, table, world)}
    # The market's n-th RB gets last season's n-th best RB points.
    order = [e.player_id for e in table.entries]
    rbs = [pid for pid in order if POSITIONS[pid] is RB]
    assert [found[f"sleeper:{pid}"] for pid in rbs] == [180.0, 100.0, 50.0, 40.0]


def test_advice_baselines_add_later_seasons_only_for_the_dynasty_strategies() -> None:
    startup, world = startup_world()
    world.births = {**world.births, "v1": date(1985, 1, 1)}  # 38: past the RBs' peak
    fading = Curve(peak=27.0, level=0.0, rise=0.0, fall=-0.2)
    spread = AgeCurves(curves={"RB": fading, "WR": FLAT}, until=2022, pairs=0, spread={"RB": 60.0})
    world.models = {2023: DynastyModel(spread, None, DynastySettings(horizon=3, weight=0.9))}
    table = world.books[DraftKind.STARTUP].table_for(startup)
    assert table is not None
    market = market_baselines(startup, table, world)
    by = {name: advice_baselines(name, startup, market, world) for name in (ADVICE, SEASON)}
    by[ADVICE_SURE] = advice_baselines(ADVICE_SURE, startup, market, world)
    assert by[SEASON] == market
    last_rb = {b.player_id: b for b in market}["sleeper:v7"]
    points = {name: {b.player_id: b.points for b in rows} for name, rows in by.items()}
    # An old RB over the bar fades: both dynasty strategies count him for less, today's
    # advice (season) for his market points.
    old_rb = {b.player_id: b.points for b in market}["sleeper:v1"]
    assert points[SEASON]["sleeper:v1"] == old_rb
    assert points[ADVICE_SURE]["sleeper:v1"] < old_rb
    assert points[ADVICE]["sleeper:v1"] < old_rb
    # Under the bar on flat curves: sure seasons add nothing, a spread adds his chances.
    assert points[ADVICE_SURE]["sleeper:v7"] == pytest.approx(last_rb.points)
    assert points[ADVICE]["sleeper:v7"] > last_rb.points
    # The WRs have no spread: both dynasty strategies agree on them.
    assert points[ADVICE]["sleeper:v8"] == pytest.approx(points[ADVICE_SURE]["sleeper:v8"])


def test_advice_baselines_refuse_curves_that_saw_the_season() -> None:
    startup, world = startup_world()
    seen = AgeCurves(curves={"RB": FLAT, "WR": FLAT}, until=2023, pairs=0)
    world.models = {2023: DynastyModel(seen)}
    with pytest.raises(ValueError, match="fitted up to 2023"):
        advice_baselines(ADVICE, startup, [], world)


def test_a_startup_replays_the_live_advice_with_a_whole_lineup() -> None:
    startup, world = startup_world()
    config = DynastyConfig(
        kind=DraftKind.STARTUP,
        seasons=(2023, 2023),
        last_scored=2024,
        seats_per_draft=2,
        strategies=(MARKET, ACTUAL, ADVICE, ADVICE_SURE, SEASON),
        bootstrap=50,
    )
    rows = replay_dynasty(startup, world, config)
    assert {row.strategy for row in rows} == set(config.strategies)
    for row in rows:
        assert len(row.players) == 3
        if row.strategy in (ADVICE, ADVICE_SURE, SEASON):
            # Team-aware: an RB and a WR start, whatever the order of value.
            held = {POSITIONS[pid] for pid in row.players}
            assert held == {RB, WR}
    report = DynastyReport(config=config, seats=rows)
    pairs = {(c["strategy"], c["versus"]) for c in summary(report)["comparisons"]}
    assert {(ADVICE, ACTUAL), (ADVICE, SEASON), (ADVICE_SURE, SEASON), (SEASON, MARKET)} <= pairs
