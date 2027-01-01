"""What happened to players, from the stores the server keeps (#2875)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient

from ontheclock import player_news
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.club_changes import Change as Move
from ontheclock.config import Settings
from ontheclock.depth_changes import Change as Charted
from ontheclock.domain.enums import Position
from ontheclock.injury_changes import Change as Hurt
from ontheclock.main import create_app

TODAY = date(2027, 1, 4)


def player(pid: str, position: Position = Position.WR) -> SleeperPlayer:
    return SleeperPlayer(
        player_id=pid,
        name=f"Player {pid}",
        position=position,
        team="DEN",
        espn_id=None,
        birth_date=None,
    )


PLAYERS = {pid: player(pid) for pid in "abcd"} | {"x": player("x", Position.DEF)}


def test_every_kind_newest_day_first_and_one_row_for_two_changes() -> None:
    seen = [
        *player_news.injuries([Hurt("a", "A", "WR", "Questionable", "Out", "2027-01-04")]),
        *player_news.moves([Move("a", "A", "WR", "NYJ", "DEN", "2027-01-04")]),
        *player_news.snaps([("b", 41, 78), ("c", 50, 55)], "2027-01-03", 15.0),
        *player_news.added(["c", "x", "unknown"], "2027-01-04"),
    ]
    rows = player_news.news(seen, PLAYERS, {"a"}, TODAY, 7)
    assert [(r.day, r.player.player_id, [f.kind for f in r.facts], r.known) for r in rows] == [
        ("2027-01-04", "a", ["injury", "club"], True),
        ("2027-01-04", "c", ["adds"], True),
        ("2027-01-03", "b", ["snaps"], False),
    ]


def test_only_the_days_asked_for_and_no_more_rows_than_the_most() -> None:
    old = player_news.moves([Move("a", "A", "WR", None, "DEN", "2027-01-01")])
    assert player_news.news(old, PLAYERS, set(), TODAY, 3) == []
    assert len(player_news.news(old, PLAYERS, set(), TODAY, 4)) == 1
    many = {str(n): player(str(n)) for n in range(250)}
    seen = player_news.moves([Move(pid, pid, "WR", None, "DEN", "2027-01-04") for pid in many])
    assert len(player_news.news(seen, many, set(), TODAY, 1)) == player_news.MOST_ROWS


def serve(state: dict[str, Any], path: str = "/api/v1/today") -> Any:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as api:
        app.state.injury_changes = app.state.club_changes = None
        for name, value in state.items():
            setattr(app.state, name, value)
        return api.get(path)


LISTED = SimpleNamespace(positions=lambda: PLAYERS, depth=lambda: {"a": ("LWR", 1)})


def test_the_route_reads_the_stores_and_names_what_is_missing() -> None:
    today = datetime.now(UTC).date().isoformat()
    moves = SimpleNamespace(rows=lambda: [Move("a", "A", "WR", "NYJ", "DEN", today)])
    body = serve({"sleeper_players": LISTED, "club_changes": moves}).json()
    assert [(r["playerId"], r["known"]) for r in body["rows"]] == [("a", True)]
    assert body["rows"][0]["facts"] == [{"kind": "club", "before": "NYJ", "after": "DEN"}]
    assert "injuries" in body["missing"]
    assert "moves" not in body["missing"]


def test_without_the_player_list_nothing_is_said() -> None:
    body = serve({"sleeper_players": None}).json()
    assert (body["rows"], body["missing"]) == ([], ["players"])


def test_days_have_a_limit() -> None:
    assert serve({"sleeper_players": None}, "/api/v1/today?days=15").status_code == 422


def test_a_place_on_the_chart_is_a_fact_of_its_own() -> None:
    rows = [
        Charted("a", "A", "WR", "KC", None, 3, 1, "2027-01-04"),
        Charted("b", "B", "RB", "KC", None, 2, None, "2027-01-04"),
    ]
    assert [(s.player_id, s.fact.before, s.fact.after) for s in player_news.depth(rows)] == [
        ("a", "3", "1"),
        ("b", "2", None),
    ]
