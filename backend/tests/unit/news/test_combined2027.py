"""``news score-2027 combined`` (#871) on made-up values: every step against a hand-worked number,
the fixed rules, the false-alarm check on made-up seasons, and the command end to end with its
refusals. No network and no real result."""

from __future__ import annotations

import csv
import json
import re
import shutil
import string
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ontheclock.cli import main
from ontheclock.inseason.store import CaptureStore
from ontheclock.news import combined2027 as c27
from ontheclock.news import score2027 as s27
from ontheclock.news.score2027 import POSITIONS, ScoreError, sha256_of

FREE = {"QB": 14.0, "RB": 8.0, "WR": 9.0, "TE": 7.0}
COUNTS = {"QB": 6, "RB": 10, "WR": 12, "TE": 6}


def letters(number: int) -> str:
    """A name with letters only (the matcher drops digits)."""
    out = ""
    for _ in range(3):
        number, rest = divmod(number, 26)
        out += string.ascii_lowercase[rest]
    return out


def sleeper_id(position: str, number: int) -> str:
    return f"{position.lower()}{number}"


def name_of(position: str, number: int) -> str:
    return f"{position.lower()}x {letters(number)}"


def season_cutoff(season: int) -> datetime:
    return datetime(season, 8, 27, 23, 59, tzinfo=UTC)


# ------------------------------------------------------------------- the pure pieces


def test_the_packaged_coefficients_are_the_ones_the_amendment_names() -> None:
    coef = c27.load_coefficients()
    assert coef.sha256 == c27.COEFFICIENTS_SHA256
    assert coef.gap_points == 6.366
    assert (coef.questionable, coef.reserve) == (0.1772, 0.5205)
    assert dict(coef.free_agent) == FREE
    assert len(coef.curve) == len(coef.explained_by) == 15


def test_a_changed_coefficients_file_is_refused(tmp_path: Path) -> None:
    copy = tmp_path / "combined2027.json"
    shutil.copy(c27.COEFFICIENTS, copy)
    copy.write_text(copy.read_text().replace("6.366", "6.367"), encoding="utf-8")
    with pytest.raises(ScoreError, match="SHA-256"):
        c27.load_coefficients(copy)


@pytest.mark.parametrize(
    ("roster", "injury", "group"),
    [
        ("Active", "", 0),
        ("Active", None, 0),
        ("Active", "Questionable", 1),
        ("Active", "Doubtful", 0),
        ("Active", "Out", 0),
        ("Inactive", "IR", 2),
        ("Active", "PUP", 2),
        ("Active", "NFI", 2),
        ("Injured Reserve", "", 2),
        ("Injured Reserve", "Probable", 2),
        ("Physically Unable to Perform", "", 2),
        ("Non Football Injury", "", 2),
        ("Injured Reserve", "Questionable", 1),
        ("Injured Reserve", "Out", 0),
        ("Active", "NA", 0),
        ("Injured Reserve", "NA", 0),
        ("Injured Reserve", "DNR", 0),
        ("Did Not Report", "IR", 0),
        ("Voluntary Opt Out", "", 0),
        ("Commissioner Exempt List", "Questionable", 0),
        ("Did Not Report", "Questionable", 0),
    ],
)
def test_both_status_cuts_and_what_counts_as_healthy(
    roster: str | None, injury: str | None, group: int
) -> None:
    assert c27.status_group(roster, injury) == group


def test_the_design_has_the_studys_fifteen_columns() -> None:
    positions = ["QB", "RB", "WR", "TE"]
    erank = np.array([2.0, 5.0, 7.0, 3.0])
    catches = np.array([0.0, 3.0, 4.0, 2.0])
    x = c27.design(positions, erank, catches)
    assert x.shape == (4, 15)
    ln = np.log(erank + 3.0)
    expected = np.zeros((4, 15))
    expected[0, 0:3] = [1, ln[0], ln[0] ** 2]
    expected[1, 3:7] = [1, ln[1], ln[1] ** 2, 3.0]
    expected[2, 7:11] = [1, ln[2], ln[2] ** 2, 4.0]
    expected[3, 11:15] = [1, ln[3], ln[3] ** 2, 2.0]
    assert np.allclose(x, expected)
    # the fitted columns in the packaged file are in this order
    assert json.loads(c27.COEFFICIENTS.read_text())["columns"][6] == "RB:catches"


# ------------------------------------------------------------------- the files


