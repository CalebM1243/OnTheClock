"""The 2026 test's scoring command, on made-up players, news and results only."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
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
    KINDS,
    Labels,
    News,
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
        affected,
        nothing,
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
        lines.append("/ppr-wr-cheatsheets.php,rp,WR,91,KCC,50,2026-08-22")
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
    assert f"score2026_v2, sha256 {score2026.sha256_of(Path(score2026.__file__))}" in out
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


# ------------------------------------------------ the whole report against plain loops

# Written from docs/NEWS_TEST_2026.md in plain loops, with its numbers as literals, so that
# a slip in how the report is put together shows before the one run on real results.
CURVE = {
    "QB": (-9.940211308461853, -23.74495103799345, 380.99143700958496),
    "RB": (-13.52061425549864, 14.637833470720382, 256.49978970936763),
    "WR": (-9.705239506960295, -7.347603099217091, 315.4238631758227),
    "TE": (24.97862224963498, -167.63475102104138, 402.38096994443174),
}
JOINS = {0: (1, 2), 1: (0, 2), 2: (1, 0)}
DRAWN = 100
SIDE_NAMES = (
    "role_change:up",
    "camp_report:positive",
    "camp_report:negative",
    "rookie_role:expected_starter",
    "rookie_role:rotation",
    "rookie_role:depth",
    "qb_change:new_starter",
    "qb_change:starter_hurt",
    "qb_change:competition",
)


def mates(pool: Sequence[Player], group: Sequence[bool]) -> list[bool]:
    hit = {(p.team, p.position) for p, g in zip(pool, group, strict=True) if g and p.team}
    return [not g and (p.team, p.position) in hit for p, g in zip(pool, group, strict=True)]


def plain(
    pool: Sequence[Player],
    num: Sequence[float],
    den: Sequence[float],
    affected: Sequence[bool],
    blocked: Sequence[bool],
    weight: Sequence[int],
) -> tuple[float, int, int]:
    total, used, lost = 0.0, 0, 0
    for position in ("QB", "RB", "WR", "TE"):
        for band in (0, 1, 2):
            here = [i for i, p in enumerate(pool) if p.position == position]
            mine = [i for i in here if pool[i].band == band and affected[i]]
            count = sum(weight[i] for i in mine)
            if not count:
                continue
            bands = [band]
            others: list[int] = []
            for more in (None, *JOINS[band]):
                if more is not None:
                    bands.append(more)
                others = [
                    i for i in here if pool[i].band in bands and not affected[i] and not blocked[i]
                ]
                if sum(weight[i] for i in others) >= 3:
                    break
            if sum(weight[i] for i in others) < 3:
                lost += count
                continue
            top = sum(weight[i] * num[i] for i in mine) / sum(weight[i] * den[i] for i in mine)
            bottom = sum(weight[i] * num[i] for i in others) / sum(
                weight[i] * den[i] for i in others
            )
            total += (top - bottom) * count
            used += count
    return (total / used if used else float("nan")), used, lost


class Plain:
    def __init__(self, pool: Sequence[Player], july: Sequence[bool]) -> None:
        self.pool, self.july = pool, list(july)
        clusters: dict[str, int] = {}
        for p in pool:
            clusters.setdefault(p.team or p.id, len(clusters))
        self.cluster = [clusters[p.team or p.id] for p in pool]
        self.count = len(clusters)

    def blocked(self, group: Sequence[bool]) -> list[bool]:
        return [j or m for j, m in zip(self.july, mates(self.pool, group), strict=True)]

    def measure(
        self,
        group: Sequence[bool],
        num: Sequence[float],
        den: Sequence[float] | None = None,
        blocked: Sequence[bool] | None = None,
        drop: Sequence[bool] | None = None,
    ) -> Result:
        n = len(self.pool)
        den = den or [1.0] * n
        blocked = self.blocked(group) if blocked is None else blocked
        keep = [0 if drop and drop[i] else 1 for i in range(n)]
        group = [bool(g and k) for g, k in zip(group, keep, strict=True)]
        effect, used, lost = plain(self.pool, num, den, group, blocked, keep)
        if not used:
            return Result(0, lost, effect, effect, effect, effect, 0)
        rng = np.random.default_rng(429)
        found: list[float] = []
        redrawn = 0
        while len(found) < DRAWN:  # a draw with nobody to compare is drawn again
            chances = np.full(self.count, 1.0 / self.count)
            for row in rng.multinomial(self.count, chances, size=DRAWN - len(found)):
                times = [int(row[self.cluster[i]]) * keep[i] for i in range(n)]
                value = plain(self.pool, num, den, group, blocked, times)[0]
                if np.isfinite(value):
                    found.append(value)
                else:
                    redrawn += 1
        low, high = np.percentile(found, [2.5, 97.5])
        return Result(used, lost, effect, low, high, float(np.std(found, ddof=1)), redrawn)

    def placebo(self, group: Sequence[bool], num: Sequence[float]) -> list[float]:
        rng = np.random.default_rng(430)
        n = len(self.pool)
        labelled = [[False] * n for _ in range(DRAWN)]
        for position in ("QB", "RB", "WR", "TE"):
            for band in (0, 1, 2):
                cell = [
                    i for i, p in enumerate(self.pool) if p.position == position and p.band == band
                ]
                k = sum(group[i] for i in cell)
                free = [i for i in cell if not self.july[i]]
                if k:
                    order = np.argsort(rng.random((DRAWN, len(free))), axis=1)[:, :k]
                    for row, picks in zip(labelled, order, strict=True):
                        for pick in picks:
                            row[free[pick]] = True
        ones = [1.0] * n
        return [plain(self.pool, num, ones, row, self.blocked(row), [1] * n)[0] for row in labelled]


def printed(name: str, r: Result) -> str:
    if not r.affected:
        return f"  {name}: no affected player with a comparison ({r.dropped} dropped)"
    extra = f", {r.dropped} dropped" if r.dropped else ""
    extra += f", {r.redrawn} draws redone" if r.redrawn else ""
    return f"  {name}: {r.effect:+.4f} [{r.low:+.4f}, {r.high:+.4f}], {r.affected} affected{extra}"


@pytest.mark.parametrize(("rank_of_affected", "reading"), [(2, "SHOWN"), (90, "DEPENDS")])
def test_every_printed_line_matches_plain_loops(rank_of_affected: int, reading: str) -> None:
    rng = np.random.default_rng(5)
    pool: list[Player] = []
    for position, count in (("QB", 14), ("RB", 30), ("WR", 36), ("TE", 14)):
        for i in range(count):
            team = None if i == 5 else f"T{int(rng.integers(14))}"
            pool.append(Player(str(len(pool)), "x", position, i * 3 // count, 0.0, team, 8 + i % 9))
    n = len(pool)

    def some(share: float) -> list[bool]:
        return [bool(v) for v in rng.random(n) < share]

    affected = some(0.2)
    pool = [
        replace(p, projected=float(rng.uniform(150, 250)), rank=None if i == 7 else p.rank)
        for i, p in enumerate(pool)
    ]
    pool = [
        replace(p, rank=rank_of_affected) if a else p for p, a in zip(pool, affected, strict=True)
    ]
    july = [j and not a for j, a in zip(some(0.12), affected, strict=True)]
    kinds = {k: [a and i % 3 == j for i, a in enumerate(affected)] for j, k in enumerate(KINDS)}
    undated = [a and v for a, v in zip(affected, some(0.3), strict=True)]
    newest = [a and v for a, v in zip(affected, some(0.7), strict=True)]
    sides = {name: some(0.15) for name in SIDE_NAMES}
    out = some(0.15)
    season = [float(rng.uniform(100, 260) * (0.4 if a else 1.0)) for a in affected]
    late = [float(rng.uniform(40, 140) * (0.6 if a else 1.0)) for a in affected]

    def arr(flags: Sequence[bool]) -> np.ndarray[Any, Any]:
        return np.array(flags, dtype=bool)

    named = [a and v for a, v in zip(affected, some(0.7), strict=True)]
    found = Labels(
        arr(affected),
        {k: arr(v) for k, v in kinds.items()},
        arr(july),
        arr(undated),
        arr(newest),
        {k: arr(v) for k, v in sides.items()},
        arr(named),
        arr([False] * len(pool)),
    )
    got = score(pool, found, Totals(np.array(season), np.array(late), arr(out)), draws=DRAWN)

    p = Plain(pool, july)
    projected = [q.projected for q in pool]
    ratio = [s / q for s, q in zip(season, projected, strict=True)]
    curve = []
    for q in pool:
        if q.rank is None:
            curve.append(0.0)
        else:
            a, b, c = CURVE[q.position]
            x = float(np.log(q.rank + 3))
            curve.append(a * x * x + b * x + c)
    unranked = [c <= 0 for c in curve]
    against = [0.0 if u else s / c for s, c, u in zip(season, curve, unranked, strict=True)]
    main = p.measure(affected, ratio)
    baseline = p.measure(affected, against, drop=unranked)
    moved = p.placebo(affected, ratio)
    low = float(np.percentile(moved, 2.5))
    share = float(np.mean(np.array(moved) <= main.effect))
    text = verdict(main, low, baseline.effect)
    assert text.startswith(reading), (main, low, baseline.effect)

    def less(group: Sequence[bool]) -> list[bool]:
        return [a and not g for a, g in zip(affected, group, strict=True)]

    expected = [
        "",
        f"VERDICT: {text}",
        "",
        "Main question (actual / projected points, affected minus comparison)",
        printed("effect", main),
        f"  placebo: 2.5th percentile {low:+.4f}; share of draws at or below the effect "
        f"{share:.4f}",
        printed(f"against the cutoff-date baseline ({sum(unranked)} without a rank)", baseline),
        "",
        "Side results (never used to claim a win)",
    ]
    for name, group in sides.items():
        expected.append(printed(name, p.measure(group, ratio, drop=less(group))))
    for name, group in kinds.items():
        only = p.measure(group, ratio, blocked=p.blocked(affected), drop=less(group))
        expected.append(printed(f"{name} only", only))
    both = p.blocked(affected)
    dated = [a and not u for a, u in zip(affected, undated, strict=True)]
    expected.append(f"  affected resting only on undated evidence: {sum(undated)}")
    expected.append(printed("without them", p.measure(dated, ratio, blocked=both, drop=undated)))
    healthy = p.measure(affected, ratio, blocked=both, drop=out)
    expected.append(printed(f"without players out in week 1 ({sum(out)})", healthy))
    expected.append(
        printed("newest injury report only", p.measure(newest, ratio, drop=less(newest)))
    )
    expected.append(
        printed("injuries with a named length only", p.measure(named, ratio, drop=less(named)))
    )
    back = p.measure(affected, ratio, blocked=july)
    expected.append(printed("same-team players back in comparison", back))
    scaled = [v / (q * 9 / 17) for v, q in zip(late, projected, strict=True)]
    expected.append(printed("weeks 9-17 only", p.measure(affected, scaled, blocked=both)))
    summed = p.measure(affected, season, projected, blocked=both)
    expected.append(printed("ratio of summed points", summed))
    assert got == expected


# --------------------------------------------------------- the plan's numbers and edges


def test_the_plans_constants() -> None:
    assert (score2026.BOOT_SEED, score2026.PLACEBO_SEED, score2026.DRAWS) == (429, 430, 10_000)
    assert datetime(2026, 8, 22, tzinfo=UTC) == score2026.CUTOFF
    assert datetime(2026, 8, 1, tzinfo=UTC) == score2026.AUGUST
    assert datetime(2026, 7, 1, tzinfo=UTC) == score2026.JULY
    assert date(2026, 8, 21) == score2026.RANKS_LAST
    assert date(2027, 1, 7) == score2026.SCORE_FROM
    assert score2026.WEEKS == (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17)
    assert score2026.LATE_WEEKS == (9, 10, 11, 12, 13, 14, 15, 16, 17)
    assert (score2026.MAX_ADP, score2026.BAND_EDGES) == (200, (60, 120, 200))
    assert score2026.JOIN_ORDER == ((1, 2), (0, 2), (1, 0))
    assert (score2026.MIN_COMPARISON, score2026.MIN_AFFECTED) == (3, 8)
    assert score2026.DETECTABLE == 2.8
    assert score2026.L1_CURVE == CURVE


def test_eight_affected_players_are_enough() -> None:
    assert verdict(result(-0.3, -0.5, -0.1, affected=8), -0.2, -0.2).startswith("SHOWN")


def test_pool_edges(tmp_path: Path) -> None:
    rows = [
        {
            "player_id": str(i),
            "season": "2026",
            "category": "proj",
            "player": {"position": "RB"},
            "stats": {"adp_ppr": adp, "pts_ppr": points},
        }
        for i, (adp, points) in enumerate(
            [(60, 1), (60.5, 1), (120, 1), (120.5, 1), (200, 1), (200.5, 1), (5, 0)]
        )
    ]
    path = tmp_path / "p.json"
    path.write_text(json.dumps(rows))
    pool, unprojected = score2026.load_pool(path)
    assert [p.band for p in pool] == [0, 1, 1, 2, 2]
    assert unprojected == 1


def test_an_item_of_1_august_is_in_the_window(tmp_path: Path) -> None:
    season = Season(tmp_path, stored="2026-08-01T00:00:00+00:00")
    news = score2026.load_news([season.events], season.evidence)
    assert (len(news.august), len(news.july)) == (3, 0)


def test_only_these_july_events_exclude_an_unaffected_player() -> None:
    pool = [Player(str(i), "x", "RB", 0, 1.0) for i in (1, 2)]
    august = [seen(event("injury", detail="out_short"))]
    july = [
        seen(event("injury", detail="out_short")),
        seen(event("role_change", detail="up", player_id="2")),
    ]
    assert labels(pool, august, july).july.tolist() == [False, False]


def test_scores_on_the_day_and_ranks_by_consensus(
    season: Season, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(news_cli, "_now", lambda: datetime(2027, 1, 7, tzinfo=UTC))
    assert main(season.args("--check")) == 0
    ranks, _ = score2026.load_ranks(season.ranks, season.playerids)
    assert [ranks[str(i), "WR"][0] for i in (1, 2, 10)] == [1, 2, 10]
    assert main(season.args("--results", str(season.weekly))) == 0


def test_totals_add_the_right_weeks() -> None:
    pool = [Player("1", "x", "RB", 0, 1.0), Player("2", "x", "RB", 0, 1.0)]
    weeks = {
        w: score2026.Week({"1": float(w)}, frozenset({"1"} if w > 1 else {"1", "2"}))
        for w in range(1, 18)
    }
    found = score2026.totals(pool, weeks)
    assert found.season.tolist() == [153.0, 0.0]
    assert found.late.tolist() == [117.0, 0.0]
    assert found.out_week1.tolist() == [False, False]


def test_an_injury_of_unknown_length_counts_except_in_the_named_side_result() -> None:
    pool = [Player(str(i), f"p{i}", "RB", 0, 1.0, str(i)) for i in range(1, 6)]
    unknown = {"detail": "length_unknown"}
    august = [
        seen(event("injury", player_id="1", **unknown)),
        seen(event("injury", player_id="2", **unknown)),
        seen(event("suspension", player_id="2", games=2)),
        seen(event("injury", player_id="3", detail="out_short")),
    ]
    july = [
        seen(event("injury", player_id="4", **unknown)),
        seen(event("injury", player_id="5", **unknown)),
        seen(event("role_change", player_id="5", detail="down")),
    ]
    assert kind_of(event("injury", **unknown)) == "injury"
    found = labels(pool, august, july)
    assert found.affected.tolist() == [True, True, True, False, False]
    assert found.named.tolist() == [False, True, True, False, False]
    assert found.newest.tolist() == [True, True, True, False, False]
    assert found.july.tolist() == [False, False, False, True, True]
    assert found.july_unknown.tolist() == [False, False, False, True, False]


def test_the_named_length_result_leaves_unknown_lengths_on_neither_side() -> None:
    pool = [Player(str(i), f"p{i}", "RB", 0, 1.0, str(i)) for i in range(6)]
    projected = np.ones(6)
    points = np.array([0.5, 0.1, 1.0, 1.0, 1.0, 1.0])
    affected = np.array([True, True, False, False, False, False])
    named = np.array([True, False, False, False, False, False])
    nothing = np.zeros(6, dtype=bool)
    found = Labels(
        affected,
        {kind: nothing for kind in score2026.KINDS},
        nothing,
        nothing,
        affected,
        {name: nothing for name in score2026.SIDES},
        named,
        nothing,
    )
    lines = score(pool, found, Totals(points, projected, nothing), draws=50)
    shape = Shape.of(pool)
    ratio, ones = points / projected, np.ones(6)
    alone = measure(shape, Variant(named, ratio, ones, nothing, affected & ~named), draws=50)
    assert score2026._line("injuries with a named length only", alone) in lines
    assert alone.effect == pytest.approx(0.5 - 1.0)  # player 1 is not a comparison
    mixed_in = measure(shape, Variant(named, ratio, ones, nothing, nothing), draws=50)
    assert mixed_in.effect == pytest.approx(0.5 - (0.1 + 4.0) / 5)


def test_july_unknown_leaves_out_affected_players_and_is_what_gets_printed() -> None:
    pool = [Player(str(i), f"p{i}", "RB", 0, 1.0, str(i)) for i in range(1, 5)]
    august = [seen(event("injury", player_id="1", detail="out_short"))]
    july = [
        seen(event("injury", player_id="1", detail="length_unknown")),
        seen(event("injury", player_id="2", detail="length_unknown")),
        seen(event("injury", player_id="3", detail="out_long")),
    ]
    found = labels(pool, august, july)
    assert found.july.tolist() == [False, True, True, False]
    assert found.july_unknown.tolist() == [False, True, False, False]
    lines = score2026.describe(pool, found, News(august, july, {}, 0, frozenset(), "head"), 0)
    assert "left out for July news only because of an injury of unknown length: 1" in lines
