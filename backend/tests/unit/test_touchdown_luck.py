"""Touchdown luck (issue #2208). ``ep_weekly_ten_rows.csv`` is ten rows of ffopportunity's
2025 file (CC BY-SA 4.0, github.com/ffverse/ffopportunity), cut to the columns read; the
sums below were added up by hand."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.api.touchdowns import rostered
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from ontheclock.trades.league import TradeLeague
from ontheclock.waivers.own_week.touchdowns import Game, Group, read, totals

URL = "/api/v1/touchdown-luck"
FIXTURE = Path(__file__).parents[1] / "fixtures" / "ep_weekly_ten_rows.csv"
TEN = list(csv.DictReader(io.StringIO(FIXTURE.read_text(encoding="utf-8"))))
TAYLOR, ALLEN = "00-0036223", "00-0034857"


def test_the_sums_of_ten_rows_read_by_hand() -> None:
    games = read(TEN)
    (taylor,) = totals(games, "rb", recent=False)
    assert (taylor.name, taylor.team, taylor.games, taylor.touchdowns) == (
        "Jonathan Taylor", "IND", 5, 7,
    )  # fmt: skip
    assert taylor.expected == pytest.approx(6.99)
    assert taylor.points == pytest.approx(121.3)
    (thrown,) = totals(games, "qb", recent=False)
    assert (thrown.name, thrown.touchdowns, thrown.games) == ("Josh Allen", 9, 5)
    assert thrown.expected == pytest.approx(6.93)
    (ran,) = totals(games, "qbrun", recent=False)
    assert (ran.touchdowns, ran.games) == (3, 5)
    assert ran.expected == pytest.approx(4.08)
    # Thrown touchdowns are never added to a quarterback's own.
    assert sorted(t.touchdowns for t in totals(games, "all", recent=False)) == [3, 7]


def _row(player: str, week: int, team: str = "KC", **numbers: float) -> dict[str, str]:
    row = {"player_id": player, "full_name": f"Name {player}", "position": "WR",
           "posteam": team, "week": str(week), "rec_attempt": "8"}  # fmt: skip
    return row | {k: str(v) for k, v in numbers.items()}


def test_two_clubs_a_missed_game_and_too_few_chances() -> None:
    rows = [_row("a", w, "NYJ" if w < 4 else "LA", rec_touchdown=1) for w in (1, 2, 3, 5, 6)]
    rows += [_row("few", w, rec_attempt=1, rec_touchdown=1) for w in range(1, 7)]
    rows += [_row("short", w) for w in range(1, 5)]
    (only,) = totals(read(rows), "all", recent=False)
    assert (only.player, only.team, only.games, only.touchdowns) == ("a", "LAR", 5, 5)


def test_the_last_four_weeks_of_the_file() -> None:
    rows = [_row("a", w, rec_touchdown=1) for w in range(1, 11)]
    (only,) = totals(read(rows), "wr", recent=True)
    assert (only.games, only.touchdowns) == (4, 4)


@pytest.mark.parametrize(
    "row",
    [
        _row("", 1),
        _row("NA", 1),
        _row("a", 0),
        _row("a", 19),
        _row("a", 1, rec_attempt=0),
        _row("a", 1) | {"position": "K"},
        _row("a", 1) | {"full_name": ""},
        _row("a", 1) | {"week": "x"},
    ],
)
def test_rows_that_are_not_a_game(row: dict[str, str]) -> None:
    assert read([row]) == []


def test_a_second_row_for_a_week_and_a_number_that_is_not_one() -> None:
    games = read(
        [_row("a", 1, rec_touchdown=1), _row("a", 1), _row("b", 1) | {"rec_touchdown": "NA"}]
    )
    assert [(g.player, g.touchdowns) for g in games] == [("a", 1.0), ("b", 0.0)]


def _csv(rows: list[dict[str, str]]) -> bytes:
    out = io.StringIO()
    writer = csv.DictWriter(out, sorted({k for r in rows for k in r}), restval="")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def _hold(root: Path, files: dict[tuple[str, int | None], list[dict[str, str]]]) -> None:
    """The stand-in's folder as a fetch leaves it."""
    manifest = {}
    for (table, season), rows in files.items():
        data = _csv(rows)
        name = f"{table}-{season}.csv"
        (root / table).mkdir(exist_ok=True)
        (root / table / name).write_bytes(data)
        key = table if season is None else f"{table}/{season}"
        manifest[key] = {
            "table": table, "season": season, "file": name, "url": "https://example.org/x",
            "fetched_at": "2026-12-01T00:00:00+00:00",
            "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "rows": len(rows),
        }  # fmt: skip
    (root / "manifest.json").write_text(json.dumps(manifest))