class World:
    """Made-up input files for the seasons asked for."""

    def __init__(self, root: Path, seasons: tuple[int, ...] = (2027, 2028)) -> None:
        self.root = root
        self.seasons = seasons
        self.ids = root / "db_playerids.csv"
        self.ranks = root / "db_fpecr.parquet"
        self.captures = root / "captures"
        self.catches = root / "catches"
        self.results = root / "results"
        self.prices = {s: root / f"prices-{s}.csv" for s in seasons}
        self.rng = np.random.default_rng(7)
        self.truth: dict[int, dict[str, float]] = {}
        self.ranked: dict[str, list[str]] = {}
        root.mkdir(parents=True, exist_ok=True)
        self.catches.mkdir(exist_ok=True)
        self.results.mkdir(exist_ok=True)
        self._ids()
        for season in seasons:
            self._season(season)
        self._ranks()

    def players(self) -> list[tuple[str, int]]:
        return [(p, i) for p, n in COUNTS.items() for i in range(1, n + 1)]

    def _ids(self) -> None:
        with self.ids.open("w", newline="", encoding="utf-8") as handle:
            out = csv.writer(handle)
            out.writerow(["sleeper_id", "fantasypros_id", "gsis_id", "name", "position"])
            for position, number in self.players():
                out.writerow(
                    [
                        sleeper_id(position, number),
                        f"fp-{sleeper_id(position, number)}",
                        f"g-{sleeper_id(position, number)}",
                        name_of(position, number).title(),
                        position,
                    ]
                )

    def _ranks(self) -> None:
        rows = []
        pages = {
            "QB": "/nfl/rankings/qb-cheatsheets.php",
            "RB": "/nfl/rankings/ppr-rb-cheatsheets.php",
            "WR": "/nfl/rankings/ppr-wr-cheatsheets.php",
            "TE": "/nfl/rankings/ppr-te-cheatsheets.php",
        }
        for season in self.seasons:
            for scraped in (
                date(season, 8, 20),
                date(season, 8, 26),
            ):
                for position, number in self.players():
                    # rank by number, but a second scrape swaps nothing (made-up)
                    rows.append(
                        {
                            "ecr_type": "rp",
                            "fp_page": pages[position],
                            "scrape_date": scraped.isoformat(),
                            "id": f"fp-{sleeper_id(position, number)}",
                            "pos": position,
                            "ecr": float(number + (0.0 if scraped.day == 26 else 0.5)),
                            "player": name_of(position, number).title(),
                        }
                    )
        pq.write_table(pa.Table.from_pylist(rows), self.ranks)

    def _season(self, season: int) -> None:
        store = CaptureStore(self.captures)
        players: dict[str, dict[str, Any]] = {}
        for position, number in self.players():
            players[sleeper_id(position, number)] = {
                "position": position,
                "team": f"T{(number + len(position)) % 5}",
                "status": "Active",
                "injury_status": None,
            }
        # one Questionable and one reserve player at running back
        players[sleeper_id("RB", 2)]["injury_status"] = "Questionable"
        players[sleeper_id("RB", 3)]["status"] = "Injured Reserve"
        store.record(
            "players",
            "nfl",
            players,
            datetime(season, 8, 26, 6, 0, tzinfo=UTC),
            rows=len(players),
        )
        with self.prices[season].open("w", newline="", encoding="utf-8") as handle:
            out = csv.writer(handle)
            out.writerow(["season", "name", "position", "adp", "share", "rooms"])
            for position, number in self.players():
                if (position, number) == ("WR", 12):
                    continue  # no price
                paid = (1.5 if number == 3 else number) + (3 if position == "RB" else 0)
                out.writerow([season, name_of(position, number).title(), position, paid, 0.5, 10])
            out.writerow([season, "Nobody Atall", "WR", 5, 0.5, 10])  # not in the copy
            out.writerow([1999, "Old Season", "WR", 1, 0.5, 10])
        with (self.catches / f"stats_player_week_{season - 1}.csv").open(
            "w", newline="", encoding="utf-8"
        ) as handle:
            out = csv.writer(handle)
            out.writerow(["player_id", "season_type", "week", "receptions"])
            for position, number in self.players():
                if position == "QB" or (position, number) == ("WR", 11):
                    continue  # no line last season
                for week in (1, 2):
                    out.writerow([f"g-{sleeper_id(position, number)}", "REG", week, 2 * number])
                out.writerow([f"g-{sleeper_id(position, number)}", "POST", 1, 99])
        truth = {}
        for position, number in self.players():
            truth[sleeper_id(position, number)] = float(
                FREE[position] * 17 + 40 - 4 * number + self.rng.normal(0, 8)
            )
        self.truth[season] = truth
        for week in range(1, 18):
            rows = []
            for player, total in truth.items():
                if player == sleeper_id("TE", 6):
                    continue  # never played
                rows.append(
                    {
                        "player_id": player,
                        "season": str(season),
                        "week": week,
                        "category": "stat",
                        "stats": {"gp": 1.0, "pts_ppr": total / 16 if week != 5 else 0.0},
                    }
                )
            rows += [
                {
                    "player_id": str(5000 + i),
                    "season": str(season),
                    "week": week,
                    "category": "stat",
                    "stats": {"gp": 1.0, "pts_ppr": 1.0},
                }
                for i in range(220)
            ]
            (self.results / f"{season}-w{week:02d}.json").write_text(json.dumps(rows))
        self._has_week_18(season)

    def _has_week_18(self, season: int) -> None:
        """The combined number reads weeks 1 to 17 only: week 18 is never needed."""
        assert not (self.results / f"{season}-w18.json").exists()

    def args(self, *extra: str, seasons: tuple[int, ...] | None = None) -> list[str]:
        use = seasons or self.seasons
        out = [
            "news", "score-2027", "combined",
            "--seasons", *[str(s) for s in use],
            "--ranks", str(self.ranks),
            "--ids", str(self.ids),
            "--captures", str(self.captures),
            "--catches", str(self.catches),
            "--results", str(self.results),
        ]  # fmt: skip
        for season in use:
            out += ["--prices", f"{season}={self.root / f'prices-{season}.csv'}"]
        return [*out, *extra]


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path / "w")


def build(world: World, season: int = 2027) -> c27.Season:
    coef = c27.load_coefficients()
    ids = c27.read_ids(world.ids)
    store = CaptureStore(world.captures)
    capture = store.as_of("players", "nfl", season_cutoff(season))
    assert capture is not None
    have = store.load(capture)
    ranking = c27.read_ranking(world.ranks.read_bytes(), ids, have, season_cutoff(season))
    prices = c27.read_prices(world.prices[season], season)
    catches = c27.read_catches(world.catches / f"stats_player_week_{season - 1}.csv", ids)
    return c27.build_season(season, ranking, prices, have, ids, catches, coef)


def test_ranks_are_the_newest_whole_scrape_on_or_before_the_cutoff(world: World) -> None:
    ids = c27.read_ids(world.ids)
    have: dict[str, Any] = {sleeper_id(p, n): {} for p, n in world.players()}
    ranking = c27.read_ranking(world.ranks.read_bytes(), ids, have, season_cutoff(2027))
    assert ranking.scraped == date(2027, 8, 26)
    assert ranking.order["RB"][:3] == ("rb1", "rb2", "rb3")
    # a cutoff before the later scrape reads the earlier one
    early = datetime(2027, 8, 22, tzinfo=UTC)
    assert c27.read_ranking(world.ranks.read_bytes(), ids, have, early).scraped == date(2027, 8, 20)
    # nobody twice, nobody without a Sleeper id
    without = dict(have)
    del without["qb1"]
    missed = c27.read_ranking(world.ranks.read_bytes(), ids, without, season_cutoff(2027))
    assert "qb1" not in missed.order["QB"]
    assert ("QB", name_of("QB", 1).title()) in missed.unmatched


def test_ranks_older_than_14_days_or_missing_a_page_are_refused(world: World) -> None:
    ids = c27.read_ids(world.ids)
    have: dict[str, Any] = {sleeper_id(p, n): {} for p, n in world.players()}
    with pytest.raises(ScoreError, match="more than 14 days"):
        c27.read_ranking(world.ranks.read_bytes(), ids, have, datetime(2027, 9, 20, tzinfo=UTC))
    with pytest.raises(ScoreError, match="holds all four"):
        c27.read_ranking(world.ranks.read_bytes(), ids, have, datetime(2027, 8, 1, tzinfo=UTC))
    rows = [r for r in pq.read_table(world.ranks).to_pylist() if "te-cheat" not in r["fp_page"]]
    pq.write_table(pa.Table.from_pylist(rows), world.ranks)
    with pytest.raises(ScoreError, match="holds all four"):
        c27.read_ranking(world.ranks.read_bytes(), ids, have, season_cutoff(2027))


