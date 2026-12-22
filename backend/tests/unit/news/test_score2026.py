"""The 2026 test's scoring command, on made-up players, news and results only."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ontheclock.cli import main
from ontheclock.news import cli as news_cli
from ontheclock.news import score2026
from ontheclock.news.events import Event, parse_event
from ontheclock.news.evidence import EvidenceStore
from ontheclock.news.gdelt import Article, build_body
from ontheclock.news.score2026 import (
    Labels,
    Player,
    Result,
    ScoreError,
    Seen,
    Shape,
    Totals,
    Variant,
    effects,
    kind_of,
    labels,
    measure,
    placebo,
    score,
    verdict,
)

# ----------------------------------------------------------------- the worked example

# id, position, band, team, projected, points scored, label
WORKED = [
    ("1", "RB", 0, "KC", 100, 50, "A"),  # ratio 0.5
    ("2", "RB", 0, "DEN", 100, 100, ""),  # 1.0
    ("3", "RB", 0, "KC", 100, 200, ""),  # 2.0, the same team as 1: left out
    ("4", "RB", 0, "LV", 200, 180, ""),  # 0.9
    ("5", "RB", 0, "SF", 100, 10, "J"),  # 0.1, hurt in July: left out
    ("6", "RB", 0, "TB", 100, 110, ""),  # 1.1
    ("7", "WR", 0, "GB", 100, 0, "A"),  # no games
    ("8", "WR", 0, "NE", 100, 80, ""),
    ("9", "WR", 1, "NO", 100, 60, ""),
    ("10", "WR", 1, "NYG", 100, 100, ""),
    ("11", "WR", 1, "NYJ", 100, 90, "A"),
    ("12", "QB", 0, "BUF", 100, 20, "A"),  # one comparison in the whole position: dropped
    ("13", "QB", 2, "MIA", 100, 100, ""),
]


def worked() -> tuple[list[Player], Labels, np.ndarray[Any, Any], np.ndarray[Any, Any]]:
    pool = [
        Player(i, f"P {i}", position, band, float(projected), team, 1)
        for i, position, band, team, projected, _, _ in WORKED
    ]
    affected = np.array([row[6] == "A" for row in WORKED])
    july = np.array([row[6] == "J" for row in WORKED])
    nothing = np.zeros(len(pool), dtype=bool)
    found = Labels(
        affected,
        {kind: affected if kind == "injury" else nothing for kind in score2026.KINDS},
        july,
        nothing,
        affected,
        {name: nothing for name in score2026.SIDES},
    )
    projected = np.array([row[4] for row in WORKED], dtype=float)
    points = np.array([row[5] for row in WORKED], dtype=float)
    return pool, found, points, projected


def run_worked(*, same_team: bool = True, summed: bool = False) -> Result:
    pool, found, points, projected = worked()
    shape = Shape.of(pool)
    blocked = found.july.copy()
    if same_team:
        blocked |= shape.same_team(found.affected)
    num, den = (points, projected) if summed else (points / projected, np.ones(len(pool)))
    variant = Variant(found.affected, num, den, blocked, np.zeros(len(pool), dtype=bool))
    return measure(shape, variant, draws=200)


def test_worked_effect_joins_cells_and_drops_a_position_without_comparison() -> None:
    result = run_worked()
    # RB: 0.5 - (1.0+0.9+1.1)/3 = -0.5
    # WR 1-60: 0.0 - (0.8, 0.6, 1.0 joined from 61-120) = -0.8
    # WR 61-120: 0.9 - (0.6, 1.0, then 0.8 joined from 1-60) = +0.1
    assert result.effect == pytest.approx((-0.5 - 0.8 + 0.1) / 3, abs=1e-4)
    assert result.affected == 3
    assert result.dropped == 1  # the quarterback


def test_worked_same_team_rule_changes_the_effect() -> None:
    # with the teammate back, RB comparison is (1.0+2.0+0.9+1.1)/4 = 1.25
    assert run_worked(same_team=False).effect == pytest.approx((-0.75 - 0.8 + 0.1) / 3, abs=1e-4)


def test_worked_summed_points() -> None:
    # RB comparison (100+180+110)/(100+200+100) = 0.975
    assert run_worked(summed=True).effect == pytest.approx((-0.475 - 0.8 + 0.1) / 3, abs=1e-4)


def test_july_player_is_in_neither_side() -> None:
    pool, found, points, projected = worked()
    shape = Shape.of(pool)
    ones = np.ones(len(pool))
    blocked = shape.same_team(found.affected)
    effect = effects(shape, points / projected, ones, found.affected, blocked, ones)[0][0]
    # with him in: RB comparison (1.0+0.9+0.1+1.1)/4 = 0.775
    assert effect == pytest.approx((-0.275 - 0.8 + 0.1) / 3, abs=1e-4)


def test_join_order_of_the_last_band() -> None:
    bands = [(2, True, 0.0), (1, False, 1.0), (1, False, 1.0), (1, False, 1.0), (0, False, 5.0)]
    pool = [Player(str(i), "x", "TE", b, 1.0) for i, (b, _, _) in enumerate(bands)]
    ones = np.ones(len(pool))
    affected = np.array([a for _, a, _ in bands])
    values = np.array([v for _, _, v in bands])
    effect = effects(Shape.of(pool), values, ones, affected, affected & False, ones)[0][0]
    assert effect == pytest.approx(-1.0)  # 61-120 gives three: 1-60 is not taken


# ------------------------------------------------------------------- made-up seasons


def made_up_season(
    rng: np.random.Generator, planted: float
) -> tuple[Shape, Variant, np.ndarray[Any, Any]]:
    teams = [f"T{i}" for i in range(32)]
    pool: list[Player] = []
    for position, count in (("QB", 22), ("RB", 56), ("WR", 68), ("TE", 24)):
        for i in range(count):
            team = teams[int(rng.integers(32))]
            pool.append(Player(str(len(pool)), "x", position, i * 3 // count, 100.0, team))
    n = len(pool)
    affected = np.zeros(n, dtype=bool)
    affected[rng.choice(n, 25, replace=False)] = True
    ratio = rng.normal(0.9, 0.35, n) + planted * affected
    shape = Shape.of(pool)
    nothing = np.zeros(n, dtype=bool)
    variant = Variant(affected, ratio, np.ones(n), shape.same_team(affected), nothing)
    return shape, variant, nothing


@pytest.mark.parametrize("planted", [0.0, -0.3])
def test_interval_and_placebo_on_made_up_seasons(planted: float) -> None:
    rng = np.random.default_rng(1)
    covered = flagged = 0
    seasons = 400
    for season in range(seasons):
        shape, variant, july = made_up_season(rng, planted)
        result = measure(shape, variant, draws=400, seed=season)
        covered += int(result.low <= planted <= result.high)
        if planted == 0.0:
            moved = placebo(shape, variant, july, draws=400, seed=season)
            flagged += int(result.effect < np.percentile(moved, 2.5))
    assert 0.93 <= covered / seasons <= 0.97
    if planted == 0.0:
        assert 0.01 <= flagged / seasons <= 0.045


# ------------------------------------------------------------------- the reading table


def result(effect: float, low: float, high: float, affected: int = 20) -> Result:
    return Result(affected, 0, effect, low, high, 0.1, 0)


@pytest.mark.parametrize(
    ("main", "placebo_low", "baseline", "start"),
    [
        (result(-0.3, -0.5, -0.1), -0.2, -0.2, "SHOWN"),
        (result(-0.3, -0.5, -0.1), -0.2, 0.0, "DEPENDS ON THE BASELINE"),
        (result(-0.15, -0.3, -0.01), -0.2, -0.2, "NOT SHOWN"),  # not past the placebo
        (result(-0.3, -0.5, 0.0), -0.2, -0.2, "NOT SHOWN"),  # interval reaches 0
        (result(0.3, 0.1, 0.5), -0.2, 0.3, "WRONG WAY"),
        (result(-0.9, -1.0, -0.8, affected=7), -0.2, -0.9, "NO VERDICT"),
    ],
)
def test_each_row_of_the_reading_table(
    main: Result, placebo_low: float, baseline: float, start: str
) -> None:
    text = verdict(main, placebo_low, baseline)
    assert text.startswith(start)
    if start == "NOT SHOWN":
        assert "0.280" in text  # 2.8 standard errors


# ----------------------------------------------------------------------------- labels


def event(event_class: str, **more: Any) -> Event:
    raw: dict[str, Any] = {
        "class": event_class,
        "confidence": "high",
        "player_id": "1",
        "player_name": "Ab Cd",
        "evidence": [{"seq": 1, "item": 1, "url": "https://x", "quote": "something here"}],
    }
    if event_class == "qb_change":
        del raw["player_id"], raw["player_name"]
    return parse_event(raw | more)


def seen(e: Event, day: int = 10, *, dated: bool = True) -> Seen:
    return Seen(e, datetime(2026, 8, day, tzinfo=UTC), dated)


def test_which_events_count() -> None:
    assert kind_of(event("injury", detail="out_short")) == "injury"
    assert kind_of(event("injury", detail="back_by_week_1")) is None
    assert kind_of(event("injury", detail="out_long", confidence="low")) is None
    assert kind_of(event("suspension", games=3, confidence="medium")) == "suspension"
    assert kind_of(event("role_change", detail="down")) == "lost role"
    assert kind_of(event("role_change", detail="up")) is None


def test_labels_newest_report_undated_july_and_sides() -> None:
    pool = [
        Player("1", "a", "RB", 0, 1.0, "KC"),
        Player("2", "b", "QB", 0, 1.0, "KC"),
        Player("3", "c", "WR", 0, 1.0, "DEN"),
    ]
    august = [
        seen(event("injury", detail="out_short"), 3, dated=False),
        seen(event("injury", detail="back_by_week_1"), 9),
        seen(event("qb_change", detail="competition", team="KC")),
        seen(event("camp_report", detail="positive", player_id="3")),
    ]
    july = [seen(event("injury", detail="out_long", player_id="3"))]
    found = labels(pool, august, july)
    assert found.affected.tolist() == [True, False, False]
    assert found.newest.tolist() == [False, False, False]  # later expected back
    assert found.undated.tolist() == [True, False, False]
    assert found.july.tolist() == [False, False, True]
    assert found.sides["qb_change:competition"].tolist() == [True, False, False]
    assert found.sides["camp_report:positive"].tolist() == [False, False, True]


def test_side_results_are_printed() -> None:
    pool, found, points, _ = worked()
    out = np.zeros(len(pool), dtype=bool)
    out[6] = True
    text = "\n".join(score(pool, found, Totals(points, points / 2, out), draws=50))
    for wanted in (
        "VERDICT: NO VERDICT",
        "against the cutoff-date baseline",
        "role_change:up: no affected player",
        "injury only:",
        "without them:",
        "without players out in week 1 (1)",
        "newest injury report only",
        "same-team players back in comparison",
        "weeks 9-17 only",
        "ratio of summed points",
    ):
        assert wanted in text


def test_draws_with_nothing_to_compare_are_redrawn_and_capped() -> None:
    pool = [Player(str(i), "x", "TE", 0, 1.0, str(i)) for i in range(4)]
    ones = np.ones(4)
    affected = np.array([True, False, False, False])
    nothing = np.zeros(4, dtype=bool)
    shape = Shape.of(pool)
    found = measure(shape, Variant(affected, ones, ones, nothing, nothing), draws=100)
    assert found.redrawn > 0
    with pytest.raises(ScoreError, match="too many draws"):
        score2026._collect(lambda n: np.full(n, np.nan), 10)
    assert measure(shape, Variant(affected, ones, ones, ~affected, nothing)).affected == 0


# ------------------------------------------------------------------- the whole command

STORED = "2026-08-10T12:00:00+00:00"
NAMES = {str(i): f"Player Nr{chr(96 + i)}" for i in range(1, 13)}


class Season:
    """A made-up season on disk: 12 receivers, three of them hurt in August."""

    def __init__(self, root: Path, *, stored: str = STORED) -> None:
        self.root = root
        self.evidence = root / "news"
        store = EvidenceStore(self.evidence)
        now = datetime(2026, 12, 1, tzinfo=UTC)
        roster = io.StringIO()
        rows = csv.writer(roster)
        rows.writerow(["season", "team", "position", "gsis_id", "sleeper_id", "full_name"])
        for i, name in NAMES.items():
            rows.writerow([2026, "KC", "WR", f"g{i}", i, name])
        store.append("nflverse.rosters.2026", "https://x/r", roster.getvalue().encode(), now)
        articles = [
            Article(
                "f",
                stored,
                f"https://news.test/{i}",
                "news.test",
                f"{NAMES[str(i)]} out for the season",
                "He is hurt.",
                (f"g{i}",),
                stored,
                True,
            )
            for i in (1, 2, 3)
        ]
        url = "https://news.test/day"
        record = store.append("gdelt.gal", url, build_body(articles), now)
        self.events = root / "events.json"
        self.write_events(
            [
                {
                    "class": "injury",
                    "detail": "out_for_season",
                    "confidence": "high",
                    "player_id": str(i),
                    "player_name": NAMES[str(i)],
                    "evidence": [
                        {
                            "seq": record.seq,
                            "item": n,
                            "url": url,
                            "quote": f"{NAMES[str(i)]} out for the season",
                        }
                    ],
                }
                for n, i in enumerate((1, 2, 3), start=1)
            ]
        )
        self.projections = root / "projections.json"
        self.projections.write_text(
            json.dumps(
                [
                    {
                        "player_id": i,
                        "season": "2026",
                        "category": "proj",
                        "player": {"position": "WR", "first_name": "P", "last_name": i},
                        "stats": {"adp_ppr": int(i) * 4.0, "pts_ppr": 170.0},
                    }
                    for i in NAMES
                ]
            )
        )
        self.playerids = root / "db_playerids.csv"
        self.playerids.write_text(
            "fantasypros_id,sleeper_id\n" + "".join(f"9{i},{i}\n" for i in NAMES)
        )
        self.ranks = root / "db_fpecr.csv"
        self.write_ranks("2026-08-21")
        self.weekly = root / "weekly"
        self.weekly.mkdir()
        for week in range(1, 18):
            self.write_week(week)

    def write_events(self, events: Sequence[dict[str, Any]]) -> None:
        self.events.write_text(json.dumps(list(events)))

    def write_ranks(self, day: str, team: str = "KCC") -> None:
        lines = ["fp_page,ecr_type,pos,id,tm,ecr,scrape_date"]
        for position in ("QB", "RB", "WR", "TE"):
            page = ("" if position == "QB" else "ppr-") + f"{position.lower()}-cheatsheets"
            players = NAMES if position == "WR" else ["0"]
            lines += [f"/{page}.php,rp,{position},9{i},{team},{i},{day}" for i in players]
        # a later, in-season sheet that must not be read
        lines.append("/ppr-wr-cheatsheets.php,rp,WR,91,KCC,50,2026-09-20")
        self.ranks.write_text("\n".join(lines) + "\n")

    def write_week(self, number: int, /, **change: Any) -> None:
        rows = [
            {
                "player_id": i,
                "season": "2026",
                "week": number,
                "category": "stat",
                "stats": {"pts_ppr": 2.0 if int(i) <= 3 else 10.0, "gp": 1},
            }
            | change
            for i in NAMES
        ]
        (self.weekly / f"2026-w{number:02d}.json").write_text(json.dumps(rows))

    def args(self, *what: str, sha: str | None = None) -> list[str]:
        out = ["news", "score-2026", "--events", str(self.events), "--out", str(self.evidence)]
        out += ["--projections", str(self.projections), "--ranks", str(self.ranks)]
        out += ["--playerids", str(self.playerids), *what]
        if "--results" in what:
            out += ["--events-sha256", sha or score2026.sha256_of(self.events)]
        return out


@pytest.fixture
def season(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Season:
    monkeypatch.setattr(news_cli, "_now", lambda: datetime(2027, 1, 8, tzinfo=UTC))
    monkeypatch.setattr(score2026, "MIN_PLAYED", 5)
    monkeypatch.setattr(score2026, "DRAWS", 100)
    return Season(tmp_path)


def test_command_scores_made_up_results(season: Season, capsys: pytest.CaptureFixture[str]) -> None:
    log = season.root / "collect.txt"
    log.write_text(
        "gdelt.gal 2026-08-10: saved; old stories dropped: 2 later than its file, "
        "5 over 72 hours old, 1 an earlier year in the URL; 1 kB\n"
    )
    what = ["--results", str(season.weekly), "--collect-output", str(log)]
    assert main(season.args(*what)) == 0
    out = capsys.readouterr().out
    assert f"score2026_v1, sha256 {score2026.sha256_of(Path(score2026.__file__))}" in out
    for path in (season.events, season.projections, season.ranks, season.playerids):
        assert f"input {path.name}: sha256 {score2026.sha256_of(path)}" in out
    assert "input 2026-w17.json: sha256" in out
    assert "affected: 3 (3 injury, 0 suspension, 0 lost role)" in out
    assert "over 72 hours old: 5" in out
    # one team: the whole pool is teammates, so there is nothing to compare with
    assert "0 in the effect, 3 in dropped cells" in out
    assert "VERDICT: NO VERDICT" in out


def test_check_never_opens_results(
    season: Season, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse(_: Path) -> None:
        raise AssertionError("results opened")

    monkeypatch.setattr(score2026, "load_weeks", refuse)
    monkeypatch.setattr(news_cli, "_now", lambda: datetime(2026, 12, 30, tzinfo=UTC))
    assert main(season.args("--check")) == 0
    out = capsys.readouterr().out
    assert "check only: no results file was opened" in out
    assert "pool: 12 players" in out
    assert "not given" in out


def refused(
    season: Season, capsys: pytest.CaptureFixture[str], *args: str, sha: str | None = None
) -> str:
    what = args or ("--results", str(season.weekly))
    assert main(season.args(*what, sha=sha)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    return captured.err


def test_refuses_the_wrong_events_hash(season: Season, capsys: pytest.CaptureFixture[str]) -> None:
    assert "does not match" in refused(season, capsys, sha="0" * 64)
    args = season.args("--results", str(season.weekly))
    assert main(args[: args.index("--events-sha256")]) == 1
    assert "needs --events-sha256" in capsys.readouterr().err
    assert main([*args, "0" * 64]) == 1
    assert "one --events-sha256 per" in capsys.readouterr().err


def test_refuses_a_late_item(
    tmp_path: Path, season: Season, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "late").mkdir()
    late = Season(tmp_path / "late", stored="2026-08-22T00:00:00+00:00")
    assert "after the cutoff" in refused(late, capsys)


def test_refuses_a_missing_week(season: Season, capsys: pytest.CaptureFixture[str]) -> None:
    (season.weekly / "2026-w17.json").unlink()
    assert "weeks 17 are missing" in refused(season, capsys)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"week": 3}, "is not week 1"),
        ({"category": "proj"}, "is not week 1"),
        ({"season": "2025"}, "is not week 1"),
        ({"stats": {}}, "only 0 players with a game"),
        ({"player_id": "1"}, "twice"),
    ],
)
def test_refuses_a_wrong_week_file(
    season: Season, capsys: pytest.CaptureFixture[str], change: dict[str, Any], message: str
) -> None:
    season.write_week(1, **change)
    assert message in refused(season, capsys)


def test_refuses_before_the_day_of_the_plan(
    season: Season, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(news_cli, "_now", lambda: datetime(2027, 1, 6, tzinfo=UTC))
    assert "on or after 2027-01-07" in refused(season, capsys)


def test_refuses_events_that_do_not_hold(
    season: Season, capsys: pytest.CaptureFixture[str]
) -> None:
    good = json.loads(season.events.read_text())
    season.write_events([good[0] | {"class": "nonsense"}])
    assert "is refused" in refused(season, capsys)
    cited = good[0]["evidence"][0] | {"quote": "words that are not there"}
    season.write_events([good[0] | {"evidence": [cited]}])
    assert "quote is not in" in refused(season, capsys)


def test_refuses_bad_inputs(season: Season, capsys: pytest.CaptureFixture[str]) -> None:
    season.write_ranks("2026-07-31")
    assert "cheat sheet" in refused(season, capsys)
    season.write_ranks("2026-08-21", team="ZZZ")
    assert "unknown team" in refused(season, capsys)
    season.write_ranks("2026-08-21")
    season.projections.write_text(json.dumps([{"player_id": "1", "season": "2025"}]))
    assert "not a 2026 season projection" in refused(season, capsys)


def test_rank_team_spellings_and_the_later_sheet(season: Season) -> None:
    ranks, days = score2026.load_ranks(season.ranks, season.playerids)
    assert ranks["1", "WR"] == (1, "KC")
    assert days["WR"].isoformat() == "2026-08-21"


def test_july_and_older_events(tmp_path: Path) -> None:
    (tmp_path / "older").mkdir()
    (tmp_path / "oldest").mkdir()
    older = Season(tmp_path / "older", stored="2026-07-10T00:00:00+00:00")
    news = score2026.load_news([older.events], older.evidence)
    assert (len(news.august), len(news.july), news.late_items) == (0, 3, 0)
    oldest = Season(tmp_path / "oldest", stored="2026-06-10T00:00:00+00:00")
    news = score2026.load_news([oldest.events], oldest.evidence)
    assert news.dropped == {"stored before July": 3}


def test_l1_points_fall_with_rank() -> None:
    for position in score2026.POSITIONS:
        assert score2026.l1_points(position, 1) > score2026.l1_points(position, 24) > 0
    assert score2026.l1_points("RB", 10_000) == 0.0