IDS = [
    {"gsis_id": TAYLOR, "sleeper_id": "6813"},
    {"gsis_id": ALLEN, "sleeper_id": "4984.0"},
    {"gsis_id": "NA", "sleeper_id": "1"},
]


def _ask(root: Path | None, **params: str) -> tuple[int, Any]:
    app = create_app(Settings(environment="test", own_week_dir=root, weekly_source="sleeper"))
    with TestClient(app) as api:
        response = api.get(URL, params=params)
        again = api.get(URL, params=params)
    assert again.json() == response.json()
    return response.status_code, response.json()


@pytest.mark.parametrize("season", [2026, 2025])
def test_the_route_answers_from_the_newest_file_held(tmp_path: Path, season: int) -> None:
    _hold(tmp_path, {("ep_weekly", season): TEN, ("player_ids", None): IDS})
    status, body = _ask(tmp_path)
    assert status == 200, body
    assert (body["season"], body["throughWeek"]) == (season, 5)
    assert body["more"] == []  # Taylor's 7 of 7.0 expected is neither above nor below
    assert [p["playerId"] for p in body["fewer"]] == ["4984"]
    assert body["fewer"][0]["difference"] == -1.1
    thrown = _ask(tmp_path, position="qb")[1]
    assert [(p["touchdowns"], p["difference"]) for p in thrown["more"]] == [(9, 2.1)]


def test_a_line_as_the_page_gets_it(tmp_path: Path) -> None:
    _hold(tmp_path, {("ep_weekly", 2025): TEN, ("player_ids", None): IDS})
    (line,) = _ask(tmp_path, position="qb")[1]["more"]
    assert line == {
        "playerId": "4984", "name": "Josh Allen", "position": "QB", "team": "BUF", "games": 5,
        "touchdowns": 9, "expected": 6.9, "difference": 2.1, "points": 80.7,
        "expectedPoints": 71.8,
    }  # fmt: skip


def test_a_player_without_a_sleeper_id_is_left_out(tmp_path: Path) -> None:
    _hold(tmp_path, {("ep_weekly", 2025): TEN, ("player_ids", None): IDS[2:]})
    body = _ask(tmp_path)[1]
    assert (body["more"], body["fewer"]) == ([], [])


@pytest.mark.parametrize("held", ["nothing", "old", "damaged", "no folder"])
def test_files_that_cannot_answer(tmp_path: Path, held: str) -> None:
    root: Path | None = tmp_path
    if held == "old":
        _hold(tmp_path, {("ep_weekly", 2019): TEN, ("player_ids", None): IDS})
    elif held == "damaged":
        _hold(tmp_path, {("ep_weekly", 2025): TEN, ("player_ids", None): IDS})
        (tmp_path / "ep_weekly" / "ep_weekly-2025.csv").write_text("cut")
    elif held == "no folder":
        root = None
    status, body = _ask(root)
    assert status == 503
    assert body["detail"] == "The touchdown numbers can't be read right now."


@pytest.mark.parametrize("params", [{"position": "k"}, {"weeks": "9"}])
def test_what_is_not_a_choice_is_refused(tmp_path: Path, params: dict[str, str]) -> None:
    assert _ask(tmp_path, **params)[0] == 422


def test_groups_are_the_ones_the_page_offers() -> None:
    games: list[Game] = read(TEN)
    groups: list[Group] = ["wr", "te"]
    assert [totals(games, g, recent=False) for g in groups] == [[], []]


def test_who_is_taken_in_an_espn_league_is_said_in_sleeper_ids() -> None:
    def who(name: str, position: Position, team: str) -> SimpleNamespace:
        return SimpleNamespace(name=name, position=position, team=team)

    def sleeper(pid: str, name: str, espn_id: int | None) -> SleeperPlayer:
        return SleeperPlayer(
            player_id=pid, name=name, position=Position.RB, team="KC", espn_id=espn_id
        )

    index = SleeperIndex([sleeper("10", "By Number", 1), sleeper("20", "By Name", None)])
    league = SimpleNamespace(
        players={
            "1": who("By Number", Position.RB, "KC"),
            "2": who("By Name", Position.RB, "KC"),
            "3": who("Nobody Known", Position.WR, "SF"),
        },
        teams=(
            SimpleNamespace(mine=True, players=("1",), reserve=()),
            SimpleNamespace(mine=False, players=("3",), reserve=("2",)),
        ),
    )

    out = rostered(cast(TradeLeague, league), index)

    assert out.mine == ["10"]
    assert out.taken == ["10", "20"]
    assert out.unmatched == ["Nobody Known"]