def test_the_gap_of_one_season_by_hand(world: World) -> None:
    season = build(world)
    coef = c27.load_coefficients()
    assert len(season.ids) == sum(COUNTS.values())  # every player is inside the top lists
    by_id = {p: i for i, p in enumerate(season.ids)}
    # expert rank: the number; paid rank: players sorted by price, ties by id
    qb3 = by_id["qb3"]
    assert (season.erank[qb3], season.urank[qb3]) == (3.0, 2.0)  # priced 1.5: second
    # a player with no price: last paid rank + 5 (11 paid receivers: the twelfth has none)
    wr12 = by_id["wr12"]
    assert season.erank[wr12] == 12.0
    assert season.urank[wr12] == 11 + 5
    assert season.unpriced == 1
    # last season's catches: two weeks of 2 x number; WR 11 had no line: the packaged value
    catches = dict(zip(season.ids, season.catches, strict=True))
    assert catches["rb4"] == 8.0
    assert catches["wr11"] == coef.catches_none["WR"]
    assert catches["qb1"] == 0.0
    # the gap by hand, position by position
    raw = np.log(season.erank + 3) - np.log(season.urank + 3)
    z = raw / raw.std(ddof=1)
    e = z.copy()
    for i, p in enumerate(season.positions):
        k = POSITIONS.index(p)
        ln = np.log(season.erank[i] + 3)
        start = [0, 3, 7, 11][k]
        explained = coef.explained_by[start] + coef.explained_by[start + 1] * ln
        explained += coef.explained_by[start + 2] * ln * ln
        if p != "QB":
            explained += coef.explained_by[start + 3] * season.catches[i]
        e[i] -= explained
    expected = 6.366 * (e - e.mean())
    assert np.allclose(season.gap, expected)
    assert abs(season.gap.mean()) < 1e-9


def test_status_team_and_the_players_missing_from_a_list(world: World) -> None:
    season = build(world)
    group = dict(zip(season.ids, season.group.tolist(), strict=True))
    assert (group["rb2"], group["rb3"], group["rb4"]) == (1, 2, 0)
    # teams come from the same copy: five teams, none alone
    assert len(set(season.team.tolist())) == 5
    # a player on neither the experts' nor the paid list is never made up
    assert "nobody" not in season.ids


def test_a_player_on_one_list_only_gets_that_lists_last_rank_plus_five(tmp_path: Path) -> None:
    world = World(tmp_path / "w", (2027,))
    rows = [r for r in pq.read_table(world.ranks).to_pylist() if r["id"] != "fp-te5"]
    pq.write_table(pa.Table.from_pylist(rows), world.ranks)
    season = build(world)
    te5 = season.ids.index("te5")
    # the experts' list holds five tight ends now; te5 is priced and so still a player
    assert season.erank[te5] == 5 + c27.MISSING_PLUS
    assert season.urank[te5] != 5 + c27.MISSING_PLUS


def test_a_player_with_no_team_is_a_group_of_his_own(world: World) -> None:
    ids = c27.read_ids(world.ids)
    store = CaptureStore(world.captures)
    capture = store.as_of("players", "nfl", season_cutoff(2027))
    assert capture is not None
    have = store.load(capture)
    for player in ("wr1", "wr2"):
        have[player]["team"] = None
    ranking = c27.read_ranking(world.ranks.read_bytes(), ids, have, season_cutoff(2027))
    prices = c27.read_prices(world.prices[2027], 2027)
    catches = c27.read_catches(world.catches / "stats_player_week_2026.csv", ids)
    season = c27.build_season(2027, ranking, prices, have, ids, catches, c27.load_coefficients())
    teams = dict(zip(season.ids, season.team.tolist(), strict=True))
    assert len({teams["wr1"], teams["wr2"]}) == 2
    assert teams["wr1"] not in {teams[p] for p in season.ids if p not in ("wr1", "wr2")}


def test_the_last_status_copy_before_the_cutoff_is_the_one_used(tmp_path: Path) -> None:
    world = World(tmp_path / "w", (2027,))
    store = CaptureStore(world.captures)
    first = store.as_of("players", "nfl", season_cutoff(2027))
    assert first is not None
    changed = store.load(first)
    changed["rb4"]["injury_status"] = "Questionable"
    store.record(
        "players", "nfl", changed, datetime(2027, 8, 27, 12, tzinfo=UTC), rows=len(changed)
    )
    later = dict(changed, rb5={**changed["rb5"], "injury_status": "IR"})
    store.record("players", "nfl", later, datetime(2027, 8, 28, 6, tzinfo=UTC), rows=len(later))
    season = build(world)
    group = dict(zip(season.ids, season.group.tolist(), strict=True))
    # the copy of 27 August noon is the last before the cutoff; the one of the 28th is never used
    assert (group["rb4"], group["rb5"]) == (1, 0)


# ------------------------------------------------------------------- results and changes


def test_results_fill_missed_games_at_the_free_agents_level(world: World) -> None:
    season = build(world)
    lines: list[str] = []
    result = c27.load_results(world.results, season, c27.load_coefficients(), lines.append)
    assert len(lines) == 17  # weeks 1 to 17, a hash for each file
    assert all(line.startswith("input 2027-w") for line in lines)
    truth = world.truth[2027]
    for i, player in enumerate(season.ids):
        if player == "te6":
            # never played: 16 missed games at 7 a game, over 17 games
            assert result.games[i] == 0
            assert result.value[i] == pytest.approx(16 * 7.0 * 17 / 16)
            assert result.per_game[i] == 0.0
        else:
            # a game with 0 points still counts as played: 17 of the 16 possible, none missed
            assert result.games[i] == 17.0
            assert result.value[i] == pytest.approx(truth[player] * 17 / 16)
            assert result.per_game[i] == pytest.approx(truth[player])


