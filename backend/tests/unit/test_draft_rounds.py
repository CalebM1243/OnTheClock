"""What each draft round has given (issue #2878): the join of usual draft spots to finishes,
and the file that ships."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.seasons_past import leaders, rounds


def _season(name: str, position: str, yards: int, player_id: str = "") -> leaders.Season:
    return leaders.Season(
        player_id or f"id-{name}",
        name,
        position,
        "KC",
        2020,
        16,
        {"rush_yd": float(yards), "pts_std": yards / 10, "gp": 16},
    )


def _drafted(name: str, position: str, adp: float) -> dict[str, Any]:
    return {"name": name, "position": position, "adp": adp}


def test_names_written_differently_are_one_player() -> None:
    assert rounds.plain_name("Le'Veon Bell") == rounds.plain_name("LeVeon Bell")
    assert rounds.plain_name("A.J. Brown Jr.") == rounds.plain_name("AJ Brown")
    assert rounds.plain_name("Hollywood Brown") == rounds.plain_name("Marquise Brown")


def test_a_pick_is_joined_to_his_finish_and_his_round() -> None:
    seasons = [_season("Le'Veon Bell", "RB", 900), _season("Other Back", "RB", 1200)]
    picks = rounds.picks_of(
        2020, [_drafted("LeVeon Bell", "RB", 13.0)], seasons, 1.0, rounds._known({2020: seasons})
    )
    assert [(p["round"], p["place"], p["name"]) for p in picks] == [(2, 2, "Le'Veon Bell")]


def test_someone_not_in_the_season_is_a_miss_and_keeps_the_id_of_another_year() -> None:
    old = [_season("Hurt Back", "RB", 1000, "hurt")]
    now = [_season("Other Back", "RB", 1200)]
    picks = rounds.picks_of(
        2020,
        [_drafted("Hurt Back", "RB", 1.0), _drafted("Never Seen", "RB", 2.0)],
        now,
        1.0,
        rounds._known({2019: old, 2020: now}),
    )
    assert [(p["player_id"], p["place"]) for p in picks] == [("hurt", None), (None, None)]


def test_drafted_at_one_position_and_filed_under_another() -> None:
    seasons = [
        _season("A Receiver", "WR", 900),
        _season("B Receiver", "WR", 100),
        _season("Listed Elsewhere", "TE", 500),
    ]
    picks = rounds.picks_of(2020, [_drafted("Listed Elsewhere", "WR", 30.0)], seasons, 1.0, {})
    assert picks[0]["place"] == 2


def test_kickers_defences_and_very_late_picks_are_left_out() -> None:
    drafted = [_drafted("Kicker", "PK", 100.0), _drafted("Late", "RB", 181.0)]
    assert rounds.picks_of(2020, drafted, [], 1.0, {}) == []


def test_a_cell_counts_and_names_its_best_and_worst() -> None:
    def pick(name: str, adp: float, place: int | None) -> dict[str, Any]:
        return {
            "name": name,
            "adp": adp,
            "place": place,
            "year": 2020,
            "player_id": name,
            "team": None,
        }

    picks = [
        pick("first", 1.0, 1),
        pick("twelfth", 2.0, 12),
        pick("thirtieth", 3.0, 30),
        pick("hurt early", 4.0, None),
        pick("hurt late", 5.0, None),
    ]
    cell = rounds.cell_of("RB", picks)
    assert (cell["drafted"], cell["top12"], cell["top24"], cell["top36"]) == (5, 2, 2, 3)
    assert [p["name"] for p in cell["best"]] == ["first", "twelfth", "thirtieth"]
    assert [p["name"] for p in cell["worst"]] == ["hurt early", "hurt late"]


def test_the_command_skips_a_year_they_do_not_have(tmp_path: Path, monkeypatch: Any) -> None:
    drafted = [_drafted(f"Back {i}", "RB", i + 1.0) for i in range(rounds.MIN_PLAYERS)]
    for theirs, _ in rounds.SCORINGS.values():
        for year in (2015, 2016):
            players = drafted if theirs == "ppr" or year == 2016 else []
            (tmp_path / f"{theirs}-{year}.json").write_text(json.dumps({"players": players}))
    monkeypatch.setattr(rounds, "LAST", 2016)
    out = tmp_path / "rounds.json"
    rounds.main(["--source", str(tmp_path), "--out", str(out)])
    made = json.loads(out.read_text())
    assert made["scorings"]["ppr"]["years"] == [2015, 2016]
    assert made["scorings"]["half"]["years"] == [2016]


def test_the_shipped_counts_are_those_worked_out_for_the_issue() -> None:
    table = rounds.held()["scorings"]["ppr"]
    assert table["years"] == list(range(2015, rounds.LAST + 1))
    if rounds.LAST != 2025:  # the shares below were worked out on 2015 to 2025
        return
    share = {(row["round"], c["position"]): c for row in table["rounds"] for c in row["cells"]}
    for number, backs, receivers in ((1, 76, 80), (4, 43, 49), (5, 40, 36)):
        for position, percent in (("RB", backs), ("WR", receivers)):
            cell = share[(number, position)]
            assert round(100 * cell["top24"] / cell["drafted"]) == percent
    for number, position, percent in ((4, "QB", 83), (4, "TE", 90), (5, "TE", 35)):
        cell = share[(number, position)]
        assert round(100 * cell["top12"] / cell["drafted"]) == percent


def test_the_route_answers_with_an_account_only() -> None:
    client = TestClient(
        create_app(Settings(environment="test", api_token=SecretStr("s3cret-token")))
    )
    assert client.get("/api/v1/draft-rounds").status_code == 401
    got = client.get(
        "/api/v1/draft-rounds?scoring=std", headers={"Authorization": "Bearer s3cret-token"}
    )
    assert got.status_code == 200
    body = got.json()
    assert body["teams"] == 12
    assert body["rounds"][0]["cells"][1]["position"] == "RB"
    assert body["rounds"][0]["cells"][1]["best"][0]["playerId"]
