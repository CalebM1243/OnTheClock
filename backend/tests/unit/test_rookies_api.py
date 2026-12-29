"""``GET /api/v1/rookies`` (issue #2146), on a made-up list and a made-up NFL draft."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.rookies.draft_picks import DraftPicks, parse
from ontheclock.sessions import advice as advice_module
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api import PROJECTIONS_URL, serve_projections

URL = "/api/v1/rookies"


def _on(monkeypatch: pytest.MonkeyPatch, day: date) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: day)


def _rows(season: str = "2027", first_year: int = 2027) -> list[dict[str, Any]]:
    """120 made-up players; every tenth is a rookie of ``first_year``."""
    cycle = ["RB", "WR", "QB", "TE", "K", "DEF"]
    rows = []
    for n in range(120):
        player: dict[str, Any] = {
            "position": cycle[n % 6],
            "first_name": "Player",
            "last_name": f"Made {chr(65 + n // 26)}{chr(65 + n % 26)}",
            "team": "KC",
            "years_exp": 4,
        }
        if n % 10 == 0:
            player["years_exp"] = 0
            player["metadata"] = {"rookie_year": str(first_year)}
        rows.append(
            {
                "player_id": f"p{n:03d}",
                "player": player,
                "stats": {"pts_std": 240.0 - n, "rec": 30.0, "adp_ppr": float(n + 1)},
                "season": season,
                "company": "madeup",
            }
        )
    # A rookie the list names and has no numbers for, after the NFL draft.
    rows.append(
        {
            "player_id": "late",
            "player": {
                "position": "WR",
                "first_name": "Late",
                "last_name": "Arrival",
                "team": "DEN",
                "years_exp": 0,
                "injury_status": "Questionable",
                "metadata": {"rookie_year": str(first_year)},
            },
            "stats": {},
            "season": season,
            "company": "madeup",
        }
    )
    return rows


def _picks_file(season: int = 2027) -> str:
    """A full made-up draft: two of the list's rookies are in it, under other clubs' codes."""
    lines = ["season,round,pick,team,pfr_player_name"]
    lines.append(f"{season},1,12,KAN,Player Made AA")
    lines.append(f"{season},3,70,DEN,Late Arrival Jr.")
    # Another rookie of the same last name and club: not to be called undrafted.
    lines.append(f"{season},4,101,KAN,Someone BE")
    lines += [f"{season},7,{n},NYJ,Other Person{n}" for n in range(200, 420)]
    return "\n".join(lines) + "\n"


class _Chart:
    depth_date = date(2027, 8, 19)

    def index_now(self) -> None:
        return None

    def depth(self) -> Mapping[str, tuple[str, int]]:
        return {"p000": ("RB", 2)}


def _api(picks: str | None = None) -> TestClient:
    values: dict[str, Any] = {
        "environment": "test",
        "api_requests_per_minute": 100_000,
        "advice_projections": "sleeper",
    }
    app = create_app(Settings(**values))
    text = _picks_file() if picks is None else picks

    async def fetch() -> str:
        if not text:
            raise OSError("no file")
        return text

    app.state.draft_picks = DraftPicks(fetch)
    return TestClient(app)


def _get(api: TestClient, **params: Any) -> dict[str, Any]:
    response = api.get(URL, params=params)
    assert response.status_code == 200, response.text
    return dict(response.json())


def test_the_rookies_are_the_boards_rookies_with_the_full_boards_rank(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    _on(monkeypatch, date(2027, 8, 20))
    serve_projections(fake_sleeper, _rows())
    with _api() as api:
        body = _get(api, scoring="ppr", teams=10)
        board = api.get("/api/v1/board", params={"scoring": "ppr", "teams": 10, "pool": "rookies"})
        full = api.get("/api/v1/board", params={"scoring": "ppr", "teams": 10}).json()
    assert (body["season"], body["lastSeason"], body["teams"]) == (2027, False, 10)
    ids = [p["playerId"] for p in body["players"]]
    assert ids == [p["playerId"] for p in board.json()["players"]]
    ranks = {p["playerId"]: p["valueRank"] for p in full["players"]}
    assert [p["valueRank"] for p in body["players"]] == [ranks[i] for i in ids]
    first = next(p for p in body["players"] if p["playerId"] == "sleeper:p010")
    assert first["adp"] == 11.0
    assert first["depth"] is None  # not on the chart: nothing is said


def test_depth_and_nfl_draft_place_where_known(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    _on(monkeypatch, date(2027, 8, 20))
    serve_projections(fake_sleeper, _rows())
    with _api() as api:
        api.app.state.sleeper_players = _Chart()  # type: ignore[attr-defined]
        body = _get(api)
    by_id = {p["playerId"]: p for p in body["players"]}
    top = by_id["sleeper:p000"]
    assert (top["depth"], top["draftRound"], top["draftPick"]) == (2, 1, 12)
    assert not top["undrafted"]
    assert body["depthDate"] == "2027-08-19"
    other = by_id["sleeper:p010"]
    assert (other["draftPick"], other["undrafted"]) == (None, True)
    late = body["unnumbered"]
    assert [(p["name"], p["draftPick"], p["injury"]) for p in late] == [
        ("Late Arrival", 70, "Questionable")
    ]
    assert late[0]["valueRank"] is None


def test_without_the_draft_file_nobody_is_called_undrafted(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    _on(monkeypatch, date(2027, 8, 20))
    serve_projections(fake_sleeper, _rows())
    with _api(picks="") as api:
        body = _get(api)
    assert body["players"]
    assert body["depthDate"] is None
    assert all(p["draftPick"] is None and not p["undrafted"] for p in body["players"])


@pytest.mark.parametrize(
    ("day", "list_season", "first_year", "expected", "last"),
    [
        # January: the new season's list has no new names yet.
        (date(2027, 1, 10), "2027", 2026, 2026, True),
        (date(2027, 5, 10), "2027", 2027, 2027, False),
        (date(2027, 8, 20), "2027", 2027, 2027, False),
    ],
)
def test_each_time_of_year(
    fake_sleeper: FakeSleeperAPI,
    monkeypatch: pytest.MonkeyPatch,
    day: date,
    list_season: str,
    first_year: int,
    expected: int,
    last: bool,
) -> None:
    _on(monkeypatch, day)
    serve_projections(fake_sleeper, _rows(list_season, first_year))
    with _api(picks=_picks_file(expected)) as api:
        body = _get(api)
    assert (body["season"], body["lastSeason"]) == (expected, last)
    assert body["players"]


def test_the_draft_file_is_matched_by_name_and_club() -> None:
    draft = parse(_picks_file(), 2027)
    assert draft is not None
    assert draft.find("Player Made AA", "KC") is not None
    assert draft.find("Late Arrival", "DEN") is not None  # the suffix does not matter
    assert draft.find("Nobody Here", "KC") is None
    assert draft.undrafted("Nobody Here", "KC")
    assert not draft.undrafted("Sam BE", "KC")  # a pick of that last name and club
    assert parse(_picks_file(), 2028) is None  # not held yet
    two = _picks_file() + "2027,5,150,DEN,Player Made AA\n"
    twins = parse(two, 2027)
    assert twins is not None
    kc = twins.find("Player Made AA", "KC")
    assert kc is not None
    assert kc.pick == 12
    assert twins.find("Player Made AA", None) is None


def test_bad_questions_are_refused(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    _on(monkeypatch, date(2027, 8, 20))
    serve_projections(fake_sleeper, _rows())
    with _api() as api:
        assert api.get(URL, params={"teams": 2}).status_code == 422
        assert api.get(URL, params={"scoring": "x"}).status_code == 422


def test_a_rookie_has_the_average_pick_the_board_gives_him(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In winter 2027 has a draft list and no points: the list is shown, not 2026's (#2459)."""
    _on(monkeypatch, date(2027, 1, 10))
    old = _rows("2026", 2026)
    new = [dict(row, season="2027", stats={"adp_ppr": float(200 - n)}) for n, row in enumerate(old)]

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=new if "/2027" in request.url.path else old)

    fake_sleeper.router.get(url__startswith=PROJECTIONS_URL).mock(side_effect=answer)
    with _api(picks=_picks_file(2026)) as api:
        body = _get(api, scoring="ppr", teams=10)
        board = api.get("/api/v1/board", params={"scoring": "ppr", "teams": 10}).json()
    assert body["adpSeason"] == board["adpSeason"] == "2027"
    on_board = {p["playerId"]: p["adp"] for p in board["players"]}
    assert body["players"]
    assert all(p["adp"] == on_board[p["playerId"]] for p in body["players"])
    first = next(p for p in body["players"] if p["playerId"] == "sleeper:p010")
    assert first["adp"] == 190.0  # 2026's list said 11