def test_a_player_who_missed_games_is_filled_at_the_free_agents_level(world: World) -> None:
    season = build(world)
    for week in range(10, 18):  # rb1 has no line from week 10: he played 9 games
        path = world.results / f"2027-w{week:02d}.json"
        rows = [r for r in json.loads(path.read_text()) if r["player_id"] != "rb1"]
        path.write_text(json.dumps(rows))
    result = c27.load_results(world.results, season, c27.load_coefficients(), lambda _: None)
    i = season.ids.index("rb1")
    points = world.truth[2027]["rb1"] / 16 * 8  # weeks 1 to 9, one of them with 0 points
    assert result.games[i] == 9.0
    assert result.value[i] == pytest.approx((points + 7 * 8.0) * 17 / 16)  # 7 missed of 16
    assert result.per_game[i] == pytest.approx(17 * points / 9)


def test_a_missing_week_stops_the_run(world: World) -> None:
    (world.results / "2027-w09.json").unlink()
    with pytest.raises(ScoreError, match="week 9"):
        c27.load_results(world.results, build(world), c27.load_coefficients(), lambda _: None)


def test_the_experts_value_and_both_status_cuts_by_hand(world: World) -> None:
    season = build(world)
    coef = c27.load_coefficients()
    result = c27.load_results(world.results, season, coef, lambda _: None)
    found = c27.changes(season, result.value, coef)
    curve = c27.design(season.positions, season.erank, season.catches) @ coef.curve
    assert np.allclose(found.expert, curve + (result.value - curve).mean())
    assert (result.value - found.expert).mean() == pytest.approx(0.0, abs=1e-9)
    free = np.array([FREE[p] for p in season.positions]) * 17
    above = np.maximum(0.0, found.expert - free)
    for i, group in enumerate(season.group.tolist()):
        want = {0: 0.0, 1: -0.1772 * above[i], 2: -0.5205 * above[i]}[group]
        assert found.status[i] == pytest.approx(want)
    assert (season.group == 1).sum() == 1
    assert (season.group == 2).sum() == 1
    assert np.array_equal(found.gap, season.gap)
    assert np.allclose(found.both, found.gap + found.status)
    assert c27.agreement(result.value, found.both, found.expert) == pytest.approx(
        float(((result.value - found.expert) * found.both).mean())
    )


# ------------------------------------------------------------------- the pass rule


def made_up(
    rng: np.random.Generator, number: int
) -> tuple[c27.Season, c27.Changes, np.ndarray[Any, np.dtype[np.float64]]]:
    """A season of the real size, with results that do not depend on the number (no effect)."""
    counts = {"QB": 24, "RB": 60, "WR": 75, "TE": 24}
    positions: list[str] = []
    erank: list[float] = []
    for p, n in counts.items():
        positions += [p] * n
        erank += [float(i + 1) for i in range(n)]
    n = len(positions)
    urank = np.array(erank) + rng.integers(-8, 9, n)
    urank = np.maximum(urank, 1.0)
    raw = np.log(np.array(erank) + 3) - np.log(urank + 3)
    gap = 6.366 * (raw / raw.std(ddof=1) - (raw / raw.std(ddof=1)).mean())
    group = rng.choice([0, 1, 2], n, p=[0.8, 0.14, 0.06]).astype(np.int64)
    team = rng.integers(0, 32, n).astype(np.int64)
    season = c27.Season(
        2027 + number % 2,
        tuple(f"p{i}" for i in range(n)),
        tuple(positions),
        np.array(erank),
        urank.astype(float),
        0,
        group,
        np.zeros(n),
        team,
        gap,
    )
    coef = c27.load_coefficients()
    curve = c27.design(season.positions, season.erank, season.catches) @ coef.curve
    value = curve + rng.normal(0, 55, n)
    return season, c27.changes(season, value, coef), value


def run_false(kind: str, trials: int, level: float = 2.5, draws: int = 200) -> int:
    rng = np.random.default_rng(99)
    passed = 0
    for _ in range(trials):
        seasons, parts, values = [], [], []
        for k in range(2):
            season, change, value = made_up(rng, k)
            if kind == "dealt":
                index = c27.dealt_index(season, 1, rng)[0]
                use = change.both[index]
            elif kind == "x0.9":
                use = -0.1 * change.expert
            elif kind == "pulled":
                mean = np.array(
                    [
                        change.expert[np.asarray(season.positions) == p].mean()
                        for p in season.positions
                    ]
                )
                use = 0.1 * (mean - change.expert)
            else:
                raise AssertionError(kind)
            seasons.append(season)
            parts.append((use, change.expert))
            values.append(value)
        verdict = c27.judge(
            seasons, values, [p[0] for p in parts], [p[1] for p in parts], level, draws
        )
        passed += verdict.shown
    return passed


def test_dealt_changes_pass_at_most_two_and_a_half_percent_of_made_up_seasons() -> None:
    assert run_false("dealt", 1000) <= 25


@pytest.mark.parametrize("kind", ["x0.9", "pulled"])
def test_a_version_made_of_the_experts_own_order_is_never_shown(kind: str) -> None:
    assert run_false(kind, 300) == 0


def planted(size: float, trials: int, level: float = 2.5) -> int:
    """Seasons in which the true result moves ``size`` times the change, shown out of ``trials``."""
    rng = np.random.default_rng(5)
    coef = c27.load_coefficients()
    shown = 0
    for _ in range(trials):
        seasons, change, expert, values = [], [], [], []
        for k in range(2):
            season, found, value = made_up(rng, k)
            result = value + size * found.both
            seasons.append(season)
            values.append(result)
            change.append(found.both)
            expert.append(c27.changes(season, result, coef).expert)
        shown += c27.judge(seasons, values, change, expert, level, 300).shown
    return shown


def test_a_planted_effect_is_found_and_a_missing_one_is_not() -> None:
    assert planted(4.0, 20) >= 18
    assert planted(0.0, 20) == 0


def test_the_level_sets_the_range_and_the_dealt_limit() -> None:
    rng = np.random.default_rng(3)
    seasons, change, expert, values = [], [], [], []
    for k in range(2):
        season, found, value = made_up(rng, k)
        seasons.append(season)
        change.append(found.both)
        expert.append(found.expert)
        values.append(value + 2.0 * found.both)
    strict = c27.judge(seasons, values, change, expert, c27.LEVEL, 400)
    loose = c27.judge(seasons, values, change, expert, c27.LEVEL_MAIN_SHOWN, 400)
    assert (strict.level, loose.level) == (0.5, 2.5)
    assert strict.agreement == loose.agreement
    assert strict.low <= loose.low
    assert strict.high >= loose.high
    assert strict.dealt_limit >= loose.dealt_limit
    assert "99% range" in strict.lines()[1]
    assert "95% range" in loose.lines()[1]
    assert "99.5% of dealt" in strict.lines()[2]
    assert "97.5% of dealt" in loose.lines()[2]


def test_the_same_inputs_give_the_same_verdict() -> None:
    rng = np.random.default_rng(3)
    season, found, value = made_up(rng, 0)
    args = ([season], [value], [found.both], [found.expert], 0.5, 300)
    assert c27.judge(*args) == c27.judge(*args)


def test_dealing_stays_inside_blocks_of_six_at_one_position() -> None:
    rng = np.random.default_rng(1)
    season, _, _ = made_up(rng, 0)
    index = c27.dealt_index(season, 50, np.random.default_rng(2))
    positions = np.asarray(season.positions)
    for row in index:
        assert np.array_equal(np.sort(row), np.arange(len(row)))
        assert np.array_equal(positions[row], positions)
        near = np.abs(season.erank[row] - season.erank)
        assert near.max() <= 5  # the same block of six at the position
    assert len({tuple(r) for r in index.tolist()}) > 40  # not the same deal each time


# ------------------------------------------------------------------- the command


def run_cli(args: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = main(args)
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.fixture
def few_draws(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(c27, "DRAWS", 400)
    original = c27.run

    def quick(request: c27.Request, say: Any, draws: int = 400) -> None:
        original(request, say, draws)

    monkeypatch.setattr(c27, "run", quick)


def test_two_seasons_give_a_verdict_and_one_never_does(
    world: World, capsys: pytest.CaptureFixture[str], few_draws: None
) -> None:
    code, out, err = run_cli(world.args(), capsys)
    assert (code, err) == (0, "")
    assert out.startswith("combined2027_v1 sha256:")
    assert f"coefficients combined2027.json sha256:{c27.COEFFICIENTS_SHA256}" in out
    assert "verdict:" in out
    assert "error rate 0.5%" in out
    assert "99% range" in out
    assert "2027: 34 players (6 QB, 10 RB, 12 WR, 6 TE), 1 without a price, 1 Questionable" in out
    assert "input stats_player_week_2026.csv sha256:" in out
    assert "priced before pick 190 and not matched: 1 (Nobody Atall (WR, 5))" in out
    assert "side results, no verdict:" in out
    for line in ("gap alone", "status alone", "squared error cut", "RB:", "WR:", "TE:", "QB:"):
        assert line in out
    code, out, err = run_cli(world.args(seasons=(2027,)), capsys)
    assert (code, err) == (0, "")
    assert "\nverdict:" not in out
    assert "no verdict from one season" in out


def test_main_shown_moves_the_level_to_two_and_a_half(
    world: World, capsys: pytest.CaptureFixture[str], few_draws: None
) -> None:
    _, out, _ = run_cli(world.args("--main-shown"), capsys)
    assert "error rate 2.5% (the main version was shown)" in out
    assert "95% range" in out
    assert "97.5% of dealt" in out


def test_check_opens_no_results_file(
    world: World, capsys: pytest.CaptureFixture[str], few_draws: None
) -> None:
    shutil.rmtree(world.results)
    code, out, err = run_cli(world.args("--check"), capsys)
    assert (code, err) == (0, "")
    assert "--check: no results file was opened" in out
    assert "verdict" not in out
    assert "-w" not in out  # no weekly results file named


def test_a_missing_or_late_input_stops_the_run_with_the_reason(
    world: World, capsys: pytest.CaptureFixture[str], few_draws: None
) -> None:
    # a season with no prices file at all
    args = world.args()
    at = args.index(f"2028={world.prices[2028]}")
    code, _, err = run_cli([*args[: at - 1], *args[at + 1 :]], capsys)
    assert code == 1
    assert "no prices file for 2028" in err
    # a prices file with no rows for the season
    world.prices[2028].write_text("season,name,position,adp,share,rooms\n2020,A B,WR,1,1,1\n")
    code, _, err = run_cli(world.args(), capsys)
    assert code == 1
    assert "has no prices for 2028" in err
    # a results week that is missing
    world2 = World(world.root / "again")
    (world2.results / "2028-w03.json").unlink()
    code, _, err = run_cli(world2.args(), capsys)
    assert code == 1
    assert "week 3 of 2028 is missing" in err
    # ranks scraped too long before the cutoff
    world3 = World(world.root / "third", (2027,))
    rows = [r | {"scrape_date": "2027-08-01"} for r in pq.read_table(world3.ranks).to_pylist()]
    pq.write_table(pa.Table.from_pylist(rows), world3.ranks)
    code, _, err = run_cli(world3.args(), capsys)
    assert code == 1
    assert "more than 14 days" in err
    # no status copy before the cutoff
    world4 = World(world.root / "fourth", (2027,))
    code, _, err = run_cli(world4.args("--cutoff", "2027=2027-08-20T00:00:00+00:00"), capsys)
    assert code == 1
    assert "no player status copy" in err
    # the first season is 2027, and the plan has no third
    code, _, err = run_cli(world.args(seasons=(2026,)), capsys)
    assert code == 1
    assert "2027 and 2028 only" in err
    code, _, err = run_cli(world.args(seasons=(2028, 2029)), capsys)
    assert code == 1
    assert "2027 and 2028 only" in err


def test_a_changed_coefficients_file_stops_the_command(
    world: World,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    copy = tmp_path / "combined2027.json"
    copy.write_text(c27.COEFFICIENTS.read_text().replace("0.1772", "0.1773"))
    monkeypatch.setattr(c27, "COEFFICIENTS", copy)
    monkeypatch.setattr(c27.load_coefficients, "__defaults__", (copy,))
    code, _, err = run_cli(world.args(), capsys)
    assert code == 1
    assert "SHA-256" in err


def test_a_verdict_comes_only_with_both_seasons_and_shows_the_two_conditions(
    world: World, capsys: pytest.CaptureFixture[str], few_draws: None
) -> None:
    _, out, _ = run_cli(world.args(), capsys)
    assert "1. 99% range, teams resampled inside each season" in out
    assert "2. better than 99.5% of dealt versions needs above" in out


# ------------------------------------------------------------------- the study's fit


def study_table(rng: np.random.Generator, years: tuple[str, ...], gap: float) -> dict[str, Any]:
    rows: dict[str, list[Any]] = {k: [] for k in ("y", "pos", "erank", "urank", "tag", "rpg", "v")}
    for y in years:
        for p, n in {"QB": 24, "RB": 60, "WR": 75, "TE": 24}.items():
            for i in range(n):
                erank = float(i + 1)
                urank = max(1.0, erank + rng.integers(-8, 9))
                tag = rng.choice(["", "Q", "R"], p=[0.8, 0.14, 0.06])
                rpg = 0.0 if p == "QB" else float(rng.uniform(1, 6))
                base = 17 * FREE[p] + 120 * np.exp(-i / 12.0)
                raw = np.log(erank + 3) - np.log(urank + 3)
                value = (
                    base
                    + gap * raw * 6 / 0.35
                    - (0.2 if tag == "Q" else 0.5 if tag == "R" else 0) * (base - 17 * FREE[p])
                    + rng.normal(0, 25)
                )
                for k, v in zip(rows, (y, p, erank, urank, tag, rpg, value), strict=True):
                    rows[k].append(v)
    return {k: np.array(v) for k, v in rows.items()}


def test_the_refit_recovers_a_planted_gap_and_leaving_a_season_out_cuts_the_error() -> None:
    rng = np.random.default_rng(11)
    table = study_table(rng, ("2020", "2021", "2022", "2023", "2024"), 1.0)
    fit = c27.refit(table)
    assert fit["gap"] > 0
    assert 0 < fit["questionable"] < 0.35
    assert 0.2 < fit["reserve"] < 0.7
    cut = c27.leave_one_out(table)
    assert cut["both"] > 0
    assert cut["gap"] > 0
    assert cut["status"] > 0
    assert cut["both"] > max(cut["gap"], cut["status"])
    none = c27.leave_one_out(study_table(np.random.default_rng(12), ("2020", "2021", "2022"), 0.0))
    assert none["gap"] < cut["gap"]


def test_the_studys_table_stops_at_2024(tmp_path: Path) -> None:
    path = tmp_path / "table.csv"
    path.write_text("y,pos,erank,urank,tag,rpg,v\n2025,WR,1,1,,3,200\n")
    with pytest.raises(ScoreError, match="2020 to 2024 only"):
        c27.read_table(path)
    path.write_text("y,pos,erank,urank,tag,rpg,v\n2024,WR,1,1,Q,3,200\n2023,RB,2,1,,3,100\n")
    table = c27.read_table(path)
    assert table["y"].tolist() == ["2024", "2023"]
    assert table["tag"].tolist() == ["Q", ""]
    path.write_text("y,pos\n2024,WR\n")
    with pytest.raises(ScoreError, match="lacks the columns"):
        c27.read_table(path)


def test_combined_fit_runs_through_the_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = study_table(np.random.default_rng(1), ("2020", "2021", "2022"), 1.0)
    path = tmp_path / "table.csv"
    with path.open("w", newline="") as handle:
        out = csv.writer(handle)
        out.writerow(["y", "pos", "erank", "urank", "tag", "rpg", "v"])
        for row in zip(
            *(table[k] for k in ("y", "pos", "erank", "urank", "tag", "rpg", "v")), strict=True
        ):
            out.writerow(row)
    code, text, err = run_cli(["news", "score-2027", "combined-fit", "--table", str(path)], capsys)
    assert (code, err) == (0, "")
    assert [line.split(":")[0] for line in text.splitlines()] == [
        "error cut, gap",
        "error cut, status",
        "error cut, both",
    ]


# ------------------------------------------------------------------- the pass rule, pinned


def tiny(k: int) -> tuple[c27.Season, Any, Any, Any]:
    pos = ("QB",) * 4 + ("RB",) * 8 + ("WR",) * 8 + ("TE",) * 4
    n = len(pos)
    rank = np.array([1, 2, 3, 4] + list(range(1, 9)) * 2 + [1, 2, 3, 4], float)
    change = np.array([(i * 7 + k * 3) % 11 - 5 for i in range(n)], float)
    noise = np.array([((i * 5 + k) % 9 - 4) * 3.0 for i in range(n)]) + 0.8 * change
    expert = np.full(n, 100.0)
    season = c27.Season(
        2027 + k,
        tuple(f"p{i}" for i in range(n)),
        pos,
        rank,
        rank,
        0,
        np.zeros(n, np.int64),
        np.zeros(n),
        np.array([i % 5 for i in range(n)]),
        change,
    )
    return season, change, expert, expert + noise


def test_exact_numbers_of_one_small_case_at_both_levels() -> None:
    both = [tiny(0), tiny(1)]
    args = ([b[0] for b in both], [b[3] for b in both], [b[1] for b in both], [b[2] for b in both])
    strict = c27.judge(*args, 0.5, 2000)
    loose = c27.judge(*args, 2.5, 2000)
    assert strict.agreement == pytest.approx(12.8)
    assert loose.agreement == pytest.approx(12.8)
    assert (strict.low, strict.high) == pytest.approx((7.755486, 17.580102), abs=1e-5)
    assert strict.dealt_limit == pytest.approx(14.246062, abs=1e-5)
    assert (loose.low, loose.high) == pytest.approx((9.055241, 16.541667), abs=1e-5)
    assert loose.dealt_limit == pytest.approx(11.905, abs=1e-5)
    # at 2.5% the same data is shown, at 0.5% it is not (the dealt limit is above it)
    assert (strict.shown, loose.shown) == (False, True)
    assert strict.players == 48


def single(seed: int) -> tuple[c27.Season, Any, Any, Any]:
    rng = np.random.default_rng(seed)
    pos = ("QB",) * 4 + ("RB",) * 8 + ("WR",) * 8 + ("TE",) * 4
    n = len(pos)
    rank = np.array([1, 2, 3, 4] + list(range(1, 9)) * 2 + [1, 2, 3, 4], float)
    change = np.round(rng.normal(0, 5, n))
    expert = np.full(n, 100.0)
    team = np.array([i % 3 for i in range(n)])
    result = expert + rng.normal(0, 4, n) + np.where(team == 0, 2.5 * change, -0.2 * change)
    season = c27.Season(
        2027, tuple(f"p{i}" for i in range(n)), pos, rank, rank, 0,
        np.zeros(n, np.int64), np.zeros(n), team, change,
    )  # fmt: skip
    return season, change, expert, result


def test_a_result_above_the_dealt_limit_whose_range_reaches_zero_is_not_shown() -> None:
    season, change, expert, result = single(0)
    found = c27.judge([season], [result], [change], [expert], 2.5, 2000)
    assert found.beats_dealt
    assert found.low <= 0
    assert not found.range_above_zero
    assert not found.shown


def test_a_range_above_zero_that_is_not_above_the_dealt_limit_is_not_shown() -> None:
    season, change, expert, result = single(9)
    found = c27.judge([season], [result], [change], [expert], 2.5, 2000)
    assert found.range_above_zero
    assert not found.beats_dealt
    assert not found.shown


@pytest.mark.parametrize(
    ("low", "agreement", "shown"),
    [(0.1, 2.0, True), (0.0, 2.0, False), (-0.1, 2.0, False), (0.1, 1.0, False), (0.1, 0.5, False)],
)
def test_both_conditions_are_needed_and_equal_does_not_pass(
    low: float, agreement: float, shown: bool
) -> None:
    verdict = c27.Verdict(agreement, low, 5.0, 1.0, 2.5, 10)
    assert verdict.shown is shown


def test_the_blocks_of_six_start_at_a_random_offset() -> None:
    season, _, _, _ = tiny(0)
    index = c27.dealt_index(season, 400, np.random.default_rng(1))
    rb = list(range(4, 12))  # the eight backs, in expert order
    # with no offset the first block is players 0 to 5: the first back can take the sixth
    assert any(row[rb[0]] == rb[5] for row in index)
    # with the largest offset the first block holds one player and the second starts at the
    # second: the seventh back can take the second
    assert any(row[rb[6]] == rb[1] for row in index)
    # a player never takes one from beyond his block
    assert all(abs(rb.index(row[i]) - rb.index(i)) <= 5 for row in index for i in rb)
    # nobody is ever dealt another position's change
    positions = np.asarray(season.positions)
    assert all((positions[row] == positions).all() for row in index)


def test_the_two_seeds_are_the_plans_and_the_range_follows_the_level() -> None:
    both = [tiny(0), tiny(1)]
    args = ([b[0] for b in both], [b[3] for b in both], [b[1] for b in both], [b[2] for b in both])
    assert c27.SEEDS == (4265, 4266)
    one = c27.judge(*args, 0.5, 500)
    assert one == c27.judge(*args, 0.5, 500)  # fixed seeds
    assert c27.judge(*args, 2.5, 500).low > one.low  # the level moves the range


def test_the_amendments_constants() -> None:
    assert (c27.LEVEL, c27.LEVEL_MAIN_SHOWN, c27.BLOCK, s27.DRAWS) == (0.5, 2.5, 6, 10_000)
    assert c27.TOP == {"QB": 24, "RB": 60, "WR": 75, "TE": 24}
    assert c27.SEASONS == (2027, 2028)
    assert c27.MISSING_PLUS == 5
    assert timedelta(days=3) == c27.STATUS_MAX_AGE


# ------------------------------------------------------------------- the inputs, pinned


def table_of(*entries: tuple[str, str, str]) -> c27.IdTable:
    names: dict[tuple[str, str], tuple[str, ...]] = {}
    by_name: dict[str, tuple[str, ...]] = {}
    for name, position, sid in entries:
        key = c27._normal(name)
        names[key, position] = (*names.get((key, position), ()), sid)
        by_name[key] = (*by_name.get(key, ()), sid)
    return c27.IdTable({}, {}, names, by_name)


def lists(**counts: int) -> dict[str, tuple[str, ...]]:
    return {p: tuple(f"{p.lower()}{i}" for i in range(1, counts.get(p, 1) + 1)) for p in POSITIONS}


def season_of(
    order: dict[str, tuple[str, ...]],
    prices: list[c27.Price],
    table: c27.IdTable,
    have: dict[str, dict[str, Any]],
) -> c27.Season:
    ranking = c27.Ranking(date(2027, 8, 26), order, ())
    everyone: dict[str, dict[str, Any]] = {
        p: {"team": "KC"} for p in (i for o in order.values() for i in o)
    } | have
    return c27.build_season(2027, ranking, prices, everyone, table, {}, c27.load_coefficients())


def test_the_24th_quarterback_and_the_60th_back_stay_and_the_next_one_goes() -> None:
    season = season_of(lists(QB=26, RB=62, WR=1, TE=1), [], table_of(), {})
    ids = set(season.ids)
    assert {"qb24", "rb60"} <= ids
    assert not ({"qb25", "qb26", "rb61", "rb62"} & ids)


def test_a_player_priced_inside_the_top_stays_though_the_experts_rank_him_lower() -> None:
    table = table_of(("Late Qb", "QB", "late"))
    prices = [c27.Price("Late Qb", "QB", 3.0)]
    season = season_of(lists(QB=30), prices, table, {"late": {"team": "KC"}})
    i = season.ids.index("late")
    assert season.urank[i] == 1.0
    assert season.erank[i] == 30 + c27.MISSING_PLUS  # not on the experts' list: last + 5
    assert "qb25" not in season.ids  # no price, expert rank 25


@pytest.mark.parametrize("cheap_first", [True, False])
def test_the_cheaper_of_two_prices_for_one_player_counts(cheap_first: bool) -> None:
    table = table_of(("Qb One", "QB", "qb1"), ("Qb Two", "QB", "qb2"))
    one = [c27.Price("Qb One", "QB", 30.0), c27.Price("Qb One", "QB", 50.0)]  # 30 is cheaper
    prices = [*(one if cheap_first else one[::-1]), c27.Price("Qb Two", "QB", 40.0)]
    season = season_of(lists(QB=2), prices, table, {})
    # at 30 he is ahead of qb2 (40); at 50 he would be behind
    assert season.urank[season.ids.index("qb1")] == 1.0
    assert season.urank[season.ids.index("qb2")] == 2.0


def test_a_player_priced_at_one_position_and_ranked_at_another_is_one_row() -> None:
    table = table_of(("Odd Player", "WR", "te1"))
    prices = [c27.Price("Odd Player", "WR", 20.0)]
    season = season_of(lists(QB=1, RB=1, WR=2, TE=2), prices, table, {})
    assert season.ids.count("te1") == 1
    assert season.positions[season.ids.index("te1")] == "TE"  # the experts' list decides
    assert season.erank[season.ids.index("te1")] == 1.0
    # his price is not lost: he is the only priced player at tight end, so first by price
    assert season.urank[season.ids.index("te1")] == 1.0
    assert season.unpriced == 5  # the other five players have no price


def test_points_above_a_free_agent_never_go_below_zero() -> None:
    season = season_of(
        lists(QB=2), [], table_of(), {"qb1": {"team": "KC", "injury_status": "Questionable"}}
    )
    coef = c27.load_coefficients()
    value = np.full(len(season.ids), 5.0)  # everyone far below a free agent
    parts = c27.changes(season, value, coef)
    assert (parts.status == 0).all()
    assert (season.group == 1).sum() == 1


def test_two_players_with_one_name_the_one_on_the_list_then_one_with_a_team() -> None:
    table = table_of(
        ("Mike Williams", "WR", "retired"),
        ("Mike Williams", "WR", "current"),
        ("Mike Williams", "WR", "other"),
    )
    have = {"retired": {"team": None}, "current": {"team": "NYJ"}, "other": {"team": "LAC"}}
    found, fits = table.match("Mike Williams", "WR", have)
    assert (found, fits) == ("current", 3)  # the first with a team, not the first in the file
    found, fits = table.match("Mike Williams", "WR", have, ["other"])
    assert (found, fits) == ("other", 3)  # on the position's expert list
    found, _ = table.match("Mike Williams", "WR", {"retired": {"team": None}})
    assert found == "retired"
    assert table.match("Nobody Here", "WR", have) == (None, 0)


def test_such_names_are_named_in_the_report() -> None:
    table = table_of(("Mike Williams", "WR", "old"), ("Mike Williams", "WR", "new"))
    prices = [c27.Price("Mike Williams", "WR", 20.0)]
    ranking = c27.Ranking(date(2027, 8, 26), lists(WR=1), (), ("Dup Name",))
    have: dict[str, dict[str, Any]] = {
        "old": {"team": None},
        "new": {"team": "NYJ"},
        "wr1": {"team": "KC"},
    }
    for p in ("qb1", "rb1", "te1"):
        have[p] = {"team": "KC"}
    season = c27.build_season(2027, ranking, prices, have, table, {}, c27.load_coefficients())
    line = next(x for x in season.lines if "more than one player" in x)
    assert "Dup Name" in line
    assert "Mike Williams" in line
    assert ": 2 (" in line


def test_a_scrape_on_the_cutoffs_day_and_one_exactly_14_days_old_are_read(world: World) -> None:
    ids = c27.read_ids(world.ids)
    have: dict[str, Any] = {sleeper_id(p, n): {} for p, n in world.players()}
    body = world.ranks.read_bytes()
    # the later scrape is the 26th: a cutoff late on the 26th reads it
    assert c27.read_ranking(
        body, ids, have, datetime(2027, 8, 26, 23, 59, tzinfo=UTC)
    ).scraped == date(2027, 8, 26)
    # the earlier scrape, the 20th, is exactly 14 days before 3 September, and 15 before the 4th
    rows = [r for r in pq.read_table(world.ranks).to_pylist() if r["scrape_date"] == "2027-08-20"]
    pq.write_table(pa.Table.from_pylist(rows), world.ranks)
    old = world.ranks.read_bytes()
    assert c27.read_ranking(old, ids, have, datetime(2027, 9, 3, 12, tzinfo=UTC)).scraped == date(
        2027, 8, 20
    )
    with pytest.raises(ScoreError, match="more than 14 days"):
        c27.read_ranking(old, ids, have, datetime(2027, 9, 4, 0, 1, tzinfo=UTC))


def test_an_old_status_copy_stops_the_run_and_the_cutoff_is_printed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], few_draws: None
) -> None:
    world = World(tmp_path / "w", (2027,))
    # the copy was taken 26 August 06:00; three days later to the minute is accepted
    code, out, err = run_cli(
        world.args("--cutoff", "2027=2027-08-29T06:00:00+00:00", "--check"), capsys
    )
    assert (code, err) == (0, "")
    assert "2027: cutoff 2027-08-29T06:00:00+00:00" in out
    code, _, err = run_cli(
        world.args("--cutoff", "2027=2027-08-29T06:00:01+00:00", "--check"), capsys
    )
    assert code == 1
    assert "more than 3 days before the cutoff" in err


def test_a_verdict_comes_only_for_2027_and_2028_together(
    world: World, capsys: pytest.CaptureFixture[str], few_draws: None
) -> None:
    _, out, _ = run_cli(world.args(seasons=(2028,)), capsys)
    assert "\nverdict:" not in out
    assert "no verdict from one season" in out
    _, out, _ = run_cli(world.args(), capsys)
    assert "\nverdict:" in out


def test_the_report_names_all_three_files_it_depends_on(
    world: World, capsys: pytest.CaptureFixture[str], few_draws: None
) -> None:
    _, out, _ = run_cli(world.args("--check"), capsys)
    first = out.splitlines()[:4]
    assert first[0].startswith("combined2027_v1 sha256:")
    assert first[1].startswith("also frozen: score2027.py sha256:")
    assert first[2].startswith("also frozen: ranks.py sha256:")
    assert sha256_of(c27.score2027_file()) in first[1]
    assert sha256_of(c27.ranks_file()) in first[2]


def test_shown_with_and_without_a_fall_in_squared_error() -> None:
    verdict = c27.Verdict(5.0, 1.0, 9.0, 2.0, 0.5, 6)
    result = np.array([10.0, -10.0, 5.0])
    expert = np.zeros(3)
    right = c27.Changes(expert, result * 0.5, np.zeros(3))  # half the miss: the error falls
    wrong = c27.Changes(expert, result * 3.0, np.zeros(3))  # three times the miss: it rises
    assert "squared error fell" in c27._reading(verdict, [result], [right])
    assert "did not fall" in c27._reading(verdict, [result], [wrong])
    assert (
        c27._error_cut([result], [right.both], [expert])
        > 0
        > c27._error_cut([result], [wrong.both], [expert])
    )
    off = c27.Verdict(-1.0, -2.0, 1.0, 2.0, 0.5, 6)
    assert "closed" in c27._reading(off, [result], [right])


def test_the_hashes_named_in_amendment_5_are_the_hashes_of_the_files() -> None:
    """The freeze: another edit to ``score2027.py`` or ``ranks.py`` (used by other work) must
    come with a new amendment."""
    text = (Path(__file__).parents[4] / "docs" / "PRESEASON_TEST_2027.md").read_text("utf-8")
    named = dict(re.findall(r"`news/(combined2027|score2027|ranks)\.py`: `([0-9a-f]{64})`", text))
    assert set(named) == {"combined2027", "score2027", "ranks"}
    here = Path(c27.__file__).parent
    for name, digest in named.items():
        assert sha256_of(here / f"{name}.py") == digest, f"{name}.py changed: new amendment"
    assert sha256_of(c27.COEFFICIENTS) == c27.COEFFICIENTS_SHA256
